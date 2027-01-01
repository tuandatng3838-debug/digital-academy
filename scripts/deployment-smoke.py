"""Synthetic loopback TLS + two independent PostgreSQL clusters. No target-host acceptance."""
import os,secrets,socket,ssl,subprocess,sys,tempfile,time
from pathlib import Path
import httpx
from sqlalchemy import create_engine,text
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'apps/api'))
from migrations.runner import upgrade

def free_port(host):
    with socket.socket() as s:s.bind((host,0));return s.getsockname()[1]
def run(cmd,**kw):subprocess.run(list(map(str,cmd)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,**kw)

bin_dir=Path(os.environ.get('ACADEMY_PG_BIN','/usr/lib/postgresql/17/bin'))
share_dir=os.environ.get('ACADEMY_PG_SHARE')
with tempfile.TemporaryDirectory() as temp:
    base=Path(temp);clusters=[];processes=[];certs=[];urls={};origins={};profiles={'office':'127.0.0.1','lms':'127.0.0.2'};demo_password=secrets.token_urlsafe(24)
    try:
        for profile,host in profiles.items():
            folder=base/profile;folder.mkdir(mode=0o700);pw=secrets.token_urlsafe(30);pwfile=folder/'pw';pwfile.write_text(pw);pwfile.chmod(0o600);pgport=free_port(host);pguser='academy_'+profile+'_test'
            command=[bin_dir/'initdb','-D',folder/'pg','--username='+pguser,'--auth=scram-sha-256','--pwfile='+str(pwfile),'--no-locale','--encoding=UTF8']
            if share_dir:command+=['-L',share_dir]
            run(command);run([bin_dir/'pg_ctl','-D',folder/'pg','-l',folder/'pg.log','-o',f"-p {pgport} -c listen_addresses={host} -c unix_socket_directories=''",'-w','start']);clusters.append(folder/'pg')
            url=URL.create('postgresql+psycopg',username=pguser,password=pw,host=host,port=pgport,database='postgres');admin=create_engine(url,isolation_level='AUTOCOMMIT',hide_parameters=True)
            with admin.connect() as db:db.execute(text('CREATE DATABASE academy TEMPLATE template0'))
            admin.dispose();url=url.set(database='academy');urls[profile]=url
            eng=create_engine(url,hide_parameters=True)
            with eng.begin() as db:upgrade(db,profile,'tls-'+profile)
            eng.dispose()
            cert=folder/'cert.pem';key=folder/'key.pem';run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',key,'-out',cert,'-days','1','-subj',f'/CN={host}','-addext',f'subjectAltName=IP:{host}']);key.chmod(0o600);certs.append(cert)
            port=free_port(host);origin=f'https://{host}:{port}';origins[profile]=origin
            env={k:v for k,v in os.environ.items() if not k.startswith('ACADEMY_')};env.update(ACADEMY_PROFILE=profile,ACADEMY_DEPLOYMENT_ID='tls-'+profile,ACADEMY_DATABASE_URL=url.render_as_string(hide_password=False),ACADEMY_STORAGE_ROOT=str(folder/'files'),ACADEMY_ORIGIN=origin,ACADEMY_DEMO='1',ACADEMY_AI_MODE='disabled',ACADEMY_DEMO_PASSWORD=demo_password)
            log=(folder/'app.log').open('w');p=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:create_app','--factory','--host',host,'--port',str(port),'--ssl-keyfile',str(key),'--ssl-certfile',str(cert)],cwd=root/'apps/api',env=env,stdout=log,stderr=log);processes.append((p,log))
            trust=ssl.create_default_context(cafile=str(cert))
            with httpx.Client(verify=trust,trust_env=False,timeout=2) as client:
                for _ in range(100):
                    try:
                        if client.get(origin+'/api/ready').status_code==200:break
                    except httpx.HTTPError:pass
                    if p.poll() is not None:raise RuntimeError('Synthetic app startup failed')
                    time.sleep(.15)
                else:raise RuntimeError('Synthetic app readiness failed')
        for source,target in [('office','lms'),('lms','office')]:
            wrong=urls[target].set(username=urls[source].username,password=urls[source].password);eng=create_engine(wrong,hide_parameters=True,connect_args={'connect_timeout':2})
            try:
                try:
                    with eng.connect(): pass
                except OperationalError:pass
                else:raise RuntimeError('Cross-profile DB credentials accepted')
            finally:eng.dispose()
        trust=ssl.create_default_context(cadata='\n'.join(c.read_text() for c in certs))
        with httpx.Client(verify=trust,trust_env=False,timeout=5) as client:
            for profile,user in [('office','staff1'),('lms','teacher1')]:
                origin=origins[profile];assert client.get(origin+'/api/auth/me').status_code==401
                r=client.post(origin+'/api/auth/login',headers={'Origin':origin},json={'username':user,'password':demo_password});assert r.status_code==200 and 'Secure' in r.headers['set-cookie'] and 'HttpOnly' in r.headers['set-cookie']
                assert client.get(origin+'/api/auth/me').json()['user']['username']==user
            assert client.get(origins['office']+'/api/courses').status_code==404
            for profile,origin in origins.items():
                req=client.build_request('GET',origin+'/api/auth/me');cookie=req.headers.get('cookie','');assert 'academy_'+profile+'_session=' in cookie and 'academy_'+('lms' if profile=='office' else 'office')+'_session=' not in cookie
            assert client.post(origins['office']+'/api/auth/logout',headers={'Origin':origins['lms']}).status_code==403
        print('PASS: separate TLS hosts, Secure cookies, distinct PostgreSQL SCRAM identities and cross-profile denial')
    finally:
        for process,log in processes:
            process.terminate();process.wait(timeout=10);log.close()
        for cluster in clusters:
            try:run([bin_dir/'pg_ctl','-D',cluster,'-m','fast','-w','stop'])
            except Exception:pass
