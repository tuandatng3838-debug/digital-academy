from collections import defaultdict,deque
from contextlib import asynccontextmanager
import importlib, threading, asyncio, logging, os
from fastapi import FastAPI,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse,FileResponse
from pathlib import Path
from app.core import Config,build_engine,initialize,identity
from sqlalchemy import select
from app.auth import router as auth_router
from app.seed import seed

class RequestBodyLimit:
    """Bound ordinary request bodies before application parsing; uploads have dedicated limits."""
    def __init__(self, app): self.app=app
    async def __call__(self, scope, receive, send):
        if scope['type']!='http' or scope['method'] not in {'POST','PATCH','PUT','DELETE'} or scope['path'] in {'/api/files','/api/directory/users/import/preview'}:
            await self.app(scope,receive,send);return
        data=bytearray()
        while True:
            message=await receive()
            if message['type']=='http.disconnect': return
            if message['type']!='http.request': return
            chunk=message.get('body',b'')
            if len(data)+len(chunk)>1024*1024:
                await JSONResponse({'detail':'Request too large'},status_code=413)(scope,receive,send);return
            data.extend(chunk)
            if not message.get('more_body',False):break
        sent=False
        async def replay():
            nonlocal sent
            if not sent:
                sent=True;return {'type':'http.request','body':bytes(data),'more_body':False}
            return await receive()
        await self.app(scope,replay,send)

MODULES=('directory','lms','messaging','work','files','copilot','accounts','push','push_live')
def create_app(config=None):
    config=config or Config.from_env()
    loaded=[importlib.import_module('app.modules.'+name) for name in MODULES]
    @asynccontextmanager
    async def lifespan(app):
        engine=build_engine(config);app.state.engine=engine
        stop=asyncio.Event(); job=None
        try:
            initialize(engine,config);seed(engine,config)
            from app.modules.work import deliver_due_reminders
            from app.modules.push import deliver_pending_push
            from app.modules.push_live import deliver_pending_live_push
            async def tick():
                try:
                    await asyncio.to_thread(deliver_due_reminders,engine)
                    await asyncio.to_thread(deliver_pending_push,engine,config,policy=app.state.push_policy)
                    await asyncio.to_thread(deliver_pending_live_push,engine,config,policy=app.state.live_push_policy)
                    app.state.scheduler_ok=True
                except Exception:
                    app.state.scheduler_ok=False
                    logging.getLogger("academy").warning("Reminder pass failed; will retry")
            async def loop():
                while not stop.is_set():
                    try: await asyncio.wait_for(stop.wait(),timeout=30)
                    except TimeoutError: await tick()
            await tick();job=asyncio.create_task(loop());yield
        finally:
            stop.set()
            if job: await job
            engine.dispose()
    app=FastAPI(title='Digital Academy',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    app.add_middleware(RequestBodyLimit)
    @app.exception_handler(RequestValidationError)
    async def invalid_input(request:Request,exc:RequestValidationError):
        return JSONResponse({'detail':'Invalid request'},status_code=422)
    from app.modules.push import policy_from_env as push_policy_from_env
    app.state.config=config;app.state.storage_root=config.storage_root
    app.state.push_policy=push_policy_from_env(config.profile,config.demo,os.environ)
    from app.modules.push_live import live_policy_from_env
    app.state.live_push_policy=live_policy_from_env(config,os.environ)
    app.state.login_lock=threading.Lock();app.state.login_attempts=defaultdict(deque)
    @app.middleware('http')
    async def guard(request:Request,call_next):
        from urllib.parse import urlsplit
        if request.headers.get('host','').lower()!=urlsplit(config.origin).netloc.lower():return JSONResponse({'detail':'Host denied'},status_code=400)
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff';response.headers['Referrer-Policy']='no-referrer';response.headers['X-Frame-Options']='DENY'
        if request.url.path.startswith('/api/'):response.headers['Cache-Control']='no-store'
        return response
    @app.get('/api/runtime')
    def runtime():return {'profile':config.profile,'deployment_id':config.deployment_id,'ai_mode':config.ai_mode}
    @app.get('/api/health')
    def health():return {'status':'ok','modules':len(loaded),'expected':len(MODULES)}
    @app.get('/api/ready')
    def ready():
        try:
            with app.state.engine.connect() as db:
                row=db.execute(select(identity).where(identity.c.key=='instance')).mappings().one()
                if row['profile']!=config.profile or row['deployment_id']!=config.deployment_id: raise RuntimeError
            marker=config.storage_root/'.deployment'
            if marker.is_symlink() or marker.read_text()!=f'{config.profile}\n{config.deployment_id}\n' or len(loaded)!=len(MODULES) or not app.state.scheduler_ok: raise RuntimeError
        except Exception:return JSONResponse({'status':'not_ready'},status_code=503)
        return {'status':'ready'}
    app.include_router(auth_router)
    for mod in loaded:
        if config.profile=="office" and mod.__name__.endswith((".lms",".push_live")):continue
        app.include_router(mod.router)
    web=(Path(__file__).resolve().parents[2]/'web'/'dist').resolve()
    @app.get('/{path:path}')
    def frontend(path:str):
        if path=='api' or path.startswith('api/'):return JSONResponse({'detail':'Not found'},status_code=404)
        candidate=(web/path).resolve()
        if candidate.is_relative_to(web) and candidate.is_file():return FileResponse(candidate)
        if (web/'index.html').is_file():return FileResponse(web/'index.html')
        return JSONResponse({'detail':'Frontend not built'},status_code=503)
    return app
