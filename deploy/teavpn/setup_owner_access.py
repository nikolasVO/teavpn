#!/usr/bin/env python3
"""Install the owner's existing public key. Password auth is disabled only after external key verification."""
import json,os,subprocess
from pathlib import Path

CODE='''import json,sys,os
from pathlib import Path
key=json.load(sys.stdin)['public_key'].strip()
if not key.startswith('ssh-ed25519 '):raise ValueError('Expected an Ed25519 owner public key')
ssh=Path('/root/.ssh');ssh.mkdir(mode=0o700,exist_ok=True);ssh.chmod(0o700)
p=ssh/'authorized_keys';existing=p.read_text() if p.exists() else ''
if key.split()[1] not in existing:
 with p.open('a') as f:f.write('\\n'+key+'\\n')
p.chmod(0o600)
print(json.dumps({'owner_public_key_installed':True,'host_key':Path('/etc/ssh/ssh_host_ed25519_key.pub').read_text().strip()}))
'''


def main():
    import shlex
    key=Path('/root/teavpn-owner.pub').read_text().strip();payload=json.dumps({'public_key':key})
    result=subprocess.run(['python3','-c',CODE],input=payload,capture_output=True,text=True,check=True)
    print(json.dumps({'node':'local','result':json.loads(result.stdout)}),flush=True)
    if not Path('/var/www/vpntea/.env').exists():return
    from dotenv import dotenv_values
    env=dotenv_values('/etc/teavpn/legacy-bootstrap.env')
    for node in json.loads(env['REMOTE_SERVERS_JSON']):
        result=subprocess.run(['sshpass','-e','ssh','-o','StrictHostKeyChecking=yes','root@'+node['host'],'python3 -c '+shlex.quote(CODE)],env=dict(os.environ,SSHPASS=node['password']),input=payload,capture_output=True,text=True,timeout=30)
        if result.returncode:raise RuntimeError('Owner key installation failed: '+node['name'])
        print(json.dumps({'node':node['name'],'host':node['host'],'result':json.loads(result.stdout)}),flush=True)

if __name__=='__main__':main()
