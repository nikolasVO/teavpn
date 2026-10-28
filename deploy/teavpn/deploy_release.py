#!/usr/bin/env python3
"""Stage API/web as an immutable release, probe a candidate, switch with rollback on failed health."""
import json,os,pwd,secrets,shutil,subprocess,time,urllib.request,urllib.error
from pathlib import Path
from datetime import datetime,timezone
from dotenv import set_key,unset_key,dotenv_values


def health(port):
    with urllib.request.urlopen('http://127.0.0.1:'+str(port)+'/api/health',timeout=5) as response:
        data=json.load(response)
        return response.status==200 and data.get('database')=='connected'


def probe(port,path,method='GET',data=None):
    request=urllib.request.Request('http://127.0.0.1:'+str(port)+path,method=method,data=json.dumps(data).encode() if data is not None else None,headers={'content-type':'application/json'})
    try:
        with urllib.request.urlopen(request,timeout=10) as response:return response.status
    except urllib.error.HTTPError as error:return error.code


def main():
    os.umask(0o022)
    source=Path('/root/teavpn-candidate')
    Path('/opt/teavpn').mkdir(mode=0o755,exist_ok=True);Path('/opt/teavpn').chmod(0o755)
    Path('/opt/teavpn/releases').mkdir(mode=0o755,exist_ok=True);Path('/opt/teavpn/releases').chmod(0o755)
    venv=Path('/opt/teavpn/venv-3.1.0')
    for base,dirs,files in os.walk(venv):
        Path(base).chmod(0o755)
        for name in files:
            f=Path(base)/name
            if not f.is_symlink():f.chmod(0o755 if f.parent==venv/'bin' else 0o644)
    tag='3.1.0-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    release=Path('/opt/teavpn/releases')/tag;release.mkdir(parents=True,mode=0o755)
    shutil.copytree(source/'production/api',release/'api',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copytree(source/'production/web/build',release/'web')
    shutil.copyfile(source/'production/requirements.txt',release/'requirements.txt')
    for base,dirs,files in os.walk(release):
        Path(base).chmod(0o755)
        for name in files:(Path(base)/name).chmod(0o644)
    try:pwd.getpwnam('teavpn-api')
    except KeyError:subprocess.run(['useradd','--system','--home-dir','/var/lib/teavpn-api','--shell','/usr/sbin/nologin','teavpn-api'],check=True)
    account=pwd.getpwnam('teavpn-api');state=Path('/var/lib/teavpn-api');state.mkdir(mode=0o700,exist_ok=True);os.chown(state,account.pw_uid,account.pw_gid)
    envfile=Path('/var/www/vpntea/.env');env=dotenv_values(envfile)
    if not env.get('TELEGRAM_WEBHOOK_SECRET'):set_key(str(envfile),'TELEGRAM_WEBHOOK_SECRET',secrets.token_urlsafe(48))
    if not env.get('VPN_NODE_HOOK_SECRET'):set_key(str(envfile),'VPN_NODE_HOOK_SECRET',secrets.token_urlsafe(48))
    # Remove server root passwords from the API process environment after key-based node setup.
    private=Path('/etc/teavpn/legacy-bootstrap.env')
    if not private.exists():private.write_bytes(envfile.read_bytes());private.chmod(0o600)
    if env.get('REMOTE_SERVERS_JSON'):unset_key(str(envfile),'REMOTE_SERVERS_JSON')
    for key in ['VPN_SERVER_KZ1_PASSWORD','VPN_SERVER_DE1_PASSWORD','ADMIN_PASSWORD']:
        if env.get(key):unset_key(str(envfile),key)
    set_key(str(envfile),'SERVER_IP','31.130.128.100')
    set_key(str(envfile),'WEBAPP_URL','https://vpntea.store')
    set_key(str(envfile),'CORS_ORIGINS','https://vpntea.store,https://www.vpntea.store')
    envfile.chmod(0o600)
    command=['systemd-run','--unit=teavpn-candidate','--property=User=teavpn-api','--property=Group=teavpn-api','--property=WorkingDirectory='+str(release/'api'),'--property=EnvironmentFile='+str(envfile),'--setenv=TEAVPN_BACKGROUND_JOBS=false','/opt/teavpn/venv-3.1.0/bin/python','-m','uvicorn','server:app','--host','127.0.0.1','--port','18001','--no-access-log']
    subprocess.run(['systemctl','stop','teavpn-candidate'],capture_output=True)
    subprocess.run(['systemctl','reset-failed','teavpn-candidate'],capture_output=True)
    subprocess.run(command,check=True,capture_output=True)
    try:
        for _ in range(30):
            try:
                if health(18001):break
            except Exception:time.sleep(1)
        else:raise RuntimeError('Candidate failed readiness')
        checks=[('/api/auth/telegram','POST',{'init_data':'dev_mode','dev_client_id':'123456'},401),('/api/scheduler/status','GET',None,401),('/api/seed','POST',{},410),('/api/certificates/synthetic/file','GET',None,401),('/api/orders/synthetic/pay','POST',{},401),('/api/gifts/synthetic/confirm-payment','POST',{},410),('/api/payment/oxypay-webhook','POST',{'status':'approved'},400)]
        for path,method,data,expected in checks:
            actual=probe(18001,path,method,data)
            if actual!=expected:raise RuntimeError('Candidate protection check failed: '+path+' status='+str(actual))
        print(json.dumps({'candidate_ready':True,'security_http_checks':len(checks),'release':tag}),flush=True)
    finally:subprocess.run(['systemctl','stop','teavpn-candidate'],capture_output=True)
    Path('/run/sudo').mkdir(mode=0o711,exist_ok=True)
    unit=Path('/etc/systemd/system/vpntea-backend.service');old_unit=unit.read_bytes()
    rollback=Path('/var/backups/teavpn')/('backend-unit-'+tag);rollback.write_bytes(old_unit);rollback.chmod(0o600)
    nginx=Path('/etc/nginx/sites-enabled/vpntea').resolve();old_nginx=nginx.read_text()
    current=Path('/opt/teavpn/current');old_link=current.resolve() if current.exists() else None
    temp_link=Path('/opt/teavpn/current-next');temp_link.unlink(missing_ok=True);temp_link.symlink_to(release);os.replace(temp_link,current)
    nginx.write_text(old_nginx.replace('root /var/www/vpntea/frontend;','root /opt/teavpn/current/web;').replace('    location /api {','    location /downloads/ { alias /var/www/vpntea/frontend/downloads/; autoindex off; }\n    location /api {') if 'location /downloads/' not in old_nginx else old_nginx.replace('root /var/www/vpntea/frontend;','root /opt/teavpn/current/web;'))
    unit.write_text('''[Unit]
Description=TEA VPN production API
After=network-online.target mongod.service
Wants=network-online.target
[Service]
Type=simple
User=teavpn-api
Group=teavpn-api
WorkingDirectory=/opt/teavpn/current/api
EnvironmentFile=/var/www/vpntea/.env
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/teavpn/venv-3.1.0/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8001 --no-access-log
Restart=on-failure
RestartSec=3
TimeoutStopSec=30
UMask=0077
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ReadWritePaths=/var/lib/teavpn-api /run/lock /run/sudo /etc/teavpn /usr/local/etc/xray /var/backups/teavpn
[Install]
WantedBy=multi-user.target
''')
    try:
        subprocess.run(['nginx','-t'],check=True,capture_output=True)
        subprocess.run(['systemctl','daemon-reload'],check=True)
        subprocess.run(['systemctl','restart','vpntea-backend'],check=True,timeout=45)
        for _ in range(30):
            try:
                if health(8001):break
            except Exception:time.sleep(1)
        else:raise RuntimeError('Production API failed readiness')
        subprocess.run(['systemctl','reload','nginx'],check=True,timeout=20)
        with urllib.request.urlopen('https://vpntea.store/api/health',timeout=15) as response:
            if response.status!=200:raise RuntimeError('Public API health failed')
        print(json.dumps({'deployed_release':tag,'backend_user':'teavpn-api','public_api_healthy':True,'rollback_unit':str(rollback)}),flush=True)
    except Exception:
        unit.write_bytes(old_unit);nginx.write_text(old_nginx)
        if old_link:current.unlink();current.symlink_to(old_link)
        subprocess.run(['systemctl','daemon-reload'])
        subprocess.run(['systemctl','restart','vpntea-backend'],timeout=45)
        subprocess.run(['systemctl','reload','nginx'],timeout=20)
        raise RuntimeError('Deployment failed; previous service and website restored')

if __name__=='__main__':main()
