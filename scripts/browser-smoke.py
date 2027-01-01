import os,secrets,subprocess,tempfile,time,socket,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1];exe=os.environ.get('ACADEMY_CHROMIUM_EXECUTABLE')
python_bin=os.environ.get('ACADEMY_TEST_PYTHON',str(root/'.venv/bin/python'))
password=secrets.token_urlsafe(20)
real_ai=os.environ.get('ACADEMY_TEST_LOCAL_AI')=='1'
def port(host):
 with socket.socket() as s:s.bind((host,0));return s.getsockname()[1]
with tempfile.TemporaryDirectory() as d:
 base=Path(d);processes=[];urls={}
 try:
  for profile in ('office','lms'):
   host='127.0.0.1' if profile=='office' else '127.0.0.2';pt=port(host);url=f'http://{host}:{pt}';urls[profile]=url
   env={**os.environ,'ACADEMY_PROFILE':profile,'ACADEMY_DEPLOYMENT_ID':'browser-demo-'+profile,'ACADEMY_DEMO':'1','ACADEMY_DATABASE_URL':'sqlite:///'+str(base/(profile+'.db')),'ACADEMY_STORAGE_ROOT':str(base/(profile+'-files')),'ACADEMY_ORIGIN':url,'ACADEMY_AI_MODE':('local' if real_ai else 'disabled') if profile=='office' else 'fixture','ACADEMY_DEMO_PASSWORD':password}
   f=(base/(profile+'.log')).open('w');p=subprocess.Popen([python_bin,'-m','uvicorn','app.main:create_app','--factory','--host',host,'--port',str(pt)],cwd=root/'apps/api',env=env,stdout=f,stderr=f);processes.append((p,f))
   for _ in range(50):
    try:
     with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url+'/api/health',timeout=1) as r:break
    except Exception:time.sleep(.2)
   else:raise RuntimeError('Failed to start '+profile)
  with sync_playwright() as pw:
   browser=pw.chromium.launch(**({"executable_path":exe} if exe else {}));err=[]
   def login(profile,user):
    ctx=browser.new_context(viewport={'width':1100,'height':800});page=ctx.new_page();page.on('pageerror',lambda e:err.append(str(e)))
    page.goto(urls[profile]);page.get_by_label('Tài khoản',exact=True).fill(user);page.get_by_label('Mật khẩu',exact=True).fill(password);page.get_by_role('button',name='Đăng nhập',exact=True).click();expect(page.get_by_role('button',name='Trò chuyện',exact=True)).to_be_visible();return ctx,page
   ca,a=login('office','staff1');cb,b=login('office','staff2')
   same=ca.new_page();same.goto(urls['lms']);expect(same.get_by_role('heading',name='Đăng nhập')).to_be_visible();assert same.evaluate("fetch('/api/auth/me').then(r=>r.status)")==401
   same.get_by_label('Tài khoản',exact=True).fill('teacher1');same.get_by_label('Mật khẩu',exact=True).fill(password);same.get_by_role('button',name='Đăng nhập',exact=True).click();expect(same.get_by_role('button',name='Khóa học')).to_be_visible();assert {c['name'] for c in ca.cookies([urls['office']+'/api/auth/me'])}=={'academy_office_session'};assert {c['name'] for c in ca.cookies([urls['lms']+'/api/auth/me'])}=={'academy_lms_session'};same.close();print('PASS same-browser separate host cookie isolation')
   a.get_by_role('button',name='Trò chuyện',exact=True).click();a.get_by_label('Tên nhóm').fill('Nhóm demo');a.get_by_label('Cán bộ hai',exact=True).check();a.get_by_role('button',name='Tạo nhóm',exact=True).click();expect(a.get_by_text('Đã tạo cuộc trò chuyện.')).to_be_visible();a.get_by_label('Tin nhắn',exact=True).fill('Tin nhắn thử nghiệm');a.get_by_role('button',name='Gửi',exact=True).click();expect(a.get_by_text('Tin nhắn thử nghiệm',exact=True)).to_be_visible()
   b.get_by_role('button',name='Trò chuyện',exact=True).click();b.get_by_label('Cuộc trò chuyện').select_option(label='Nhóm demo');expect(b.get_by_text('Tin nhắn thử nghiệm',exact=True)).to_be_visible();expect(b.get_by_text('Cập nhật trực tiếp',exact=True)).to_be_visible();a.get_by_label('Tin nhắn',exact=True).fill('Tin nhắn thứ hai');a.get_by_role('button',name='Gửi',exact=True).click();expect(b.get_by_text('Tin nhắn thứ hai',exact=True)).to_be_visible(timeout=3000)
   for page in (a,b):
    page.evaluate('navigator.serviceWorker.ready.then(()=>true)');cached=page.evaluate('async()=>{const keys=await caches.keys();const all=await Promise.all(keys.map(async k=>(await (await caches.open(k)).keys()).map(r=>new URL(r.url).pathname)));return all.flat()}');assert not any(p=="/api" or p.startswith("/api/") for p in cached),cached
   print('PASS PWA service worker static cache only; real WebSocket change signal')
   a.get_by_role('button',name='Công việc',exact=True).click();a.get_by_label('Tiêu đề',exact=True).fill('Công việc demo');a.get_by_role('button',name='Tạo công việc cá nhân').click();expect(a.get_by_role('heading',name='Công việc demo')).to_be_visible();a.get_by_label('Trạng thái').select_option('done');expect(a.get_by_text('Đã cập nhật trạng thái.')).to_be_visible()
   print('PASS Office actual browser: chat counterpart, create and finish task')
   if real_ai:
    a.get_by_role('button',name='Trò chuyện',exact=True).click();a.get_by_label('Cuộc trò chuyện').select_option(label='Nhóm demo');a.get_by_label('Tin nhắn',exact=True).fill('Tạo công việc có tiêu đề Đọc sách, không cần hạn.');a.get_by_role('button',name='Gửi',exact=True).click();expect(a.get_by_text('Tạo công việc có tiêu đề Đọc sách, không cần hạn.',exact=True)).to_be_visible();a.locator('article').filter(has_text='Tạo công việc có tiêu đề Đọc sách, không cần hạn.').get_by_role('button',name='Tạo việc với AI').click();a.get_by_role('button',name='Tạo bản nháp').click();expect(a.get_by_role('button',name='Xác nhận tạo công việc')).to_be_enabled(timeout=65000);a.get_by_role('button',name='Xác nhận tạo công việc').click();expect(a.get_by_text('Đã tạo công việc. Mở mục Công việc để xem.')).to_be_visible();print('PASS Office actual local AI through chat context and explicit confirmation')
   ct,t=login('lms','teacher1');cs,s=login('lms','student1')
   s.get_by_role('button',name='Hộp thông báo',exact=True).click();expect(s.get_by_text('Chưa bật dịch vụ gửi thật hoặc trình duyệt không hỗ trợ.')).to_be_visible();assert s.get_by_role('button',name='Đăng ký thông báo nền').count()==0;assert a.evaluate("fetch('/api/push/live/config').then(r=>r.status)")==404;print('PASS live push default disabled in LMS, route absent in Office')
   t.get_by_role('button',name='Khóa học',exact=True).click();t.get_by_role('combobox').select_option(label='Lớp An toàn thông tin mẫu');ef=t.locator('form').filter(has_text='Tạo bài tập');expect(ef).to_be_visible();ef.get_by_label('Tiêu đề').fill('Bài tập demo');ef.get_by_label('Mô tả').fill('Mô tả mẫu');ef.get_by_role('button',name='Đăng bài tập').click();expect(t.get_by_role('heading',name='Bài tập demo')).to_be_visible()
   s.get_by_role('button',name='Khóa học',exact=True).click();s.get_by_role('combobox').select_option(label='Lớp An toàn thông tin mẫu');expect(s.get_by_role('heading',name='Bài tập demo')).to_be_visible();s.get_by_label('Bài làm').fill('Bài làm giả lập');s.get_by_role('button',name='Nộp bài').click();expect(s.get_by_text('Bài đã nộp')).to_be_visible();expect(t.get_by_text('Bài làm giả lập')).to_be_visible(timeout=18000);t.get_by_label('Phản hồi').fill('Đạt yêu cầu');t.get_by_role('button',name='Lưu phản hồi').click();expect(s.get_by_text('Phản hồi: Đạt yêu cầu')).to_be_visible(timeout=18000)
   print('PASS LMS actual browser: teacher creates assignment, student submits, teacher feedback visible')
   assert not err,err
   browser.close()
 finally:
  for p,f in processes:p.terminate();p.wait(timeout=10);f.close()
