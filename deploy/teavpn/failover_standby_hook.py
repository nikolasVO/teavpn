#!/usr/bin/env python3
"""Prepare a warm standby already installed and registered with the controller.

No arbitrary SSH bootstrap and no trust-on-first-use. The candidate must have a
pinned host key, restricted command key, configured ingress/egress, TLS, quotas,
and a unique inventory name. New Timeweb instances need a separate bootstrap
implementation before this hook can accept them.
"""
import json
from pathlib import Path
import subprocess
import sys


def control(action, name):
    result = subprocess.run(['/usr/local/sbin/teavpn-xray-control', action, name],
                            capture_output=True, text=True, timeout=100, check=True)
    return json.loads(result.stdout)[name]


def prepare(request, operation=control, inventory=None):
    job, node = request['operation'], request['node']
    standby = next((s for s in node.get('standbys', []) if s['id'] == job.get('standby_id')), None)
    if not standby:
        # Never mistake a newly-created VM for a configured VPN gateway.
        return {'service_ready': False, 'reason': 'secure_bootstrap_required'}
    inventory = inventory if inventory is not None else json.loads(Path('/etc/teavpn/nodes.json').read_text())
    matches = [n for n in inventory if n['name'] == standby['controller_name']]
    if len(matches) != 1 or matches[0]['host'] != standby['server']['address']:
        raise ValueError('Standby must be registered under a distinct, pinned controller identity')
    name = standby['controller_name']
    # This reads current entitlements from MongoDB under the existing root lock.
    synced = operation('sync', name)
    health = operation('health', name)
    if not synced.get('ready') or any(health.get(s) != 'active' for s in ('xray', 'nginx', 'teavpn-expiry.timer')):
        return {'service_ready': False}
    stats = operation('stats', name)
    if not stats.get('generation') or 'xray' not in stats:
        return {'service_ready': False}
    public = operation('info', name)
    overrides = {}
    for tag in node['outbound_tags']:
        entry = dict(standby['overrides'][tag])
        if entry['address'] != standby['server']['address']:
            raise ValueError('Connection address does not match the prepared standby')
        if 'reality' in tag:
            entry.update(public_key=public['PUBLIC_KEY'], short_id=public['SHORT_ID'])
        overrides[tag] = entry
    return {'service_ready': True, 'overrides': overrides}


def main():
    try:
        print(json.dumps(prepare(json.load(sys.stdin))))
    except Exception as error:
        # Subprocess stdout/stderr may include credentials; suppress exception text.
        print(json.dumps({'service_ready': False, 'error': type(error).__name__}))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
