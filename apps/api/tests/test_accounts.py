import os,tempfile,secrets,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.core import Config
from app.main import create_app
class AccountSmoke(unittest.TestCase):
 def test_activation_and_revocation(self):
  with tempfile.TemporaryDirectory() as d:
   base=Path(d);pw=secrets.token_urlsafe(24);newpw=secrets.token_urlsafe(24);os.environ['ACADEMY_DEMO_PASSWORD']=pw
   def conf(profile):return Config(profile,profile+'-accounttest','sqlite:///'+str(base/(profile+'.db')),base/(profile+'-files'),'http://testserver','disabled',True,False,'http://127.0.0.1:18749/v1/chat/completions')
   h={'Origin':'http://testserver'}
   with TestClient(create_app(conf('office'))) as admin,TestClient(create_app(conf('office'))) as staff,TestClient(create_app(conf('lms'))) as other:
    a=admin.post('/api/auth/login',json={'username':'admin','password':pw},headers=h);self.assertEqual(a.status_code,200);ha={**h,'X-CSRF-Token':a.json()['csrf_token']}
    s=staff.post('/api/auth/login',json={'username':'staff1','password':pw},headers=h);self.assertEqual(s.status_code,200);hs={**h,'X-CSRF-Token':s.json()['csrf_token']};uid=s.json()['user']['id']
    self.assertEqual(staff.get('/api/directory/admin/users').status_code,403);self.assertEqual(admin.post('/api/directory/users/'+a.json()['user']['id']+'/enrollment',headers=ha).status_code,403)
    issued=admin.post('/api/directory/users/'+uid+'/enrollment',headers=ha);self.assertEqual(issued.status_code,200);code=issued.json()['code'];self.assertEqual(staff.get('/api/auth/me').status_code,401)
    self.assertEqual(other.post('/api/auth/activate',json={'code':code,'password':newpw},headers=h).status_code,400)
    self.assertEqual(staff.post('/api/auth/activate',json={'code':code,'password':newpw},headers=h).status_code,200);self.assertEqual(staff.post('/api/auth/activate',json={'code':code,'password':newpw},headers=h).status_code,400)
    self.assertEqual(staff.post('/api/auth/login',json={'username':'staff1','password':pw},headers=h).status_code,401);self.assertEqual(staff.post('/api/auth/login',json={'username':'staff1','password':newpw},headers=h).status_code,200)
    self.assertEqual(admin.patch('/api/directory/users/'+uid,json={'active':False},headers=ha).status_code,200);self.assertEqual(staff.get('/api/auth/me').status_code,401);self.assertEqual(admin.patch('/api/directory/users/'+uid,json={'active':True},headers=ha).status_code,200)
    self.assertEqual(staff.post('/api/auth/login',json={'username':'staff1','password':newpw},headers=h).status_code,200)
    secret_marker=secrets.token_urlsafe(20);invalid=admin.post('/api/auth/activate',json={'code':'bad','password':secret_marker},headers=h);self.assertEqual(invalid.status_code,422);self.assertNotIn(secret_marker,invalid.text)
if __name__=='__main__':unittest.main()
