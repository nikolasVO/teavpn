#!/usr/bin/env python3
"""Primary root helper. API receives no SSH keys, root credentials or arbitrary commands."""
import fcntl, json, os, subprocess, sys, time
import re
from contextlib import nullcontext
from pathlib import Path
from pymongo import MongoClient
from node_control import dispatch


def remote(node, request, timeout=120):
    cmd = ['ssh','-i','/etc/teavpn/node-control','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile=/etc/teavpn/known_hosts','-o','ConnectTimeout='+str(min(8,timeout))]
    if node.get('management_host'):
        cmd += ['-o', 'HostKeyAlias='+node['host']]
    cmd += ['root@'+node.get('management_host',node['host'])]
    result = subprocess.run(cmd,input=json.dumps(request),capture_output=True,text=True,timeout=timeout)
    if result.returncode: raise RuntimeError('Remote operation failed: '+node['name'])
    return json.loads(result.stdout)


def selected_nodes(nodes, registry, selected):
    """Retired IPs no longer block all-node provisioning, stats or expiry sync.

    Explicit operator requests can still inspect/synchronize a retired server.
    Candidate standbys stay registered and receive fresh entitlements before use.
    """
    retired = set(registry.get('retired_hosts', []))
    return [n for n in nodes if selected != 'all' or n['host'] not in retired]


def acknowledge_strict_snapshots(result, targets):
    """Delete a drained counter only after Mongo proves it was committed.

    A lost ACK repeats the same cumulative generation on the next read. The
    collector's transaction and sampled_ns check make that replay idempotent.
    """
    pending = [(name, value.get('pinned_ru', {}).get('drained', [])) for name, value in result.items()]
    if not any(samples for _, samples in pending):
        return
    from pinned_ru_stats import private_json
    credentials = private_json('/etc/teavpn/mongo-operator.json')
    connection = MongoClient(credentials['uri'], serverSelectionTimeoutMS=3000, socketTimeoutMS=3000)
    try:
        collection = connection[credentials['database']].traffic_snapshots
        by_name = dict(targets)
        for name, samples in pending:
            confirmed = []
            for sample in samples[:64]:
                identity = sample.get('spool_id', '')
                if (not isinstance(identity, str) or not re.fullmatch(r'[0-9a-f]{64}', identity)
                        or not isinstance(sample.get('generation'), str) or type(sample.get('sampled_ns')) is not int):
                    raise ValueError('Invalid strict accounting spool')
                receipt = collection.find_one({'_id': name+'-PINNED:'+sample['generation'],
                    'sampled_ns': {'$gte': sample['sampled_ns']}})
                expected = {}
                for counter in sample.get('xray', {}).get('stat', []):
                    parts = counter.get('name', '').split('>>>')
                    if len(parts) != 4 or parts[0] != 'user' or parts[3] not in ('uplink', 'downlink'):
                        continue
                    key = parts[1].split('_')[0][:8]
                    row = expected.setdefault(key, {'up': 0, 'down': 0})
                    row['up' if parts[3] == 'uplink' else 'down'] += max(0, int(counter.get('value', 0)))
                counters = (receipt or {}).get('counters', {})
                if receipt and all(counters.get(key, {}).get(direction, 0) >= value
                                   for key, row in expected.items() for direction, value in row.items()):
                    confirmed.append(identity)
            if confirmed:
                request = {'action': 'strict_stats_ack', 'spool_ids': confirmed}
                if by_name[name] is None:
                    dispatch(request)
                else:
                    remote(by_name[name], request, timeout=10)
    finally:
        connection.close()


