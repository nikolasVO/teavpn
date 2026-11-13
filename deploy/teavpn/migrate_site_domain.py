#!/usr/bin/env python3
"""Migrate the published website without rebuilding unrelated workspace changes.

Run prepare/activate on the gateway first, then on the API host. Backups and
environment snapshots stay root-only on their original hosts. VPN listeners,
credentials, database contents, and existing API URLs are not changed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
import urllib.request

NEW_DOMAIN = "teavpn.cc"
OLD_DOMAIN = "vpn-free.org"
API_DOMAIN = "vpntea.store"
STATE = Path("/var/backups/teavpn-domain")
BASE = Path("/var/www/teavpn-terminal")
ENVIRONMENT = Path("/var/www/vpntea/.env")
OLD_SITE = Path(f"/etc/nginx/sites-enabled/teavpn-{OLD_DOMAIN}.conf")
NEW_SITE = Path(f"/etc/nginx/sites-available/teavpn-{NEW_DOMAIN}.conf")
NEW_ENABLED = Path(f"/etc/nginx/sites-enabled/teavpn-{NEW_DOMAIN}.conf")
TEXT = {".html", ".json", ".txt", ".xml", ".css"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def domain(value):
    if not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*\.[a-z]{2,63}", value):
        raise ValueError("Invalid domain")
    return value


def proxy(primary=NEW_DOMAIN, origin_variable="$teavpn_terminal_origin", websocket=False):
    extra = ("        proxy_set_header Upgrade $http_upgrade;\n"
             "        proxy_set_header Connection $teavpn_terminal_connection;\n") if websocket else "        proxy_set_header Connection \"\";\n"
    return f"""        proxy_pass https://{API_DOMAIN};
        proxy_http_version 1.1;
        proxy_ssl_server_name on;
        proxy_ssl_name {API_DOMAIN};
        proxy_ssl_verify on;
        proxy_ssl_verify_depth 4;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
        proxy_set_header Host {API_DOMAIN};
        proxy_set_header Authorization $http_authorization;
        proxy_set_header Origin {origin_variable};
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Real-IP $remote_addr;
{extra}        proxy_redirect https://{API_DOMAIN}/ https://{primary}/;
        proxy_cache off;
        proxy_read_timeout {86400 if websocket else 60}s;
"""


def nginx(primary=NEW_DOMAIN, legacy=(OLD_DOMAIN,)):
    primary = domain(primary)
    legacy = tuple(domain(value) for value in legacy)
    if primary in legacy or len(set(legacy)) != len(legacy):
        raise ValueError("Duplicate domain")
    origins = "\n".join(f'    "https://{name}" "https://{API_DOMAIN}";'
                        for host in (primary, *legacy) for name in (host, "www." + host))
    config = f"""# Managed by TeaVPN terminal deploy. Public Xray/443 is intentionally unchanged.
