"""Narrow interface to the root-owned VPN controller; run blocking calls in a worker."""
import json
import subprocess


def control(action, node=None):
    command = ['sudo','-n','/usr/local/sbin/teavpn-xray-control',action]
    if node: command.append(node)
    result = subprocess.run(command,capture_output=True,text=True,timeout=420)
    if result.returncode:
        raise RuntimeError('VPN node operation failed; configuration is not ready')
    return json.loads(result.stdout)
