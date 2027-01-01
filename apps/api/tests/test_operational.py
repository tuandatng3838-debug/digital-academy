import os,tempfile,secrets,time,unittest,statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from app.core import Config
from app.main import create_app
from fastapi.testclient import TestClient
class OperationalSmoke(unittest.TestCase):
 def test_ready_bounds_and_concurrent_reads(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);password=secrets.token_urlsafe(24);os.environ['ACADEMY_DEMO_PASSWORD']=password;c=Config('office','synthetic-ops','sqlite:///'+str(root/'db'),root/'files','http://testserver','disabled',True,False,'http://127.0.0.1:18749/v1/chat/completions');app=create_app(c)
   with TestClient(app) as client:
    self.assertEqual(client.get('/api/ready').status_code,200);self.assertEqual(client.get('/api/health').status_code,200)
    h={'Origin':'http://testserver'};r=client.post('/api/auth/login',headers=h,json={'username':'staff1','password':password});self.assertEqual(r.status_code,200)
    self.assertEqual(client.post('/api/tasks',headers={**h,'X-CSRF-Token':r.json()['csrf_token'],'Content-Type':'application/json'},content=b' '* (1024*1024+1)).status_code,413)
    def check(_):
     start=time.monotonic();r=client.get('/api/dashboard');return r.status_code,time.monotonic()-start
    with ThreadPoolExecutor(max_workers=6) as pool: results=list(pool.map(check,range(24)))
    self.assertTrue(all(code==200 for code,_ in results));self.assertLess(max(d for _,d in results),10)
    marker=root/'files'/' .deployment'.strip();original=marker.read_text();marker.write_text('wrong\n');self.assertEqual(client.get('/api/ready').status_code,503);marker.write_text(original);self.assertEqual(client.get('/api/ready').status_code,200)
if __name__=='__main__':unittest.main()
