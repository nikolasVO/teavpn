#!/usr/bin/env python3
"""Run on independent owner-controlled networks, with preconfigured local VPNs.

Each target's SOCKS listener must use the indicated node/generation without
balancing or direct fallback. Fetch known content, not merely TCP/TLS or ping.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlparse

import httpx


def fetch(check, port=None):
    if urlparse(check['url']).scheme != 'https' or len(check['sha256']) != 64:
        raise ValueError('HTTPS and an expected content hash are required')
    command = ['curl', '--silent', '--fail', '--location', '--max-redirs', '2',
               '--proto', '=https', '--proto-redir', '=https', '--max-time', '20',
               '--connect-timeout', '8', '--max-filesize', '1048576', '--noproxy', '', '--proxy', '']
    if port is not None:
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError('Invalid local SOCKS port')
        command += ['--socks5-hostname', '127.0.0.1:' + str(port)]
    result = subprocess.run(command + [check['url']], capture_output=True, timeout=25)
    return (result.returncode == 0 and len(result.stdout) >= 512
            and hashlib.sha256(result.stdout).hexdigest() == check['sha256'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    configuration = json.loads(Path(args.config).read_text())
    endpoint = configuration['api_url'].rstrip('/')
    if urlparse(endpoint).scheme != 'https':
        raise ValueError('The reporting API must use HTTPS')
    # Must be at least two independently hosted, fixed, >=512-byte test files.
    checks = configuration['checks']
    if len({urlparse(c['url']).hostname for c in checks}) < 2:
        raise ValueError('Configure two independent HTTPS test origins')
    direct = [fetch(check) for check in checks]
    with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
        for target in configuration['targets']:
            tunneled = [fetch(c, target['socks_port']) if ok else False for c, ok in zip(checks, direct)]
            report = {'node_id': target['node_id'], 'generation': target['generation'],
                      'outbound_tag': target['outbound_tag'],
                      'sequence': time.time_ns(), 'internet_ok': any(direct), 'tunnel_ok': any(tunneled)}
            response = client.post(endpoint + '/api/infrastructure/probe-reports', json=report,
                                   headers={'X-Teavpn-Probe-ID': configuration['probe_id'],
                                            'X-Teavpn-Probe-Token': configuration['token']})
            if response.status_code != 200:
                raise RuntimeError('Probe report rejected; verify private credentials and API reachability')
    print(json.dumps({'reported': len(configuration['targets'])}))


if __name__ == '__main__':
    main()
