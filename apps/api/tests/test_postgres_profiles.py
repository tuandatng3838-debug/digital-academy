"""Real PostgreSQL profile/recovery rehearsal in an explicitly isolated synthetic cluster."""
import os,secrets,subprocess,sys,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
from sqlalchemy import create_engine,text
from sqlalchemy.engine import URL
from fastapi.testclient import TestClient
from app.core import Config,initialize,build_engine
from app.main import create_app
from migrations.runner import upgrade,DatabaseToolError
ROOT=Path(__file__).resolve().parents[3]
@unittest.skipUnless(os.environ.get('ACADEMY_TEST_POSTGRES_PORT'), 'isolated PostgreSQL runtime not requested')
class PostgreSQLProfiles(unittest.TestCase):
 def test_profiles_ai_replay_and_lms_recovery(self):
  port=int(os.environ['ACADEMY_TEST_POSTGRES_PORT']);baseurl=URL.create('postgresql+psycopg',username='academy_test',password=os.environ.get('ACADEMY_TEST_POSTGRES_PASSWORD'),host='127.0.0.1',port=port);admin=create_engine(baseurl.set(database='postgres'),isolation_level='AUTOCOMMIT');self.addCleanup(admin.dispose)
  suffix=uuid4().hex;names={'office':'academy_test_'+suffix,'lms':'academy_test_lms_'+suffix,'restore':'academy_restore_lms_'+suffix}
  with admin.connect() as db:
   for n in names.values():db.execute(text(f'CREATE DATABASE "{n}" TEMPLATE template0'))
  password=secrets.token_urlsafe(24);os.environ['ACADEMY_DEMO_PASSWORD']=password
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d)
   def config(profile,restore=False):
    name=names['restore' if restore else profile];return Config(profile,'synthetic-'+profile,baseurl.set(database=name).render_as_string(hide_password=False),folder/('restore-files' if restore else profile+'-files'),'http://testserver','fixture' if profile=='lms' else 'disabled',True,False,'http://127.0.0.1:18749/v1/chat/completions')
   for profile in ['office','lms']:
    cfg=config(profile);engine=build_engine(cfg)
    with engine.begin() as db:upgrade(db,profile,cfg.deployment_id)
    engine.dispose()
   office,lms=config('office'),config('lms');app1=create_app(office);app2=create_app(lms)
   h={'Origin':'http://testserver'}
   def login(client,username):
    r=client.post('/api/auth/login',headers=h,json={'username':username,'password':password});self.assertEqual(r.status_code,200,r.text);return {**h,'X-CSRF-Token':r.json()['csrf_token']}
   with TestClient(app1) as a, TestClient(app2) as b:
    ha=login(a,'staff1');b.cookies.set('academy_lms_session',a.cookies.get('academy_office_session'));self.assertEqual(b.get('/api/auth/me').status_code,401);b.cookies.clear();hb=login(b,'teacher1');self.assertEqual(a.get('/api/ready').status_code,200);self.assertEqual(b.get('/api/ready').status_code,200)
    course=b.get('/api/courses').json()[0]['id'];uploaded=b.post('/api/files',headers=hb,data={'parent_type':'course','parent_id':course},files={'file':('synthetic.txt',b'synthetic LMS recovery')});self.assertEqual(uploaded.status_code,201,uploaded.text);fid=uploaded.json()['id']
    draft=b.post('/api/copilot/draft',headers=hb,json={'text':'Nhắc học'});self.assertEqual(draft.status_code,200,draft.text);dv=draft.json();path='/api/copilot/drafts/'+dv['id']+'/confirm'
    def confirm():return b.post(path,headers=hb,json={'version':dv['version']})
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:confirm(),range(2)))
    self.assertTrue(all(r.status_code==200 for r in results),[r.status_code for r in results]);self.assertEqual(results[0].json(),results[1].json());self.assertEqual(len(b.get('/api/tasks').json()),1)
    self.assertEqual(a.get('/api/files/'+fid).status_code,404);self.assertEqual(a.get('/api/courses').status_code,404)
    assignment=b.post('/api/courses/'+course+'/assignments',headers=hb,json={'title':'Synthetic assignment','description':'Test'});self.assertEqual(assignment.status_code,200,assignment.text);aid=assignment.json()['id'];hs=login(b,'student1')
    def submit():return b.post('/api/assignments/'+aid+'/submissions',headers=hs,json={'body':'Synthetic response'})
    with ThreadPoolExecutor(max_workers=2) as pool:statuses=sorted(r.status_code for r in pool.map(lambda _:submit(),range(2)))
    self.assertEqual(statuses,[200,409]);hb=login(b,'teacher1');self.assertEqual(len(b.get('/api/assignments/'+aid+'/submissions').json()),1)
   wrong=Config('lms','synthetic-lms',office.database_url,folder/'wrong-files','http://testserver','fixture',True,False,office.local_ai_url);engine=build_engine(wrong)
   try:
    with self.assertRaises(DatabaseToolError):initialize(engine,wrong)
   finally:engine.dispose()
   target=config('lms',True);snapshot=folder/'snapshot'
   def cli(cfg,*args):
    env={k:v for k,v in os.environ.items() if not k.startswith('ACADEMY_')};env.update(ACADEMY_PROFILE=cfg.profile,ACADEMY_DEPLOYMENT_ID=cfg.deployment_id,ACADEMY_DATABASE_URL=cfg.database_url,ACADEMY_STORAGE_ROOT=str(cfg.storage_root),ACADEMY_DEMO='1');r=subprocess.run([sys.executable,str(ROOT/'scripts/database.py'),*args],env=env,capture_output=True,text=True,timeout=50);self.assertEqual(r.returncode,0,r.stderr)
   cli(lms,'backup','--offline',str(snapshot));cli(target,'restore','--offline',str(snapshot))
   with TestClient(create_app(target)) as restored:
    self.assertEqual(restored.get('/api/auth/me').status_code,401);login(restored,'teacher1');self.assertEqual(restored.get('/api/files/'+fid).content,b'synthetic LMS recovery');self.assertEqual(len(restored.get('/api/tasks').json()),1)
if __name__=='__main__':unittest.main()
