#!/usr/bin/env python3
"""Align existing main-host webroot renewals and reload nginx after successful issuance."""
import json,re,shutil,subprocess
from pathlib import Path
from datetime import datetime,timezone


def main():
    backup=Path('/var/backups/teavpn')/('renewal-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));backup.mkdir(mode=0o700,parents=True)
    updated=[]
    for name in ['vpntea.store','tw.vpntea.store','cdn.vpntea.store']:
        file=Path('/etc/letsencrypt/renewal')/(name+'.conf')
        source=file.read_text()
        if not re.search(r'^authenticator\s*=\s*webroot\s*$',source,flags=re.M):raise RuntimeError('Existing renewal uses an unexpected authenticator: '+name)
        shutil.copyfile(file,backup/file.name);(backup/file.name).chmod(0o600)
        lines=[];mapping=False
        for line in source.splitlines():
            if line.strip()=='[[webroot_map]]':mapping=True
            elif line.lstrip().startswith('['):mapping=False
            if re.match(r'^webroot_path\s*=',line):line='webroot_path = /var/www/acme,'
            elif mapping and '=' in line and not line.lstrip().startswith('#'):
                key,_=line.split('=',1);line=key.rstrip()+' = /var/www/acme'
            lines.append(line)
        file.write_text('\n'.join(lines)+'\n');updated.append(name)
    hooks=Path('/etc/letsencrypt/renewal-hooks/deploy');hooks.mkdir(parents=True,exist_ok=True)
    hook=hooks/'teavpn-reload-nginx';hook.write_text('#!/bin/sh\nset -eu\n/usr/sbin/nginx -t\n/bin/systemctl reload nginx\n');hook.chmod(0o755)
    subprocess.run(['/bin/sh','-n',str(hook)],check=True)
    subprocess.run(['/usr/sbin/nginx','-t'],capture_output=True,check=True)
    print(json.dumps({'renewal_webroots_aligned':updated,'deploy_hook_installed':True}))

if __name__=='__main__':main()
