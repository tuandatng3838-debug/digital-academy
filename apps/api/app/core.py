from __future__ import annotations
import hashlib, hmac, os, secrets, uuid
from dataclasses import dataclass,field
from datetime import datetime, timezone
from pathlib import Path
from fastapi import Depends, HTTPException, Request
from sqlalchemy import Boolean, Column, ForeignKey, MetaData, String, Table, Text, select, create_engine, event, inspect
from sqlalchemy.engine import Connection, make_url
from app.modules.cloud_ai import CloudPolicy, policy_from_env

metadata = MetaData()
users = Table('users', metadata, Column('id',String(36),primary_key=True), Column('username',String(120),unique=True,nullable=False), Column('display_name',String(200),nullable=False), Column('role',String(20),nullable=False), Column('active',Boolean,nullable=False,default=True), Column('password_hash',Text,nullable=True))
groups = Table('groups', metadata, Column('id',String(36),primary_key=True), Column('name',String(200),nullable=False), Column('kind',String(20),nullable=False), Column('owner_id',String(36),ForeignKey('users.id'),nullable=False))
memberships = Table('memberships',metadata, Column('group_id',String(36),ForeignKey('groups.id'),primary_key=True), Column('user_id',String(36),ForeignKey('users.id'),primary_key=True))
sessions = Table('sessions', metadata, Column('id',String(64),primary_key=True), Column('user_id',String(36),ForeignKey('users.id'),nullable=False), Column('csrf_token',String(100),nullable=False), Column('expires_at',String(40),nullable=False))
identity = Table('deployment_identity',metadata,Column('key',String(20),primary_key=True),Column('profile',String(10),nullable=False),Column('deployment_id',String(100),nullable=False))

def new_id(): return str(uuid.uuid4())
def utcnow(): return datetime.now(timezone.utc).isoformat()
def token_digest(token): return hashlib.sha256(token.encode()).hexdigest()

@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str
    profile: str
    deployment_id: str
    session_id: str

@dataclass(frozen=True)
class Config:
    profile: str
    deployment_id: str
    database_url: str = field(repr=False)
    storage_root: Path
    origin: str
    ai_mode: str
    demo: bool
    cookie_secure: bool
    local_ai_url: str
    cloud_ai: CloudPolicy | None = None
    @classmethod
    def from_env(cls):
        profile=os.environ.get('ACADEMY_PROFILE','')
        if profile not in {'office','lms'}: raise ValueError('ACADEMY_PROFILE must be office or lms')
        deployment=os.environ.get('ACADEMY_DEPLOYMENT_ID','').strip()
        if not deployment: raise ValueError('ACADEMY_DEPLOYMENT_ID required')
        demo=os.environ.get('ACADEMY_DEMO')=='1'
        db=os.environ.get('ACADEMY_DATABASE_URL','')
        db_file=os.environ.get('ACADEMY_DATABASE_URL_FILE','')
        if db and db_file: raise ValueError('Use one database configuration source')
        if db_file:
            try: db=Path(db_file).read_text().strip()
            except OSError: raise ValueError('Database configuration unavailable') from None
        if not db: raise ValueError('ACADEMY_DATABASE_URL required')
        try: kind=make_url(db).get_backend_name()
        except Exception: raise ValueError('Invalid database configuration') from None
        if kind=='sqlite' and not demo: raise ValueError('SQLite is demo-only')
        storage=os.environ.get('ACADEMY_STORAGE_ROOT','')
        if not storage: raise ValueError('ACADEMY_STORAGE_ROOT required')
        from urllib.parse import urlsplit
        origin=os.environ.get('ACADEMY_ORIGIN','').rstrip('/')
        try:
            parsed_origin=urlsplit(origin); _=parsed_origin.port
            if parsed_origin.scheme not in {'http','https'} or not parsed_origin.hostname or parsed_origin.path or parsed_origin.query or parsed_origin.fragment or parsed_origin.username or parsed_origin.password or parsed_origin.netloc!=parsed_origin.netloc.strip(): raise ValueError
        except ValueError: raise ValueError('valid ACADEMY_ORIGIN required') from None
        if not demo and not origin.startswith('https://'): raise ValueError('TLS origin required outside demo')
        ai=os.environ.get('ACADEMY_AI_MODE','disabled')
        if ai not in {'disabled','local','fixture','cloud'} or (ai=='local' and profile!='office') or (ai=='fixture' and not demo): raise ValueError('AI mode/profile not permitted')
        local=os.environ.get('ACADEMY_LOCAL_AI_URL','http://127.0.0.1:18749/v1/chat/completions')
        parsed=urlsplit(local)
        if parsed.scheme!='http' or parsed.hostname not in {'127.0.0.1','::1'} or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path!='/v1/chat/completions': raise ValueError('Local AI must use explicit loopback HTTP')
        return cls(profile,deployment,db,Path(storage).resolve(),origin,ai,demo,origin.startswith('https://'),local,policy_from_env(profile,ai,demo,os.environ))
    @property
    def cookie_name(self): return 'academy_'+self.profile+'_session'

