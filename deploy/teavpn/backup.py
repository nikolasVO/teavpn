#!/usr/bin/env python3
"""Restore-verified Mongo backup, encrypted for the owner's existing age identity."""
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml
from pymongo import MongoClient

BASE = Path('/var/backups/teavpn')


def dump_uri(uri):
    parsed = urlsplit(uri)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.setdefault('authSource', parsed.path.lstrip('/') or 'admin')
    return urlunsplit((parsed.scheme, parsed.netloc, '/', urlencode(query), ''))


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def private_json(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise ValueError('Backup configuration must be a root-owned private regular file')
    return json.loads(path.read_text())


def run(command, log, timeout=600, **kwargs):
    with log.open('ab') as output:
        return subprocess.run(command, stdout=output, stderr=subprocess.STDOUT,
                              check=True, timeout=timeout, **kwargs)


def sftp(config, batch, log):
    host = str(ipaddress.ip_address(config['host']))
    alias = str(ipaddress.ip_address(config.get('identity', host)))
    user = config.get('user', 'teavpn-backup')
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,31}', user):
        raise ValueError('Invalid backup account')
    command = ['sftp', '-q', '-b', '-', '-i', '/etc/teavpn/backup-upload',
               '-o', 'IdentitiesOnly=yes', '-o', 'BatchMode=yes',
               '-o', 'ConnectTimeout=12', '-o', 'StrictHostKeyChecking=yes',
               '-o', 'UserKnownHostsFile=/etc/teavpn/backup-known-hosts',
               '-o', 'HostKeyAlias=' + alias, user + '@' + host]
    run(command, log, input=batch.encode())


def restore_dump(work, dump, dbname, log):
    data = work / 'restore'
    data.mkdir()
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    command = ['mongod', '--dbpath', str(data), '--bind_ip', '127.0.0.1',
               '--port', str(port), '--nounixsocket', '--wiredTigerCacheSizeGB',
               '0.25', '--logpath', str(work / 'restore-mongod.log')]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    restored = MongoClient('mongodb://127.0.0.1:' + str(port), serverSelectionTimeoutMS=1000)
    try:
        for _ in range(40):
            try:
                restored.admin.command('ping')
                break
            except Exception:
                if process.poll() is not None:
                    raise RuntimeError('Isolated restore server failed')
                time.sleep(.5)
        else:
            raise RuntimeError('Isolated restore server not ready')
        run(['mongorestore', '--host', '127.0.0.1', '--port', str(port),
             '--archive=' + str(dump), '--gzip', '--oplogReplay',
             '--numParallelCollections=2'], log)
        counts = {name: restored[dbname][name].count_documents({}) for name in
                  ['users', 'admins', 'orders', 'certificates', 'xray_clients',
                   'wallet_ledger', 'payment_receipts']}
        if not counts['users'] or not counts['admins']:
            raise RuntimeError('Restore verification failed: core accounts absent')
        validation = restored[dbname].command('validate', 'users')
        if validation.get('valid') is not True:
            raise RuntimeError('Restored account collection invalid')
        return counts
    finally:
        restored.close()
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        shutil.rmtree(data)


def config_archive(work, log):
    # Downloads are immutable public builds and remain outside daily archives.
    # Store the active release and terminal symlink target explicitly.
    paths = ['etc/teavpn', 'etc/nginx', 'etc/letsencrypt', 'etc/mongod.conf',
             'etc/systemd/system', 'etc/sudoers.d/teavpn-api', 'etc/ssh',
             'etc/wireguard', 'etc/hosts', 'etc/ufw', 'etc/sysctl.d',
             'usr/local/lib/teavpn', 'usr/local/sbin/teavpn-xray-control',
             'usr/local/sbin/teavpn-node-control',
             'root/.ssh', 'var/www/vpntea']
    existing = [name for name in paths if Path('/' + name).exists()]
    required = {'etc/teavpn', 'etc/nginx', 'etc/systemd/system', 'root/.ssh'}
    if not required <= set(existing):
        raise RuntimeError('Required backup paths missing')
    exclusions = ['--exclude=frontend/downloads', '--exclude=node_modules',
                  '--exclude=__pycache__', '--exclude=*.log', '--exclude=*.sock']
    run(['tar', '-czf', str(work / 'files.tar.gz'), *exclusions, '-C', '/', *existing], log)
    current = Path('/opt/teavpn/current')
    terminal = Path('/var/www/teavpn-terminal/current')
    if not current.is_dir() or not terminal.is_dir():
        raise RuntimeError('Active application or terminal release absent')
    for name, target in [('release.tar.gz', current), ('terminal.tar.gz', terminal)]:
        run(['tar', '-czf', str(work / name), *exclusions, '-C', str(target.resolve()), '.'], log)
    return {'release': str(current.resolve()), 'terminal': str(terminal.resolve()),
            'downloads': 'Excluded immutable public builds; replicated on both application hosts'}


