from datetime import datetime,timedelta,timezone
from collections import defaultdict,deque
import secrets,time,threading
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import APIRouter,Depends,HTTPException,Request,Response
from pydantic import BaseModel,Field
from sqlalchemy import select,delete
from sqlalchemy.engine import Connection
from app.core import users,sessions,get_db,get_principal,Principal,token_digest,check_origin
router=APIRouter(prefix='/api/auth')
ph=PasswordHasher(); dummy_hash=ph.hash(secrets.token_urlsafe(32))
class Login(BaseModel):
    username:str=Field(min_length=1,max_length=120)
    password:str=Field(min_length=1,max_length=512)
def public(row): return {key:row[key] for key in ['id','username','display_name','role']}
@router.post('/login')
def login(body:Login,request:Request,response:Response,db:Connection=Depends(get_db)):
    check_origin(request)
    config=request.app.state.config
    uname=body.username.strip().casefold()
    k=(request.client.host if request.client else 'unknown',uname)
    now=time.monotonic()
    with request.app.state.login_lock:
        limiter=request.app.state.login_attempts
        for old,q in list(limiter.items()):
            if not q or q[-1]<now-60: del limiter[old]
        if len(limiter)>=4096 and k not in limiter: raise HTTPException(429,'Try later')
        q=limiter[k]
        while q and q[0]<now-60:q.popleft()
        if len(q)>=8: raise HTTPException(429,'Try later',headers={'Retry-After':'60'})
        q.append(now)
    row=db.execute(select(users).where(users.c.username==uname).with_for_update()).mappings().first()
    digest=row['password_hash'] if row and row['password_hash'] else dummy_hash
    try: ok=ph.verify(digest,body.password)
    except (VerificationError,InvalidHashError): ok=False
    roles={'admin','staff'} if config.profile=='office' else {'admin','teacher','student'}
    if not ok or not row or not row['active'] or not row['password_hash'] or row['role'] not in roles: raise HTTPException(401,'Invalid credentials')
    old=request.cookies.get(config.cookie_name)
    if old and len(old)<=128: db.execute(delete(sessions).where(sessions.c.id==token_digest(old)))
    raw=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
    expires=(datetime.now(timezone.utc)+timedelta(hours=8)).isoformat()
    db.execute(sessions.insert().values(id=token_digest(raw),user_id=row['id'],csrf_token=csrf,expires_at=expires))
    response.set_cookie(config.cookie_name,raw,max_age=28800,httponly=True,secure=config.cookie_secure,samesite='strict',path='/api')
    response.headers['Cache-Control']='no-store'
    return {'user':public(row),'csrf_token':csrf}
@router.get('/me')
def me(response:Response,principal:Principal=Depends(get_principal),db:Connection=Depends(get_db)):
    row=db.execute(select(users).where(users.c.id==principal.user_id)).mappings().one()
    csrf=db.execute(select(sessions.c.csrf_token).where(sessions.c.id==principal.session_id)).scalar_one()
    response.headers['Cache-Control']='no-store';return {'user':public(row),'csrf_token':csrf}
@router.post('/logout')
def logout(request:Request,response:Response,principal:Principal=Depends(get_principal),db:Connection=Depends(get_db)):
    db.execute(delete(sessions).where(sessions.c.id==principal.session_id));response.delete_cookie(request.app.state.config.cookie_name,path='/api');return {'ok':True}