def build_engine(config: Config):
    url=make_url(config.database_url)
    if url.get_backend_name()=='sqlite':
        if not config.demo or not url.database or url.database==':memory:': raise ValueError('Separate persistent demo database required')
        Path(url.database).resolve().parent.mkdir(parents=True,exist_ok=True)
        engine=create_engine(config.database_url,hide_parameters=True,connect_args={'check_same_thread':False})
        @event.listens_for(engine,'connect')
        def fk(conn,_):
            cur=conn.cursor();cur.execute('PRAGMA foreign_keys=ON');cur.close()
        return engine
    if url.get_backend_name()!='postgresql': raise ValueError('Unsupported database')
    if not url.host or not url.username or not url.database or any(k not in {'sslmode','sslrootcert','sslcert','sslkey','connect_timeout'} for k in url.query): raise ValueError('Invalid PostgreSQL configuration')
    url=url.set(drivername='postgresql+psycopg')
    return create_engine(url,pool_pre_ping=True,hide_parameters=True,connect_args={} if 'connect_timeout' in url.query else {'connect_timeout':5})

def initialize(engine, config:Config):
    root=config.storage_root
    root.mkdir(parents=True,exist_ok=True)
    marker=root/'.deployment'
    expected=f'{config.profile}\n{config.deployment_id}\n'
    if marker.is_symlink() or (marker.exists() and marker.read_text()!=expected): raise RuntimeError('Storage deployment identity mismatch')
    if not marker.exists() and any(root.iterdir()): raise RuntimeError('Unbound storage directory not empty')
    with engine.begin() as db:
        if engine.dialect.name=='postgresql':
            from migrations.runner import verify_current
            verify_current(db,config.profile,config.deployment_id)
            actual=set(inspect(db).get_table_names(schema='public'))
            if not set(metadata.tables).issubset(actual): raise RuntimeError('Database schema missing required tables')
        else:
            tables=inspect(db).get_table_names()
            if tables and identity.name not in tables: raise RuntimeError('Unbound database not empty')
            identity.create(db,checkfirst=True)
            row=db.execute(select(identity).where(identity.c.key=='instance')).mappings().first()
            if row and (row['profile']!=config.profile or row['deployment_id']!=config.deployment_id): raise RuntimeError('Database deployment identity mismatch')
            if not row: db.execute(identity.insert().values(key='instance',profile=config.profile,deployment_id=config.deployment_id))
            metadata.create_all(db)
    if not marker.exists():
        with marker.open('x') as f: f.write(expected)

def get_db(request: Request):
    with request.app.state.engine.begin() as db: yield db

def get_config(request: Request): return request.app.state.config

def check_origin(request: Request):
    if request.headers.get('origin')!=request.app.state.config.origin: raise HTTPException(403,'Origin denied')

def get_principal(request: Request, db:Connection=Depends(get_db)) -> Principal:
    config=request.app.state.config
    raw=request.cookies.get(config.cookie_name)
    if not raw or len(raw)>128: raise HTTPException(401,'Authentication required')
    digest=token_digest(raw)
    row=db.execute(select(sessions.c.id,sessions.c.user_id,sessions.c.csrf_token,sessions.c.expires_at,users.c.role,users.c.active).join(users,users.c.id==sessions.c.user_id).where(sessions.c.id==digest)).mappings().first()
    if not row or not row['active'] or row['expires_at']<=utcnow(): raise HTTPException(401,'Authentication required')
    if row['role'] not in ({'admin','staff'} if config.profile=='office' else {'admin','teacher','student'}): raise HTTPException(403,'Role not allowed')
    if request.method not in {'GET','HEAD','OPTIONS'}:
        check_origin(request)
        token=request.headers.get('x-csrf-token','')
        if not hmac.compare_digest(token,row['csrf_token']): raise HTTPException(403,'CSRF denied')
    return Principal(row['user_id'],row['role'],config.profile,config.deployment_id,digest)

def require_roles(*roles):
    def check(principal: Principal=Depends(get_principal)):
        if principal.role not in roles: raise HTTPException(403,'Permission denied')
        return principal
    return check
