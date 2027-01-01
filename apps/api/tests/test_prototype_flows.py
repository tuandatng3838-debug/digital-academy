"""Synthetic essential workflows only; local AI is mocked here, not inference acceptance."""
import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
from fastapi.testclient import TestClient
from app.core import Config
from app.main import create_app
from app.modules.copilot import Proposal
class PrototypeSmoke(unittest.TestCase):
 def config(self,tmp,profile):
  return Config(profile,profile+'-synthetic','sqlite:///'+str(tmp/(profile+'.db')),tmp/(profile+'-files'),'http://testserver','local' if profile=='office' else 'fixture',True,False,'http://127.0.0.1:18749/v1/chat/completions')
 def login(self,client,username):
  r=client.post('/api/auth/login',json={'username':username,'password':'synthetic-test-only'},headers={'Origin':'http://testserver'});self.assertEqual(r.status_code,200,r.text);return {'Origin':'http://testserver','X-CSRF-Token':r.json()['csrf_token']},r.json()['user']
 def okay(self,r):self.assertLess(r.status_code,300,r.text);return r.json()
 def test_office(self):
  with tempfile.TemporaryDirectory() as folder:
   os.environ['ACADEMY_DEMO_PASSWORD']='synthetic-test-only';app=create_app(self.config(Path(folder),'office'))
   with TestClient(app) as a,TestClient(app) as b, TestClient(app) as outsider:
    ha,ua=self.login(a,'staff1');hb,ub=self.login(b,'staff2');ho,uo=self.login(outsider,'admin')
    c=self.okay(a.post('/api/conversations',json={'title':'Nhóm kiểm thử','member_ids':[ub['id']]},headers=ha));cid=c['id']
    self.okay(a.post(f'/api/conversations/{cid}/messages',json={'text':'Nhắc công việc mẫu'},headers=ha));self.assertEqual(len(self.okay(b.get(f'/api/conversations/{cid}/messages'))),1);self.assertIn(outsider.get(f'/api/conversations/{cid}/messages').status_code,[403,404])
    with patch('app.modules.copilot.local',new_callable=AsyncMock,return_value=Proposal(title='Đọc sách',description='Nội dung giả lập')):
     draft=self.okay(a.post('/api/copilot/draft',json={'text':'Tạo việc đọc sách'},headers=ha))
    self.assertEqual(self.okay(a.get('/api/tasks')),[]);self.assertIn(b.get('/api/copilot/drafts/'+draft['id']).status_code,[403,404]);d=self.okay(a.patch('/api/copilot/drafts/'+draft['id'],json={'title':'Đọc sách mẫu','description':'Nội dung giả lập','due_at':'2030-01-10T03:00:00Z','version':draft['version']},headers=ha));payload={'version':d['version']};self.assertEqual(a.post('/api/copilot/drafts/'+draft['id']+'/confirm',headers=ha).status_code,422);first=self.okay(a.post('/api/copilot/drafts/'+draft['id']+'/confirm',json=payload,headers=ha));again=self.okay(a.post('/api/copilot/drafts/'+draft['id']+'/confirm',json=payload,headers=ha));self.assertEqual(first,again);self.assertEqual(len(self.okay(a.get('/api/tasks'))),1)
    self.okay(a.patch('/api/tasks/'+first['task_id'],json={'status':'done'},headers=ha));self.okay(a.get('/api/calendar'));self.okay(a.get('/api/dashboard'))
    gid=self.okay(a.get('/api/directory/groups'))[0]['id'];event=self.okay(a.post('/api/calendar',json={'title':'Họp nhóm mẫu','start_at':'2030-01-10T04:00:00Z','group_id':gid},headers=ha));self.assertTrue(any(x['id']==event['id'] for x in self.okay(b.get('/api/calendar'))));self.assertFalse(any(x['id']==event['id'] for x in self.okay(outsider.get('/api/calendar'))));self.okay(b.post('/api/reminders',json={'title':'Nhắc họp','remind_at':'2030-01-10T03:00:00Z','source_type':'calendar_event','source_id':event['id']},headers=hb))
 def test_lms(self):
  with tempfile.TemporaryDirectory() as folder:
   os.environ['ACADEMY_DEMO_PASSWORD']='synthetic-test-only';app=create_app(self.config(Path(folder),'lms'))
   with TestClient(app) as teacher,TestClient(app) as student:
    ht,ut=self.login(teacher,'teacher1');hs,us=self.login(student,'student1');course=self.okay(teacher.get('/api/courses'))[0]['id']
    self.okay(teacher.post(f'/api/courses/{course}/materials',json={'title':'Tài liệu mẫu','body':'Giới thiệu'},headers=ht))
    assignment=self.okay(teacher.post(f'/api/courses/{course}/assignments',json={'title':'Bài tập','description':'Nộp bài mẫu','due_at':'2030-01-10T03:00:00Z'},headers=ht));aid=assignment['id'];self.assertEqual(student.post(f'/api/courses/{course}/assignments',json={'title':'Không được','description':''},headers=hs).status_code,403)
    s=self.okay(student.post(f'/api/assignments/{aid}/submissions',json={'body':'Bài làm mẫu'},headers=hs));self.okay(teacher.post('/api/submissions/'+s['id']+'/feedback',json={'feedback':'Đã nhận'},headers=ht));self.assertEqual(self.okay(student.get(f'/api/assignments/{aid}/submissions'))[0]['feedback'],'Đã nhận');self.okay(student.get('/api/calendar'));self.assertTrue(any(x['kind']=='assignment.published' for x in self.okay(student.get('/api/notifications'))))
    d=self.okay(student.post('/api/copilot/draft',json={'text':'Nhắc học'},headers=hs));self.assertEqual(d['provider'],'fixture');self.okay(student.post('/api/copilot/drafts/'+d['id']+'/confirm',json={'version':d['version']},headers=hs))
if __name__=='__main__': unittest.main()