def main():
    os.umask(0o077)
    if len(sys.argv) not in (2,3) or sys.argv[1] not in ('sync','info','stats','health','domains','drain','strict_health'): raise SystemExit(2)
    action = sys.argv[1]
    nodes = json.loads(Path('/etc/teavpn/nodes.json').read_text())
    selected = sys.argv[2] if len(sys.argv) == 3 else 'all'
    settings_file = Path('/etc/teavpn/controller.json')
    settings = json.loads(settings_file.read_text()) if settings_file.exists() else {}
    local_name = settings.get('local_node', 'TW')
    if selected != 'all' and selected not in ([local_name] if local_name else [])+[n['name'] for n in nodes]: raise SystemExit(2)
    with open('/run/lock/teavpn-controller.lock','w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        client = None
        if settings.get('distributed_lock') and action in ('sync', 'drain', 'strict_health'):
            from controller_lease import ControllerLease
            credentials = json.loads(Path('/etc/teavpn/mongo-operator.json').read_text())
            client = MongoClient(credentials['uri'], serverSelectionTimeoutMS=10000)
            lease = ControllerLease(client[credentials['database']], settings['node_id'])
        else:
            lease = nullcontext(None)
        with lease as writer:
            return execute(action, nodes, selected, local_name, writer, settings)


def execute(action, nodes, selected, local_name, writer=None, settings=None):
    settings = settings or {}
    req = {'action':action}
    registry_file = Path('/etc/teavpn/public-nodes.json')
    registry = json.loads(registry_file.read_text()) if registry_file.exists() else {}
    if action == 'drain':
        # Clear the old UUIDs when the host becomes reachable again. Never
        # include the primary/local node, and never install new users here.
        nodes = [n for n in nodes if n['host'] in set(registry.get('retired_hosts', []))]
        from retired_drain import due
        drain_path = Path('/var/lib/teavpn-control/retired-drain.json')
        drain_state = json.loads(drain_path.read_text()) if drain_path.exists() else {'schema_version': 1, 'hosts': {}}
        nodes = due(nodes, drain_state, time.time(), selected)
        req = {'action': 'sync', 'clients': []}
    else:
        nodes = selected_nodes(nodes, registry, selected)
    if action == 'sync':
        credentials = json.loads(Path('/etc/teavpn/mongo-operator.json').read_text())
        db = MongoClient(credentials['uri'],serverSelectionTimeoutMS=10000)[credentials['database']]
        # Read AFTER the lock. Ignore API snapshots that may already be stale.
        req['clients'] = list(db.xray_clients.find({}, {'_id':0,'uuid':1,'status':1,'expires_at':1,'traffic_limit_gb':1,'traffic_used_bytes':1,'user_id':1,'pinned_ru_enrolled':1}))
        if any('pinned_ru_enrolled' in row and type(row['pinned_ru_enrolled']) is not bool for row in req['clients']):
            raise ValueError('Strict entitlement marker must be boolean')
        owners={u['id']:u.get('status','active') for u in db.users.find({}, {'_id':0,'id':1,'status':1})}
        for entry in req['clients']:
            owner=entry.pop('user_id',None)
            if owner and owners.get(owner)!='active':entry['status']='disabled'
    if action == 'strict_health':
        from pinned_ru_service_health import export_from_mongo
        credentials = json.loads(Path('/etc/teavpn/mongo-operator.json').read_text())
        connection = MongoClient(credentials['uri'], serverSelectionTimeoutMS=3000, socketTimeoutMS=3000)
        try:
            req['snapshot'] = export_from_mongo(connection[credentials['database']])
        finally:
            connection.close()
    result = {}; failed = False
    targets = ([] if action == 'drain' or not local_name else [(local_name,None)]) + [(n['name'],n) for n in nodes]
    for name,node in targets:
        if selected not in ('all',name): continue
        if writer:
            req['fence'] = writer.token()
        try:
            result[name] = json.loads(subprocess.run(['/usr/local/sbin/teavpn-node-control'],input=json.dumps(req),capture_output=True,text=True,timeout=60,check=True).stdout) if node is None else remote(node,req,timeout=10 if action == 'drain' else 120)
            if action == 'stats':
                result[name]['billable'] = node.get('accounting', True) if node else settings.get('accounting', True)
        except Exception as e: result[name] = {'ready':False,'error':type(e).__name__}; failed=True
        if action == 'drain':
            from retired_drain import record
            from node_control import atomic_json
            drain_state = record(drain_state, node['host'],
                result[name].get('ready') is True and result[name].get('clients') == 0, time.time())
            drain_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            atomic_json(drain_path, drain_state)
    if action == 'stats':
        try:
            acknowledge_strict_snapshots(result, targets)
        except Exception:
            # Return counters even when ACK/Mongo is unavailable; retain spool.
            pass
    if action == 'sync' and selected == 'all' and settings.get('ingress_nodes'):
        ready = [name for name in settings['ingress_nodes'] if result.get(name, {}).get('ready')]
        result['_quorum'] = {'ready': bool(ready), 'ingress_ready': ready,
                             'strict_ingress_ready': [name for name in settings['ingress_nodes']
                                 if result.get(name, {}).get('strict_ready') is True],
                             'degraded_nodes': [name for name, value in result.items() if not value.get('ready')]}
        # A healthy service canary alone cannot prove that a newly bought
        # customer profile was installed on an unreachable ingress.
        db.xray_clients.update_many({'uuid': {'$in': [c['uuid'] for c in req['clients']]}},
                                    {'$set': {'relay_ingress_ready': ready,
                                              'direct_fallback_ready': [name for name, value in result.items()
                                                  if value.get('ready') and value.get('direct_fallback_ready') is True]}})
        failed = not ready
    print(json.dumps(result))
    partial = settings.get('partial_reads') and action in ('stats', 'health')
    if failed and action != 'domains' and not partial: raise SystemExit(1)

if __name__ == '__main__': main()
