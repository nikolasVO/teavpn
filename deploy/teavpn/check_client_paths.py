#!/usr/bin/env python3
"""Measure TeaVPN entry reachability from the current network, without switching VPN."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'routers/firmware/package/files/usr/lib/teavpn'))
import worker


def measure(profile, proxy_port=None):
    if isinstance(profile, list):
        if not profile: raise ValueError('Empty subscription')
        profile = profile[0]
    if not isinstance(profile, dict) or not isinstance(profile.get('outbounds'), list):
        raise ValueError('An exported Xray JSON profile is required')
    if not 1 <= len(profile['outbounds']) <= 128: raise ValueError('Profile exceeds route budget')
    endpoints = worker.path_endpoints(profile)
    if not endpoints: raise ValueError('No supported public numeric VLESS endpoints')
    result = {'version': 1, 'checked_at': datetime.now(timezone.utc).isoformat(),
              'endpoint_count': len(endpoints), 'endpoints': [worker.probe_endpoint(row) for row in endpoints],
              'restrictions_verified': False, 'authenticated_tunnels_tested': False,
              'note': 'TCP/HTTPS evidence only; website reachability does not prove VPN or allowlist bypass.'}
    if proxy_port is not None:
        if type(proxy_port) is not int or not 1 <= proxy_port <= 65535: raise ValueError('Invalid SOCKS port')
        # Fixed independent origins; all requests explicitly use the existing
        # loopback SOCKS proxy, including DNS. Never fall back to direct WAN.
        rows = []
        for target, url in [('primary', 'https://www.gstatic.com/generate_204'),
                            ('fallback', worker.FALLBACK_PROBE)]:
            try:
                p = worker.core.command(['curl', '--disable', '--silent', '--output', '/dev/null',
                    '--write-out', '%{http_code}', '--max-time', '6', '--connect-timeout', '4',
                    '--proto', '=https', '--noproxy', '', '--proxy',
                    'socks5h://127.0.0.1:'+str(proxy_port), url], check=False, timeout=8)
                code = p.stdout.strip()
                row = {'target': target, 'curl_code': p.returncode,
                       'http_code': code if len(code) == 3 and code.isdigit() else '000'}
            except worker.core.Error:
                row = {'target': target, 'curl_code': None, 'http_code': '000'}
            rows.append(row)
            if row['curl_code'] == 0 and row['http_code'] == '204': break
        result['existing_proxy'] = {'reachable': any(row['curl_code'] == 0 and row['http_code'] == '204'
                                                   for row in rows), 'observations': rows}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--socks-port', type=int, help='Optional existing loopback SOCKS listener')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        if args.profile.stat().st_size > 262144: raise ValueError('Profile exceeds size budget')
        result = measure(json.loads(args.profile.read_text()), args.socks_port)
        output = args.output or ROOT/'artifacts/client-path-probes'/(
            datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
        os.umask(0o077)
        output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as stream: json.dump(result, stream, indent=2)
        print(json.dumps(result))
    except (OSError, ValueError, KeyError, TypeError, IndexError, worker.core.Error):
        print(json.dumps({'error': 'Cannot measure the supplied profile; no raw profile or errors are exported.'}))
        raise SystemExit(1)
