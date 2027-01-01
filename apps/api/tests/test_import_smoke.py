from io import BytesIO
import os,tempfile,unittest
from pathlib import Path
from openpyxl import Workbook
from fastapi.testclient import TestClient
from app.core import Config
from app.main import create_app
class ImportSmoke(unittest.TestCase):
 def test_import_and_poisoned_sheet(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);os.environ['ACADEMY_DEMO_PASSWORD']='synthetic-test-only'
   c=Config('office','import-smoke','sqlite:///'+str(p/'db.sqlite'),p/'files','http://testserver','disabled',True,False,'http://127.0.0.1:18749/v1/chat/completions')
   with TestClient(create_app(c)) as a:
    origin={'Origin':'http://testserver'};login=a.post('/api/auth/login',headers=origin,json={'username':'admin','password':'synthetic-test-only'});self.assertEqual(login.status_code,200)
    h={**origin,'X-CSRF-Token':login.json()['csrf_token']}
    def preview(poison=False,invalid=False):
     w=Workbook();s=w.active;s.append(['username','display_name','role','group_ids']);s.append(['sampleuser','Sample User','staff',None]);
     if poison:s['E2']='hidden'
     if invalid:s.append(['bad','Bad','admin',None])
     b=BytesIO();w.save(b);w.close();return a.post('/api/directory/users/import/preview',headers=h,files={'file':('sample.xlsx',b.getvalue(),'application/octet-stream')})
    self.assertEqual(preview(poison=True).status_code,422)
    invalid=preview(invalid=True);self.assertEqual(invalid.status_code,200,invalid.text);self.assertFalse(invalid.json()['can_confirm']);self.assertEqual(a.post('/api/directory/users/import/confirm',headers=h,json={'preview_id':invalid.json()['id']}).status_code,422)
    clean=preview();self.assertEqual(clean.status_code,200,clean.text);self.assertTrue(clean.json()['can_confirm']);r=a.post('/api/directory/users/import/confirm',headers=h,json={'preview_id':clean.json()['id']});self.assertEqual(r.status_code,200,r.text)
    self.assertEqual(a.get('/api/directory/users?q=sample').json()[0]['display_name'],'Sample User')
if __name__=='__main__':unittest.main()
