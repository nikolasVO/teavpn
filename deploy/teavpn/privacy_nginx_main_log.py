#!/usr/bin/env python3
"""Disable nginx's inherited main/stream error log without deleting old files.

The existing HTTP-specific policy is not sufficient for stream errors. Run as
root after reviewing the current nginx.conf. Preserve its bytes after the new
main-context directive, validate before reload, and restore on failure.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone

PREFIX = b'# TeaVPN privacy: cover inherited stream and main error logging.\nerror_log /dev/null emerg;\n'


def main():
    os.umask(0o077)
    path = Path('/etc/nginx/nginx.conf')
    if path.is_symlink() or not path.is_file() or path.stat().st_uid != 0:
        raise ValueError('Expected root-owned regular nginx.conf')
    old = path.read_bytes()
    if old.startswith(PREFIX):
        print(json.dumps({'already_applied': True, 'sha256': hashlib.sha256(old).hexdigest()}))
        return
    backup = Path('/var/backups/teavpn/nginx-main-privacy') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup.mkdir(parents=True, mode=0o700, exist_ok=False)
    shutil.copy2(path, backup / 'nginx.conf')
    def replace(raw):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as target:
            temporary = Path(target.name)
            target.write(raw)
        try:
            shutil.copystat(path, temporary)
            os.chown(temporary, path.stat().st_uid, path.stat().st_gid)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    try:
        replace(PREFIX + old)
        subprocess.run(['nginx', '-t'], check=True, capture_output=True)
        subprocess.run(['systemctl', 'reload', 'nginx'], check=True, capture_output=True)
    except Exception:
        replace(old)
        subprocess.run(['nginx', '-t'], check=True, capture_output=True)
        subprocess.run(['systemctl', 'reload', 'nginx'], check=True, capture_output=True)
        raise
    print(json.dumps({'applied': True, 'before_sha256': hashlib.sha256(old).hexdigest(),
                      'after_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                      'backup': str(backup), 'nginx_test': True, 'reload': True,
                      'old_log_files_preserved': True}))


if __name__ == '__main__':
    main()