def retain_local(destination, days, max_bytes):
    archives = sorted(destination.glob('teavpn-*.tar.age'), key=lambda p: p.stat().st_mtime, reverse=True)
    total = 0
    now = time.time()
    for index, path in enumerate(archives):
        size = path.stat().st_size
        if index and (path.stat().st_mtime < now - days * 86400 or total + size > max_bytes):
            path.unlink()
            path.with_suffix(path.suffix + '.sha256').unlink(missing_ok=True)
        else:
            total += size


def main():
    os.umask(0o077)
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open('/run/lock/teavpn-backup.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as lock:
        info = os.fstat(lock.fileno())
        if info.st_uid != 0 or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ValueError('Backup lock must be a root-owned private regular file')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = private_json(Path('/etc/teavpn/backup.json'))
        credentials = private_json(Path('/etc/teavpn/mongo-operator.json'))
        dbname = credentials['database']
        destination = BASE / 'daily'
        destination.mkdir(mode=0o700, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        with tempfile.TemporaryDirectory(prefix='backup-', dir=BASE) as temp:
            work = Path(temp)
            log = work / 'backup.log'
            try:
                dump_config = work / 'dump.yml'
                # Full replica-set dump with oplog; no database restriction.
                uri = dump_uri(credentials['uri'])
                dump_config.write_text(yaml.safe_dump({'uri': uri}))
                dump_config.chmod(0o600)
                dump = work / 'mongo.archive.gz'
                run(['mongodump', '--config', str(dump_config), '--oplog',
                     '--archive=' + str(dump), '--gzip', '--numParallelCollections=2'], log)
                dump_config.unlink()
                counts = restore_dump(work, dump, dbname, log)
                releases = config_archive(work, log)
                manifest = {'created_at': stamp, 'database': dbname, 'restore_verified': True,
                            'restored_counts': counts, 'releases': releases,
                            'files': {p.name: digest(p) for p in work.glob('*.gz')}}
                (work / 'manifest.json').write_text(json.dumps(manifest, indent=2))
                archive = work / 'backup.tar'
                members = ['mongo.archive.gz', 'files.tar.gz', 'release.tar.gz',
                           'terminal.tar.gz', 'manifest.json']
                run(['tar', '-cf', str(archive), '-C', str(work), *members], log)
                encrypted = destination / ('teavpn-' + stamp + '.tar.age')
                recipient = Path('/etc/teavpn/backup-recipient.txt').read_text().strip()
                run(['age', '-r', recipient, '-o', str(encrypted), str(archive)], log)
                checksum = encrypted.with_suffix(encrypted.suffix + '.sha256')
                encrypted_digest = digest(encrypted)
                checksum.write_text(encrypted_digest + '  ' + encrypted.name + '\n')
                sftp(config, 'put ' + str(encrypted) + ' /incoming/' + encrypted.name + '.partial\n'
                     'rename /incoming/' + encrypted.name + '.partial /incoming/' + encrypted.name + '\n'
                     'put ' + str(checksum) + ' /incoming/' + checksum.name + '\n', log)
                downloaded = work / 'uploaded.age'
                sftp(config, 'get /incoming/' + encrypted.name + ' ' + str(downloaded) + '\n', log)
                if digest(downloaded) != encrypted_digest:
                    raise RuntimeError('Encrypted offsite archive checksum mismatch')
                status = {'created_at': stamp, 'archive': encrypted.name, 'sha256': encrypted_digest,
                          'bytes': encrypted.stat().st_size, 'restore_verified': True,
                          'offsite_verified': True, 'offsite_identity': config['identity'],
                          'restored_counts': counts, 'releases': releases}
                status_path = BASE / 'last-success.json'
                temporary = status_path.with_suffix('.new')
                temporary.write_text(json.dumps(status, indent=2))
                os.replace(temporary, status_path)
                retain_local(destination, config.get('local_days', 7), config.get('local_max_bytes', 2147483648))
                print(json.dumps(status))
            except Exception:
                if log.exists():
                    shutil.copyfile(log, BASE / 'last-failure.log')
                    (BASE / 'last-failure.log').chmod(0o600)
                raise


if __name__ == '__main__':
    main()
