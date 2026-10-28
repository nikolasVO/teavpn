#!/usr/bin/env python3
"""Repair CDN origin HTTPS and a single shared ACME webroot; validate before reload."""
import json, shutil, subprocess, secrets
from pathlib import Path
from datetime import datetime,timezone

def main():
    root=Path('/var/www/acme/.well-known/acme-challenge');root.mkdir(parents=True,exist_ok=True,mode=0o755)
    for p in [root,root.parent,root.parent.parent]:p.chmod(0o755)
    backup=Path('/var/backups/teavpn/nginx-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));backup.mkdir(mode=0o700,parents=True)
    files=[Path('/etc/nginx/nginx.conf')]+[p.resolve() for p in Path('/etc/nginx/sites-enabled').iterdir() if p.is_file()]
    originals={str(p):p.read_bytes() for p in files}
    for i,p in enumerate(files):shutil.copyfile(p,backup/(str(i)+'-'+p.name))
    maincfg=files[0];text=maincfg.read_text()
    if 'cdn_backend' not in text:
        text=text.replace('default             xray_backend;','cdn.vpntea.store    cdn_backend;\n        default             xray_backend;').replace('    upstream xray_backend', '    upstream cdn_backend { server 127.0.0.1:8445; }\n    upstream xray_backend')
    if 'teavpn_safe' not in text:
        text=text.replace('    access_log /var/log/nginx/access.log;', '''    map $uri $teavpn_log_uri {
        ~^/api/sub/ /api/sub/redacted;
        default $uri;
    }
    log_format teavpn_safe '$remote_addr [$time_local] "$request_method $teavpn_log_uri $server_protocol" $status $body_bytes_sent';
    access_log /var/log/nginx/access.log teavpn_safe;''')
    maincfg.write_text(text)
    cdn=Path('/etc/nginx/sites-enabled/vpntea-cdn').resolve();text=cdn.read_text()
    if '127.0.0.1:8445' not in text:text=text.replace('listen 0.0.0.0:8443 ssl;','listen 0.0.0.0:8443 ssl;\n    listen 127.0.0.1:8445 ssl;')
    if 'listen 80;' not in text:text+='''\nserver {
    listen 80;
    server_name cdn.vpntea.store;
    location /.well-known/acme-challenge/ { root /var/www/acme; }
    location / { return 301 https://$host$request_uri; }
}
'''
    # Challenge must also work after a CDN HTTP->HTTPS redirect.
    if text.count('location /.well-known/acme-challenge/')<2:
        text=text.replace('    location /vpnws', '    location /.well-known/acme-challenge/ { root /var/www/acme; }\n    location /vpnws')
    cdn.write_text(text)
    website=Path('/etc/nginx/sites-enabled/vpntea').resolve();text=website.read_text()
    text=text.replace('    return 301 https://$host$request_uri;', '    location /.well-known/acme-challenge/ { root /var/www/acme; }\n    location / { return 301 https://$host$request_uri; }')
    # Only insert once in the HTTPS vhost.
    if '    location /api/ws/' in text and text.count('location /.well-known/acme-challenge/')<2:
        text=text.replace('    location /api/ws/', '    location /.well-known/acme-challenge/ { root /var/www/acme; }\n    location /api/ws/')
    website.write_text(text)
    test=subprocess.run(['nginx','-t'],capture_output=True,timeout=10)
    if test.returncode:
        for p,data in originals.items():Path(p).write_bytes(data)
        raise RuntimeError('Nginx validation failed; all edited files restored')
    subprocess.run(['systemctl','reload','nginx'],check=True,timeout=15)
    token='tea-release-'+secrets.token_hex(12);challenge=root/token;challenge.write_text(token);challenge.chmod(0o644)
    try:
        r=subprocess.run(['curl','-fsS','--max-time','20','http://cdn.vpntea.store/.well-known/acme-challenge/'+token],capture_output=True,text=True)
        if r.returncode or r.stdout.strip()!=token:raise RuntimeError('Public ACME challenge does not reach the configured webroot')
        log=backup/'certbot.log'
        with log.open('w') as output:
            result=subprocess.run(['certbot','certonly','--webroot','-w','/var/www/acme','-d','cdn.vpntea.store','--cert-name','cdn.vpntea.store','--non-interactive','--force-renewal'],stdout=output,stderr=subprocess.STDOUT,timeout=180)
        log.chmod(0o600)
        if result.returncode:raise RuntimeError('Certificate renewal failed; private diagnostic log retained at '+str(log))
        subprocess.run(['nginx','-t'],check=True,capture_output=True,timeout=10)
        subprocess.run(['systemctl','reload','nginx'],check=True,timeout=15)
        dates=subprocess.run(['openssl','x509','-in','/etc/letsencrypt/live/cdn.vpntea.store/fullchain.pem','-noout','-dates'],capture_output=True,text=True,check=True).stdout
        print(json.dumps({'origin_certificate_renewed':True,'cdn_443_enabled':True,'acme_webroot_verified':True,'certificate_dates':dates}))
    finally:challenge.unlink(missing_ok=True)

if __name__=='__main__':main()
