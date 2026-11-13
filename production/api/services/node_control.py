"""Narrow interface to the root-owned VPN controller; run blocking calls in a worker."""
import json
import subprocess
import os
import socket
from pathlib import Path


def control(action, node=None):
    endpoint = os.getenv('TEAVPN_CONTROL_SOCKET', '/run/teavpn-control/control.sock')
    if 'TEAVPN_CONTROL_SOCKET' in os.environ or Path(endpoint).exists():
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(430)
            connection.connect(endpoint)
            connection.sendall(json.dumps({'action': action, 'node': node}).encode() + b'\n')
            with connection.makefile('rb') as response:
                raw = response.read(64 * 1024 * 1024 + 1)
            if len(raw) > 64 * 1024 * 1024:
                raise RuntimeError('VPN controller response too large')
        reply = json.loads(raw)
        if not reply.get('ok'):
            raise RuntimeError('VPN node operation failed; configuration is not ready')
        nodes = reply['result']
    else:
        command = ['sudo','-n','/usr/local/sbin/teavpn-xray-control',action]
        if node: command.append(node)
        result = subprocess.run(command,capture_output=True,text=True,timeout=420)
        if result.returncode:
            raise RuntimeError('VPN node operation failed; configuration is not ready')
        nodes = json.loads(result.stdout)
    if action == 'sync' and node is None and '_quorum' in nodes:
        quorum = nodes.pop('_quorum')
        if not quorum.get('ready'):
            raise RuntimeError('No authorized Russian ingress is ready')
        # Root CLI retains every failure. API readiness describes usable routes;
        # failed servers remain in the quorum's degraded_nodes for diagnosis.
        return {**{key: value for key, value in nodes.items() if value.get('ready')},
                'route_quorum': quorum}
    return nodes
