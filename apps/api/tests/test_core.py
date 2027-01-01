import os,tempfile,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.core import Config,build_engine,initialize
from app.main import create_app
class CoreSmoke(unittest.TestCase):
 def test_two_profiles_and_auth(self):
  with tempfile.TemporaryDirectory() as tmp:
   os.environ['ACADEMY_DEMO_PASSWORD']='synthetic-test-only'
   base=Path(tmp)
   def conf(profile):
    return Config(profile,profile+'-test','sqlite:///'+str(base/(profile+'.db')),base/(profile+'-files'),'http://testserver','fixture',True,False,'http://127.0.0.1:18749/v1/chat/completions')
   with TestClient(create_app(conf('office'))) as a, TestClient(create_app(conf('lms'))) as b:
    self.assertEqual(a.get('/api/runtime').json()['profile'],'office');self.assertEqual(b.get('/api/runtime').json()['profile'],'lms')
    self.assertEqual(a.get('/api/auth/me').status_code,401)
    h={'Origin':'http://testserver'};x=a.post('/api/auth/login',json={'username':'staff1','password':'synthetic-test-only'},headers=h);self.assertEqual(x.status_code,200,x.text)
    self.assertEqual(a.get('/api/auth/me').status_code,200)
    self.assertEqual(b.get('/api/auth/me',cookies={'academy_lms_session':a.cookies.get('academy_office_session')}).status_code,401)
    self.assertEqual(a.post('/api/auth/logout',headers=h).status_code,403)
    self.assertEqual(a.post('/api/auth/logout',headers={**h,'X-CSRF-Token':x.json()['csrf_token']}).status_code,200)
    self.assertEqual(a.get('/api/auth/me').status_code,401)
   wrong=Config('lms','other','sqlite:///'+str(base/'office.db'),base/'wrong-files','http://testserver','fixture',True,False,'http://127.0.0.1:18749/v1/chat/completions')
   eng=build_engine(wrong)
   try:
    with self.assertRaises(RuntimeError):initialize(eng,wrong)
   finally:eng.dispose()
if __name__=='__main__':unittest.main()
