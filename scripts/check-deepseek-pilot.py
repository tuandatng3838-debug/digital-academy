"""Opt-in, one-call synthetic DeepSeek verification. Never run with real records."""
import os,secrets,sys,tempfile
from pathlib import Path
from fastapi.testclient import TestClient
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'apps/api'))
from app.core import Config
from app.main import create_app
from app.modules.cloud_ai import policy_from_env

if os.environ.get('ACADEMY_APPROVE_ONE_LIVE_CALL')!='1':
    raise SystemExit('HOLD: explicitly authorize one potentially billed synthetic request first.')
policy=policy_from_env('lms','cloud',True,os.environ)
password=secrets.token_urlsafe(24);os.environ['ACADEMY_DEMO_PASSWORD']=password
with tempfile.TemporaryDirectory() as folder:
    p=Path(folder);cfg=Config('lms','deepseek-synthetic-pilot','sqlite:///'+str(p/'db'),p/'files','http://testserver','cloud',True,False,'http://127.0.0.1:18749/v1/chat/completions',policy)
    with TestClient(create_app(cfg)) as client:
        login=client.post('/api/auth/login',json={'username':'student1','password':password},headers={'Origin':'http://testserver'})
        if login.status_code!=200:raise SystemExit('HOLD: synthetic login failed.')
        headers={'Origin':'http://testserver','X-CSRF-Token':login.json()['csrf_token']}
        response=client.post('/api/copilot/draft',headers=headers,json={'text':'Nhắc học','cloud_approved':True})
        if response.status_code!=200:raise SystemExit(f'HOLD: DeepSeek request failed (HTTP {response.status_code}); no retry.')
        draft=response.json();assert draft['status']=='pending' and draft['provider']=='cloud' and client.get('/api/tasks').json()==[]
        print('PASS: one DeepSeek synthetic request returned a validated draft; no task executed.')
