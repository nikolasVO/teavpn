#!/usr/bin/env python3
"""Install restricted node helpers using the existing operator access once."""
import json, os, shutil, subprocess, tarfile
from pathlib import Path
from dotenv import dotenv_values
BASE=Path('/usr/local/lib/teavpn')


def install_local():
    os.umask(0o077)
    BASE.mkdir(parents=True,exist_ok=True,mode=0o755)
    for name in ['node_control.py','harden_xray.py','xray_control.py']:
        shutil.copyfile(Path(__file__).parent/name,BASE/name);(BASE/name).chmod(0o644)
    for name,module in [('teavpn-node-control','node_control'),('teavpn-xray-control','xray_control')]:
        p=Path('/usr/local/sbin')/name
        p.write_text('#!/usr/bin/python3\nimport sys\nsys.path.insert(0,"/usr/local/lib/teavpn")\nfrom '+module+' import main\nmain()\n');p.chmod(0o755)
    config=Path('/etc/teavpn');config.mkdir(mode=0o711,exist_ok=True)
    key=config/'node-control'
    if not key.exists(): subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-f',str(key)],check=True,capture_output=True)
    env=dotenv_values('/var/www/vpntea/.env'); nodes=json.loads(env.get('REMOTE_SERVERS_JSON') or dotenv_values('/etc/teavpn/legacy-bootstrap.env')['REMOTE_SERVERS_JSON'])
    keys=dict(line.strip().split('=',1) for line in Path('/root/xray-keys.txt').read_text().splitlines() if '=' in line)
    (config/'xray-public.json').write_text(json.dumps({k:keys[k] for k in ['PUBLIC_KEY','SHORT_ID']}));(config/'xray-public.json').chmod(0o644)
    (config/'nodes.json').write_text(json.dumps([{'name':n['name'],'host':n['host']} for n in nodes]));(config/'nodes.json').chmod(0o644)
    shutil.copyfile('/root/.ssh/known_hosts',config/'known_hosts');(config/'known_hosts').chmod(0o644)
    public=key.with_suffix('.pub').read_text().strip()
    timer='''[Unit]
Description=Enforce local TEA VPN access deadlines
[Timer]
OnBootSec=90
OnUnitActiveSec=60
RandomizedDelaySec=5
[Install]
WantedBy=timers.target
'''
    service='''[Unit]
Description=Enforce TEA VPN access deadlines from the local manifest
After=xray.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/teavpn-node-control --expire
'''
    Path('/etc/systemd/system/teavpn-expiry.service').write_text(service)
    Path('/etc/systemd/system/teavpn-expiry.timer').write_text(timer)
    bundle={name:(BASE/name).read_text() for name in ['node_control.py','harden_xray.py']}
    bundle['public']=public;bundle['timer']=timer;bundle['service']=service
    code='''import json,os,sys,subprocess
from pathlib import Path
os.umask(0o077)
data=json.load(sys.stdin)
base=Path('/usr/local/lib/teavpn');base.mkdir(parents=True,exist_ok=True,mode=0o755)
for name in ['node_control.py','harden_xray.py']:
 p=base/name;p.write_text(data[name]);p.chmod(0o644)
p=Path('/usr/local/sbin/teavpn-node-control');p.write_text('#!/usr/bin/python3\\nimport sys\\nsys.path.insert(0,"/usr/local/lib/teavpn")\\nfrom node_control import main\\nmain()\\n');p.chmod(0o755)
ssh=Path('/root/.ssh');ssh.mkdir(mode=0o700,exist_ok=True)
p=ssh/'authorized_keys';current=p.read_text() if p.exists() else ''
if data['public'].split()[1] not in current:
 with p.open('a') as f:f.write('\\nrestrict,from="31.130.128.100",command="/usr/local/sbin/teavpn-node-control" '+data['public']+'\\n')
p.chmod(0o600)
Path('/etc/systemd/system/teavpn-expiry.service').write_text(data['service'])
Path('/etc/systemd/system/teavpn-expiry.timer').write_text(data['timer'])
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','enable','--now','teavpn-expiry.timer'],check=True,capture_output=True)
print(json.dumps({'installed':True}))
'''
    import base64
    # Encoded program is public tooling, not credentials. Payload travels over encrypted SSH stdin.
    command='python3 -c '+__import__('shlex').quote(code)
    for node in nodes:
        child=dict(os.environ,SSHPASS=node['password'])
        r=subprocess.run(['sshpass','-e','ssh','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','root@'+node['host'],command],input=json.dumps(bundle),capture_output=True,text=True,env=child,timeout=60)
        if r.returncode:raise RuntimeError('Node helper installation failed: '+node['name'])
        print(json.dumps({'node':node['name'],'installed':True}),flush=True)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','enable','--now','teavpn-expiry.timer'],check=True,capture_output=True)
    sudoers=Path('/etc/sudoers.d/teavpn-api')
    sudoers.write_text('teavpn-api ALL=(root) NOPASSWD: /usr/local/sbin/teavpn-xray-control\n');sudoers.chmod(0o440)
    subprocess.run(['visudo','-cf',str(sudoers)],check=True,capture_output=True)
    test=subprocess.run(['/usr/local/sbin/teavpn-xray-control','health'],capture_output=True,text=True,timeout=150)
    if test.returncode:raise RuntimeError('Key-based controller health check failed')
    print(test.stdout.strip())

if __name__=='__main__':install_local()