map $http_origin $teavpn_terminal_origin {{
    default $http_origin;
{origins}
}}
map $http_upgrade $teavpn_terminal_connection {{
    default upgrade;
    '' close;
}}
"""
    for host in (primary, *legacy):
        config += f"""server {{
    listen 80;
    listen [::]:80;
    server_name {host} www.{host};
    location ^~ /.well-known/acme-challenge/ {{
        root /var/www/acme;
        default_type text/plain;
        try_files $uri =404;
    }}
    location / {{ return 308 https://{primary}$request_uri; }}
}}
"""
    config += f"""server {{
    listen 127.0.0.1:8443 ssl http2;
    server_name www.{primary};
    ssl_certificate /etc/letsencrypt/live/{primary}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{primary}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    return 308 https://{primary}$request_uri;
}}
"""
    for host in (primary, *legacy):
        names = host if host == primary else f"{host} www.{host}"
        config += f"""server {{
    listen 127.0.0.1:8443 ssl http2;
    server_name {names};
    ssl_certificate /etc/letsencrypt/live/{host}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{host}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    root /var/www/teavpn-terminal/current;
    index index.html;
    client_max_body_size 1m;
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy strict-origin-when-cross-origin always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
    location ^~ /.well-known/acme-challenge/ {{ root /var/www/acme; try_files $uri =404; }}
    location ^~ /api/ws/ {{
{proxy(primary, websocket=True)}        add_header Cache-Control "no-store" always;
    }}
    location = /api {{
{proxy(primary)}        add_header Cache-Control "no-store" always;
    }}
    location ^~ /api/ {{
{proxy(primary)}        add_header Cache-Control "no-store" always;
    }}
    location /static/ {{
        try_files $uri =404;
        expires 1y;
        add_header Cache-Control "public, immutable";
        add_header X-Content-Type-Options nosniff always;
    }}
    location ~ /\\. {{ deny all; }}
"""
        if host == primary:
            # Retain administration, downloads and historical callback pages.
            config += f"""    location ~ ^/(admin|assets|legacy|mobile-auth|router-tools|downloads|club|cards|stats|invitations|referral|join|gift|gifts|privacy)(/|$) {{
{proxy(primary)}    }}
    location ~ ^/payment/(callback|success)(/|$) {{
{proxy(primary)}    }}
    location = /release.json {{ add_header Cache-Control "no-store" always; }}
    location = /index.html {{ add_header Cache-Control "no-cache" always; }}
    location / {{ try_files $uri $uri/ /index.html; add_header Cache-Control "no-cache" always; }}
"""
        else:
            config += f"    location / {{ return 308 https://{primary}$request_uri; }}\n"
        config += "}\n"
    return config


def migrate_public(source, target, tag):
    source, target = Path(source), Path(target)
    manifest = json.loads((source / "release.json").read_text())
    files = {p.relative_to(source).as_posix(): p for p in source.rglob("*") if p.is_file()}
    if any(p.is_symlink() for p in source.rglob("*")) or set(files) != set(manifest["files"]) | {"release.json"}:
        raise ValueError("Public release has unreviewed entries")
    for name, expected in manifest["files"].items():
        if digest(files[name]) != expected["sha256"]:
            raise ValueError("Public release checksum differs: " + name)
    if any(p.suffix in {".gz", ".br"} or "service-worker" in p.name or "precache" in p.name for p in files.values()):
        raise ValueError("Compressed assets or service worker require a separate review")
    if b"integrity=" in (source / "index.html").read_bytes():
        raise ValueError("SRI requires a separate review")
    shutil.copytree(source, target)
    replacements = {}
    for name in manifest["files"]:
        path = target / name
        before = path.read_bytes()
        after = before.replace(OLD_DOMAIN.encode(), NEW_DOMAIN.encode())
        if before == after:
            continue
        if path.suffix == ".js":
            if not re.fullmatch(r"main\.[a-f0-9]+\.js", path.name):
                raise ValueError("Chunk changes require a separate review")
            renamed = "static/js/main." + hashlib.sha256(after).hexdigest()[:12] + ".js"
            (target / renamed).write_bytes(after)
            replacements[name] = renamed
            # Keep the original immutable URL for tabs already open on the old domain.
        elif path.suffix in TEXT:
            path.write_bytes(after)
        else:
            raise ValueError("Unexpected domain reference: " + name)
    if len(replacements) != 1:
        raise ValueError("Expected exactly one canonical-site bundle")
    for name in ("index.html", "asset-manifest.json"):
        path = target / name
        value = path.read_text()
        for old, new in replacements.items():
            value = value.replace(old, new)
        path.write_text(value)
    manifest.update(release=tag, domain=NEW_DOMAIN, migrated_from=manifest["release"])
    manifest["files"] = {}
    for path in sorted(target.rglob("*")):
        if path.is_dir():
            path.chmod(0o755)
        elif path.is_file() and path.name != "release.json":
            path.chmod(0o644)
            manifest["files"][path.relative_to(target).as_posix()] = {"sha256": digest(path), "bytes": path.stat().st_size}
    target.chmod(0o755)
    (target / "release.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (target / "release.json").chmod(0o644)
    return replacements


def patch_environment(source):
    values = {}
    for line in source.splitlines():
        match = re.fullmatch(r"([A-Z][A-Z0-9_]*)=(.*)", line)
        if match and match[1] in {"WEBAPP_URL", "CORS_ORIGINS", "GOOGLE_AUTH_ORIGINS"}:
            if match[1] in values:
                raise ValueError("Duplicate public environment key")
            words = shlex.split(match[2], comments=True)
            values[match[1]] = words[0] if words else ""
    changes = {"WEBAPP_URL": f"https://{NEW_DOMAIN}"}
    for key in ("CORS_ORIGINS", "GOOGLE_AUTH_ORIGINS"):
        existing = values.get(key, f"https://{API_DOMAIN},https://{OLD_DOMAIN}").split(",")
        required = [f"https://{host}" for host in (NEW_DOMAIN, "www." + NEW_DOMAIN, OLD_DOMAIN, "www." + OLD_DOMAIN, API_DOMAIN)]
        changes[key] = ",".join(dict.fromkeys(v.strip() for v in existing + required if v.strip()))
    lines = []
    for line in source.splitlines():
        key = line.split("=", 1)[0]
        lines.append(key + "=" + shlex.quote(changes.pop(key)) if key in changes else line)
    lines.extend(key + "=" + shlex.quote(value) for key, value in changes.items())
    return "\n".join(lines) + "\n"


def run(*args, timeout=30):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        # Do not echo commands, environment contents, or arbitrary service logs.
        raise RuntimeError(f"{Path(args[0]).name} failed ({result.returncode})")
    return result.stdout


def write_state(directory, meta):
    path = directory / "state.json"
    path.write_text(json.dumps(meta, indent=2) + "\n")
    path.chmod(0o600)


def switch(target):
    temp = BASE / "domain-next"
    temp.unlink(missing_ok=True)
    temp.symlink_to(target)
    temp.replace(BASE / "current")


def wait_api():
    for _ in range(25):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8001/api/plans", timeout=3) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(1)
    raise RuntimeError("API did not become healthy")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("gateway", "backend"))
    parser.add_argument("action", choices=("prepare", "activate", "rollback"))
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    if os.geteuid() != 0 or not re.fullmatch(r"domain-[0-9]{8}T[0-9]{6}Z", args.tag):
        parser.error("Requires root and a timestamped domain tag")
    directory = STATE / (args.tag + "-" + args.role)
    if args.action == "prepare":
        directory.mkdir(mode=0o700, parents=True, exist_ok=False)
        directory.chmod(0o700)
        meta = {"role": args.role, "status": "prepared", "prepared_at": datetime.now(timezone.utc).isoformat()}
        if args.role == "gateway":
            run("nginx", "-t")
            if NEW_SITE.exists() or NEW_ENABLED.exists() or not OLD_SITE.is_symlink():
                raise ValueError("Unexpected website baseline")
            old_config = OLD_SITE.read_text()
            if not old_config.startswith("# Managed by TeaVPN terminal deploy."):
                raise ValueError("Unexpected website owner")
            previous = (BASE / "current").resolve(strict=True)
            meta.update(previous=str(previous), old_config=str(OLD_SITE.resolve()), old_sha=digest(OLD_SITE))
            (directory / "nginx.original").write_text(old_config)
            (directory / "nginx.candidate").write_text(nginx())
            meta["bundles"] = migrate_public(previous, BASE / "releases" / args.tag, args.tag)
            cert = Path(f"/etc/letsencrypt/live/{NEW_DOMAIN}/fullchain.pem")
            if not cert.exists():
                run("certbot", "certonly", "--non-interactive", "--webroot", "-w", "/var/www/acme",
                    "--cert-name", NEW_DOMAIN, "-d", NEW_DOMAIN, "-d", "www." + NEW_DOMAIN,
                    "--agree-tos", "--register-unsafely-without-email", timeout=180)
            for host in (NEW_DOMAIN, "www." + NEW_DOMAIN):
                run("openssl", "x509", "-in", str(cert), "-checkhost", host, "-noout")
        else:
            meta["env_sha"] = digest(ENVIRONMENT)
            shutil.copyfile(ENVIRONMENT, directory / "env.original")
            (directory / "env.original").chmod(0o600)
            (directory / "env.candidate").write_text(patch_environment(ENVIRONMENT.read_text()))
            (directory / "env.candidate").chmod(0o600)
        write_state(directory, meta)
    else:
        meta = json.loads((directory / "state.json").read_text())
        if meta["role"] != args.role:
            raise ValueError("Role mismatch")
        rollback = args.action == "rollback"
        if not rollback and meta["status"] != "prepared":
            raise ValueError("Migration is not prepared")
        if args.role == "gateway":
            if not rollback and ((BASE / "current").resolve() != Path(meta["previous"]) or digest(OLD_SITE) != meta["old_sha"]):
                raise ValueError("Published website changed since preparation")
            try:
                if rollback:
                    OLD_SITE.unlink(missing_ok=True)
                    OLD_SITE.symlink_to(meta["old_config"])
                    NEW_ENABLED.unlink(missing_ok=True)
                    switch(meta["previous"])
                else:
                    shutil.copyfile(directory / "nginx.candidate", NEW_SITE)
                    NEW_SITE.chmod(0o644)
                    NEW_ENABLED.symlink_to(NEW_SITE)
                    OLD_SITE.unlink()
                    switch(BASE / "releases" / args.tag)
                run("nginx", "-t")
                run("systemctl", "reload", "nginx")
                run("systemctl", "is-active", "--quiet", "xray")
            except Exception:
                NEW_ENABLED.unlink(missing_ok=True)
                if not OLD_SITE.exists():
                    OLD_SITE.symlink_to(meta["old_config"])
                switch(meta["previous"])
                run("nginx", "-t")
                run("systemctl", "reload", "nginx")
                raise
        else:
            if not rollback and digest(ENVIRONMENT) != meta["env_sha"]:
                raise ValueError("Backend environment changed since preparation")
            try:
                ENVIRONMENT.write_bytes((directory / ("env.original" if rollback else "env.candidate")).read_bytes())
                run("systemctl", "restart", "vpntea-backend", timeout=45)
                wait_api()
            except Exception:
                ENVIRONMENT.write_bytes((directory / "env.original").read_bytes())
                run("systemctl", "restart", "vpntea-backend", timeout=45)
                wait_api()
                raise
        meta["status"] = "rolled_back" if rollback else "active"
        write_state(directory, meta)
    print(json.dumps({"role": args.role, "action": args.action, "tag": args.tag, "status": meta["status"]}))


if __name__ == "__main__":
    main()
