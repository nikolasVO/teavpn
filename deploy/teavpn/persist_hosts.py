#!/usr/bin/env python3
"""Preserve host-specific TeaVPN database aliases across cloud-init and reboot.

Records are operator supplied: never infer a member's address from public DNS.
In particular, keep existing loopback proxy addresses on standby/transit hosts.
This changes no replica-set configuration, application secrets or network ports.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import stat
import tempfile

BEGIN = '# BEGIN TeaVPN persistent database aliases'
END = '# END TeaVPN persistent database aliases'
CLOUD_CONFIG = '# TeaVPN manages its database aliases; preserve /etc/hosts.\nmanage_etc_hosts: false\n'
HOSTNAME = re.compile(r'mongo-[a-z0-9-]+\.teavpn\.internal')


def validate_records(document):
    if (not isinstance(document, dict) or set(document) != {'schema_version', 'records'}
            or type(document['schema_version']) is not int or document['schema_version'] != 1
            or not isinstance(document['records'], dict) or not 1 <= len(document['records']) <= 32):
        raise ValueError('Expected versioned database host records')
    records = document['records']
    for name, value in records.items():
        if not isinstance(name, str) or not HOSTNAME.fullmatch(name) or not isinstance(value, str):
            raise ValueError('Only internal MongoDB aliases are supported')
        address = ipaddress.ip_address(value)
        if (address.version != 4 or str(address) != value
                or not any(address in ipaddress.ip_network(network)
                           for network in ('10.0.0.0/8', '127.0.0.0/8'))):
            raise ValueError('Expected a private management or loopback IPv4 address')
    return records


def render(text, records):
    """Replace only managed aliases; preserve unrelated aliases, Jinja and comments."""
    output, inside = [], False
    for line in text.splitlines():
        if line == BEGIN:
            if inside:
                raise ValueError('Nested host record block')
            inside = True
            continue
        if line == END:
            if not inside:
                raise ValueError('Unmatched host record block')
            inside = False
            continue
        if inside:
            continue
        entry, separator, comment = line.partition('#')
        fields = entry.split()
        if len(fields) >= 2 and any(name in records for name in fields[1:]):
            remaining = [name for name in fields[1:] if name not in records]
            if remaining:
                output.append(fields[0] + ' ' + ' '.join(remaining)
                              + (' #' + comment if separator else ''))
            elif separator:
                output.append('#' + comment)
        else:
            output.append(line)
    if inside:
        raise ValueError('Unterminated host record block')
    body = '\n'.join(output).rstrip()
    block = '\n'.join(address + ' ' + name for name, address in sorted(records.items()))
    return body + '\n\n' + BEGIN + '\n' + block + '\n' + END + '\n'


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('Expected a regular file: ' + str(path))
    return info


def atomic_write(path, data, info=None):
    fd, temporary = tempfile.mkstemp(prefix='.teavpn-hosts-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode) if info else 0o644)
            if info:
                os.fchown(stream.fileno(), info.st_uid, info.st_gid)
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def plan(records, root=Path('/')):
    hosts = root / 'etc/hosts'
    regular(hosts)
    changes = {hosts: render(hosts.read_text(), records).encode()}
    cloud = root / 'etc/cloud'
    if cloud.is_dir():
        template = cloud / 'templates/hosts.debian.tmpl'
        if not template.exists():
            raise ValueError('Cloud-init Debian hosts template is required')
        regular(template)
        changes[template] = render(template.read_text(), records).encode()
        dropin = cloud / 'cloud.cfg.d/99-teavpn-hosts.cfg'
        if not dropin.parent.is_dir():
            raise ValueError('Cloud-init configuration directory is missing')
        changes[dropin] = CLOUD_CONFIG.encode()
    for path in changes:
        if path.exists() or path.is_symlink():
            regular(path)
    return changes


def reconcile(records, root=Path('/'), check=False):
    changes = plan(records, root)
    changed = {path: data for path, data in changes.items()
               if not path.exists() or path.read_bytes() != data}
    result = {'ready': not changed, 'changed_files': [str(p) for p in changed]}
    if check or not changed:
        return result
    # Validate the complete plan before changing any file, and retain every
    # original so a partial filesystem failure can be rolled back.
    snapshots = {path: (path.read_bytes(), regular(path)) if path.exists() else (None, None)
                 for path in changed}
    backup_root = root / 'var/backups/teavpn/host-records'
    backup_root.mkdir(parents=True, mode=0o700, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-'),
                                   dir=backup_root))
    for index, (path, (data, _)) in enumerate(snapshots.items()):
        if data is not None:
            saved = backup / str(index)
            saved.write_bytes(data)
            saved.chmod(0o600)
    manifest = backup / 'manifest.json'
    manifest.write_text(json.dumps({str(i): {'path': str(path), 'existed': data is not None}
                                   for i, (path, (data, _)) in enumerate(snapshots.items())}))
    manifest.chmod(0o600)
    applied = []
    try:
        for path, data in changed.items():
            applied.append(path)
            atomic_write(path, data, snapshots[path][1])
    except BaseException:
        for path in reversed(applied):
            data, info = snapshots[path]
            if data is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, data, info)
        raise
    return {**result, 'ready': True, 'backup': str(backup)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('apply', 'check'))
    parser.add_argument('--records', type=Path, default=Path('/etc/teavpn/host-records.json'))
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    os.umask(0o077)
    info = regular(args.records)
    if info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o022 or info.st_size > 16384:
        raise ValueError('Host records must be bounded and writable only by root')
    records = validate_records(json.loads(args.records.read_text()))
    with Path('/run/lock/teavpn-host-records.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = reconcile(records, check=args.action == 'check')
        if result['ready']:
            result['resolution_matches'] = all(socket.gethostbyname(name) == address
                                                for name, address in records.items())
            result['ready'] = result['resolution_matches']
    print(json.dumps(result))
    return 0 if result['ready'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
