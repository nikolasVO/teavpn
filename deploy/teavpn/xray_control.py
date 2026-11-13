#!/usr/bin/env python3
"""Primary root helper. API receives no SSH keys, root credentials or arbitrary commands."""
import fcntl, json, os, subprocess, sys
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


def main():
    os.umask(0o077)
    if len(sys.argv) not in (2,3) or sys.argv[1] not in ('sync','info','stats','health','domains','drain'): raise SystemExit(2)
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
        if settings.get('distributed_lock') and action in ('sync', 'drain'):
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
        req = {'action': 'sync', 'clients': []}
    else:
        nodes = selected_nodes(nodes, registry, selected)
    if action == 'sync':
        credentials = json.loads(Path('/etc/teavpn/mongo-operator.json').read_text())
        db = MongoClient(credentials['uri'],serverSelectionTimeoutMS=10000)[credentials['database']]
        # Read AFTER the lock. Ignore API snapshots that may already be stale.
        req['clients'] = list(db.xray_clients.find({}, {'_id':0,'uuid':1,'status':1,'expires_at':1,'traffic_limit_gb':1,'traffic_used_bytes':1,'user_id':1}))
        owners={u['id']:u.get('status','active') for u in db.users.find({}, {'_id':0,'id':1,'status':1})}
        for entry in req['clients']:
            owner=entry.pop('user_id',None)
            if owner and owners.get(owner)!='active':entry['status']='disabled'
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
    if action == 'sync' and selected == 'all' and settings.get('ingress_nodes'):
        ready = [name for name in settings['ingress_nodes'] if result.get(name, {}).get('ready')]
        result['_quorum'] = {'ready': bool(ready), 'ingress_ready': ready,
                             'degraded_nodes': [name for name, value in result.items() if not value.get('ready')]}
        # A healthy service canary alone cannot prove that a newly bought
        # customer profile was installed on an unreachable ingress.
        db.xray_clients.update_many({'uuid': {'$in': [c['uuid'] for c in req['clients']]}},
                                    {'$set': {'relay_ingress_ready': ready}})
        failed = not ready
    print(json.dumps(result))
    partial = settings.get('partial_reads') and action in ('stats', 'health')
    if failed and action != 'domains' and not partial: raise SystemExit(1)

if __name__ == '__main__': main()
