#!/usr/bin/env python3
"""Read-only release preflight. Run with the API virtualenv on an application host.

Before deployment pass --candidate-scope /path/to/candidate/access_scopes.py.

No backup job is started: the standard job prunes historical archives. Output
contains aggregates and receipts, never customer rows, credentials or log lines.
"""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def backup_receipt():
    base = Path('/var/backups/teavpn')
    path = base / 'last-success.json'
    if not path.is_file():
        return {'ready': False, 'reason': 'missing receipt'}
    receipt = json.loads(path.read_text())
    archive = base / 'daily' / Path(receipt['archive']).name
    result = {k: receipt.get(k) for k in ('created_at', 'restore_verified', 'offsite_verified', 'bytes')}
    result['exists'] = archive.is_file()
    if archive.is_file():
        digest = hashlib.sha256()
        with archive.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        result['checksum_matches'] = digest.hexdigest() == receipt.get('sha256')
    created = datetime.strptime(receipt['created_at'], '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
    result['age_hours'] = round((datetime.now(timezone.utc) - created).total_seconds() / 3600, 2)
    result['ready'] = all(result.get(k) is True for k in
                          ('exists', 'checksum_matches', 'restore_verified', 'offsite_verified')) and 0 <= result['age_hours'] <= 24
    return result


async def scope_report(db):
    # Import the candidate policy, but compare against the live authorization
    # function. No grants/orders/session fields are changed by either function.
    from services.mobile_account import allowed_profile
    from services.access_scopes import permits_mobile_export
    counts = Counter()
    async for client in db.xray_clients.find({}):
        counts['profiles'] += 1
        permitted = await permits_mobile_export(db, client)
        if not permitted:
            counts['candidate_scope_denied'] += 1
        if client.get('user_id') and await allowed_profile(db, client, client['user_id']):
            counts['live_mobile_eligible'] += 1
            if not permitted:
                counts['live_mobile_would_lose_access'] += 1
                counts['affected_ownership_' + str(client.get('ownership', 'unspecified'))] += 1
                counts['affected_active_sessions'] += await db.mobile_sessions.count_documents({
                    'user_id': client['user_id'], 'status': 'active',
                    'expires_at': {'$gt': datetime.now(timezone.utc).isoformat()}})
    # A nonzero difference requires an entitlement review before activation;
    # a router label alone is not evidence that an independent purchase is absent.
    return {'counts': dict(counts), 'ready': counts['live_mobile_would_lose_access'] == 0}


async def main():
    # Match the running service's configuration without echoing credentials.
    pid = subprocess.run(['systemctl', 'show', 'vpntea-backend', '--property=MainPID', '--value'],
                         capture_output=True, text=True, check=True).stdout.strip()
    for item in Path('/proc/' + pid + '/environ').read_bytes().split(b'\0'):
        if b'=' in item:
            key, value = item.split(b'=', 1)
            os.environ[key.decode()] = value.decode()
    from motor.motor_asyncio import AsyncIOMotorClient
    operator = json.loads(Path('/etc/teavpn/mongo-operator.json').read_text())
    client = AsyncIOMotorClient(operator['uri'], serverSelectionTimeoutMS=5000, socketTimeoutMS=15000)
    try:
        db = client[operator['database']]
        report = {'observed_at_utc': datetime.now(timezone.utc).isoformat(),
                  'release': str(Path('/opt/teavpn/current').resolve()),
                  'backup': backup_receipt(), 'disk_free_bytes': shutil.disk_usage('/opt/teavpn').free,
                  'nginx_config_ok': subprocess.run(['nginx', '-t'], capture_output=True).returncode == 0,
                  'scope': await scope_report(db)}
        report['ready'] = (report['backup']['ready'] and report['scope']['ready']
                           and report['nginx_config_ok'] and report['disk_free_bytes'] > 2 * 1024**3)
        print(json.dumps(report))
    finally:
        client.close()


if __name__ == '__main__':
    sys.path.insert(0, '/opt/teavpn/current/api')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate-scope')
    args = parser.parse_args()
    if args.candidate_scope:
        import types
        module = types.ModuleType('services.access_scopes')
        exec(compile(Path(args.candidate_scope).read_text(), args.candidate_scope, 'exec'), module.__dict__)
        sys.modules[module.__name__] = module
    asyncio.run(main())
