from collections import defaultdict,deque
from contextlib import asynccontextmanager
import importlib, threading
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse,FileResponse
from pathlib import Path
from app.core import Config,build_engine,initialize
from app.auth import router as auth_router
from app.seed import seed

MODULES=('directory','lms','messaging','work','files','copilot')
def create_app(config=None):
    config=config or Config.from_env()
    loaded=[]
    for name in MODULES:
        try: loaded.append(importlib.import_module('app.modules.'+name))
        except ModuleNotFoundError as e:
            if e.name!='app.modules.'+name: raise
    @asynccontextmanager
    async def lifespan(app):
        engine=build_engine(config);app.state.engine=engine
        try:
            initialize(engine,config);seed(engine,config);yield
        finally: engine.dispose()
    app=FastAPI(title='Digital Academy',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    app.state.config=config;app.state.storage_root=config.storage_root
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
    app.include_router(auth_router)
    for mod in loaded: app.include_router(mod.router)
    web=(Path(__file__).resolve().parents[2]/'web'/'dist').resolve()
    @app.get('/{path:path}')
    def frontend(path:str):
        if path=='api' or path.startswith('api/'):return JSONResponse({'detail':'Not found'},status_code=404)
        candidate=(web/path).resolve()
        if candidate.is_relative_to(web) and candidate.is_file():return FileResponse(candidate)
        if (web/'index.html').is_file():return FileResponse(web/'index.html')
        return JSONResponse({'detail':'Frontend not built'},status_code=503)
    return app
