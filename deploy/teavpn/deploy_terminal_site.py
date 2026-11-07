#!/usr/bin/env python3
"""Publish a validated static TeaVPN build through RU1's existing TLS fallback.

The public 443 listener and Xray configuration are never changed. A private
nginx vhost on 127.0.0.1:8443 serves the site and proxies the existing API.
"""
from __future__ import annotations
import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import shlex
import subprocess
import tarfile
import tempfile

MARKER = b"teavpn-runtime:api:same-origin:v1"
ALLOWED = {".html", ".js", ".css", ".json", ".png", ".svg", ".jpg", ".jpeg", ".webp", ".ico", ".gif", ".mp4", ".txt", ".xml", ".pdf", ".woff", ".woff2", ".avif"}


def bundle(build: Path, output: Path, release: str, domain: str) -> dict:
    if not (build / "index.html").is_file():
        raise ValueError("Build has no index.html")
    files = {}
    marker = False
    for path in sorted(build.rglob("*")):
        if path.is_symlink():
            raise ValueError("Symlinks are not allowed in a public build")
        if not path.is_file() or path.suffix == ".map" or path.name == ".DS_Store":
            continue
        rel = path.relative_to(build).as_posix()
        if any(p.startswith(".") for p in Path(rel).parts) or "ACCESS" in path.name.upper() or path.suffix not in ALLOWED:
            raise ValueError(f"Unexpected public artifact: {rel}")
        content = path.read_bytes()
        marker = marker or path.suffix == ".js" and MARKER in content
        files[rel] = {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
    if not marker:
        raise ValueError("Build is not a confirmed API/same-origin build; rebuild with the deployment environment")
    manifest = {"release": release, "domain": domain, "runtime": MARKER.decode(), "files": files}
    manifest_path = output.parent / "release.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    with tarfile.open(output, "w:gz") as archive:
        for rel in files:
            archive.add(build / rel, arcname=rel, recursive=False)
        archive.add(manifest_path, arcname="release.json")
    return manifest


def nginx(domain: str) -> str:
    return r'''# Managed by TeaVPN terminal deploy. Public Xray/443 is intentionally unchanged.
map $http_origin $teavpn_terminal_origin {
    default $http_origin;
    "https://__DOMAIN__" "https://vpntea.store";
}
server {
    listen 80;
    listen [::]:80;
    server_name __DOMAIN__ www.__DOMAIN__;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/acme;
        default_type text/plain;
        try_files $uri =404;
    }
    location / { return 308 https://__DOMAIN__$request_uri; }
}
server {
    listen 127.0.0.1:8443 ssl http2;
    server_name www.__DOMAIN__;
    ssl_certificate /etc/letsencrypt/live/__DOMAIN__/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/__DOMAIN__/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    return 308 https://__DOMAIN__$request_uri;
}
server {
    listen 127.0.0.1:8443 ssl http2;
    server_name __DOMAIN__;
    ssl_certificate /etc/letsencrypt/live/__DOMAIN__/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/__DOMAIN__/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    root /var/www/teavpn-terminal/current;
    index index.html;
    client_max_body_size 1m;
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy strict-origin-when-cross-origin always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
    location ^~ /api/ {
        proxy_pass https://vpntea.store;
        proxy_http_version 1.1;
        proxy_ssl_server_name on;
        proxy_ssl_name vpntea.store;
        proxy_ssl_verify on;
        proxy_ssl_verify_depth 4;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
        proxy_set_header Host vpntea.store;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header Origin $teavpn_terminal_origin;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header Connection "";
        proxy_redirect off;
        proxy_cache off;
        proxy_read_timeout 60s;
        add_header Cache-Control "no-store" always;
    }
    location /static/ {
        try_files $uri =404;
        expires 1y;
        add_header Cache-Control "public, immutable";
        add_header X-Content-Type-Options nosniff always;
    }
    location = /release.json { add_header Cache-Control "no-store"; }
    location = /index.html { add_header Cache-Control "no-cache"; }
    location ~ /\. { deny all; }
    location / { try_files $uri $uri/ /index.html; add_header Cache-Control "no-cache"; }
}
'''.replace("__DOMAIN__", domain)


def remote_script(domain: str, release: str, archive_sha: str) -> str:
    conf = nginx(domain)
    return f'''set -Eeuo pipefail
site_domain={shlex.quote(domain)}
site_release={shlex.quote(release)}
site_base=/var/www/teavpn-terminal
site_archive=/tmp/teavpn-terminal-{release}.tar.gz
site_conf=/etc/nginx/sites-available/teavpn-{domain}.conf
site_enabled=/etc/nginx/sites-enabled/teavpn-{domain}.conf
site_backup=/var/backups/teavpn-terminal/{release}
nginx -t
systemctl is-active --quiet xray
systemctl is-active --quiet nginx
printf '%s  %s\\n' {shlex.quote(archive_sha)} "$site_archive" | sha256sum --check --status
if [ -f "$site_conf" ] && ! head -n 1 "$site_conf" | grep -q 'Managed by TeaVPN terminal deploy'; then
    echo 'Refusing to replace an unmanaged virtual host' >&2; exit 1
fi
install -d -m 0755 "$site_base/releases" "$site_backup"
if [ -e "$site_base/releases/$site_release" ]; then echo 'Release already exists' >&2; exit 1; fi
install -d -m 0755 "$site_base/releases/$site_release"
python3 - "$site_archive" "$site_base/releases/$site_release" <<'VERIFY_RELEASE'
import sys,tarfile,hashlib,json
from pathlib import Path
archive,root=sys.argv[1],Path(sys.argv[2])
with tarfile.open(archive,'r:gz') as bundle:
    bundle.extractall(root,filter='data')
manifest=json.loads((root/'release.json').read_text())
for rel,expected in manifest['files'].items():
    path=(root/rel).resolve()
    if root.resolve() not in path.parents or path.is_symlink():raise SystemExit('Invalid release path')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=expected['sha256']:raise SystemExit('Release checksum mismatch')
print('Verified',len(manifest['files']),'public files')
VERIFY_RELEASE
find "$site_base/releases/$site_release" -type d -exec chmod 0755 {{}} +
find "$site_base/releases/$site_release" -type f -exec chmod 0644 {{}} +
if [ ! -f /etc/letsencrypt/live/{domain}/fullchain.pem ]; then
    certbot certonly --non-interactive --webroot -w /var/www/acme --cert-name {domain} -d {domain} -d www.{domain} --agree-tos --register-unsafely-without-email
fi
openssl x509 -in /etc/letsencrypt/live/{domain}/fullchain.pem -checkhost {domain} -noout
openssl x509 -in /etc/letsencrypt/live/{domain}/fullchain.pem -checkhost www.{domain} -noout
site_previous=$(readlink "$site_base/current" || true)
site_had_conf=0
site_had_enabled=0
if [ -f "$site_conf" ]; then cp -a "$site_conf" "$site_backup/site.conf"; site_had_conf=1; fi
if [ -L "$site_enabled" ]; then cp -a "$site_enabled" "$site_backup/enabled"; site_had_enabled=1; fi
printf '%s\\n' "$site_previous" > "$site_backup/previous-current"
rollback() {{
    trap - ERR
    if [ "$site_had_conf" = 1 ]; then cp -a "$site_backup/site.conf" "$site_conf"; else rm -f "$site_conf"; fi
    if [ "$site_had_enabled" = 1 ]; then cp -a --remove-destination "$site_backup/enabled" "$site_enabled"; else rm -f "$site_enabled"; fi
    if [ -n "$site_previous" ]; then ln -sfn "$site_previous" "$site_base/rollback-current"; mv -Tf "$site_base/rollback-current" "$site_base/current"; else rm -f "$site_base/current"; fi
    nginx -t && systemctl reload nginx
    echo 'Deployment rolled back' >&2
}}
trap rollback ERR
cat > "$site_conf" <<'NGINX_CONFIG'
{conf}NGINX_CONFIG
ln -sfn "$site_conf" "$site_enabled"
ln -sfn "$site_base/releases/$site_release" "$site_base/next-current"
mv -Tf "$site_base/next-current" "$site_base/current"
nginx -t
systemctl reload nginx
curl --fail --silent --show-error --retry 10 --retry-all-errors --retry-delay 1 --retry-max-time 25 --connect-timeout 3 --max-time 8 --resolve {domain}:8443:127.0.0.1 https://{domain}:8443/ -o /dev/null
curl --fail --silent --show-error --retry 10 --retry-all-errors --retry-delay 1 --retry-max-time 25 --connect-timeout 3 --max-time 8 --resolve {domain}:8443:127.0.0.1 https://{domain}:8443/api/plans -o /dev/null
systemctl is-active --quiet xray
install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
cat > /etc/letsencrypt/renewal-hooks/deploy/teavpn-terminal-nginx <<'RENEW_HOOK'
#!/bin/sh
set -eu
/usr/sbin/nginx -t
/bin/systemctl reload nginx
RENEW_HOOK
chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/teavpn-terminal-nginx
rm -f "$site_archive"
trap - ERR
printf 'DEPLOYED %s %s\\n' "$site_domain" "$site_release"
'''


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, default=Path("frontend/build"))
    parser.add_argument("--host", default="201.24.50.167")
    parser.add_argument("--domain", default="vpn-free.org")
    parser.add_argument("--jump-host", help="Optional owned SSH jump host when the direct route is unavailable")
    parser.add_argument("--ssh-key", type=Path, default=Path.home() / ".ssh/id_ed25519")
    parser.add_argument("--known-hosts", type=Path, required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--prepare-only", action="store_true", help="Validate and print the nginx config without contacting a server")
    args = parser.parse_args()
    ipaddress.ip_address(args.host)
    if args.jump_host:
        ipaddress.ip_address(args.jump_host)
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,250}[a-z0-9])?", args.domain) or ".." in args.domain:
        parser.error("Invalid domain")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}", args.release):
        parser.error("Invalid release ID")
    if not args.ssh_key.is_file() or not args.known_hosts.is_file():
        parser.error("SSH key and trusted known_hosts are required")
    with tempfile.TemporaryDirectory(prefix="teavpn-public-deploy-") as temp:
        archive = Path(temp) / f"teavpn-terminal-{args.release}.tar.gz"
        manifest = bundle(args.build_dir.resolve(), archive, args.release, args.domain)
        print(f"Validated {len(manifest['files'])} public files; no source maps or private artifacts", flush=True)
        if args.prepare_only:
            print(nginx(args.domain))
            return
        options = ["-i", str(args.ssh_key), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={args.known_hosts}", "-o", "ConnectTimeout=15"]
        if args.jump_host:
            jump = ["ssh", *options, "-W", "%h:%p", f"root@{args.jump_host}"]
            options += ["-o", "ProxyCommand=" + shlex.join(jump)]
        target = f"root@{args.host}"
        subprocess.run(["scp", *options, str(archive), f"{target}:/tmp/{archive.name}"], check=True)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        subprocess.run(["ssh", *options, target, "bash -se"], input=remote_script(args.domain, args.release, digest), text=True, check=True)

if __name__ == "__main__":
    main()
