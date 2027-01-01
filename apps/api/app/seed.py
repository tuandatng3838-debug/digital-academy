import os,uuid
from sqlalchemy import select
from app.core import users,groups,memberships
from app.auth import ph

def seed(engine,config):
    if not config.demo: return
    password=os.environ.get('ACADEMY_DEMO_PASSWORD','')
    if not password: return
    if len(password)<10: raise ValueError('Synthetic demo password must have 10 characters')
    roles=[('admin','Quản trị viên','admin'),('staff1','Cán bộ một','staff'),('staff2','Cán bộ hai','staff')] if config.profile=='office' else [('admin','Quản trị LMS','admin'),('teacher1','Giảng viên một','teacher'),('student1','Học viên một','student'),('student2','Học viên hai','student')]
    def ident(value): return str(uuid.uuid5(uuid.NAMESPACE_URL,config.deployment_id+':'+value))
    with engine.begin() as db:
        if db.execute(select(users.c.id).limit(1)).first(): return
        for u,n,r in roles: db.execute(users.insert().values(id=ident(u),username=u,display_name=n,role=r,active=True,password_hash=ph.hash(password)))
        gid=ident('group1');owner=ident('staff1' if config.profile=='office' else 'teacher1')
        db.execute(groups.insert().values(id=gid,name='Phòng nghiệp vụ mẫu' if config.profile=='office' else 'Lớp An toàn thông tin mẫu',kind='unit' if config.profile=='office' else 'course',owner_id=owner))
        for u,n,r in roles:
            if r!='admin': db.execute(memberships.insert().values(group_id=gid,user_id=ident(u)))
