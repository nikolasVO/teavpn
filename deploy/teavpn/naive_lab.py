#!/usr/bin/env python3
"""Pinned, bounded NaiveProxy experiment. Never changes system VPN or DNS."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import secrets
import select
import shlex
import signal
import socket
import subprocess
import tarfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT/'artifacts/naive-lab'
MANIFEST = Path(__file__).with_name('naive-lab-release.json')


def private(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink(): raise ValueError('Symlink private output')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(value.encode() if isinstance(value, str) else value)


def save(path, value):
    private(path, json.dumps(value, indent=2)+'\n')


def local_asset():
    system, machine = platform.system(), platform.machine().lower()
    if system == 'Darwin' and machine in ('x86_64', 'arm64'):
        return 'mac-x64-x64' if machine == 'x86_64' else 'mac-arm64-arm64'
    if system == 'Linux' and machine in ('x86_64', 'amd64'): return 'linux-x64'
    raise ValueError('Unsupported operator platform')


def extract_binary(raw, expected, name):
    if hashlib.sha256(raw).hexdigest() != expected: raise ValueError('Release checksum mismatch')
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:xz') as archive:
        matches = [member for member in archive.getmembers() if member.name.rsplit('/', 1)[-1] == name]
        if len(matches) != 1 or not matches[0].isfile() or not 0 < matches[0].size < 100*1024*1024:
            raise ValueError('Unexpected upstream binary')
        with archive.extractfile(matches[0]) as stream: return stream.read()


def ssh_base(data):
    args = ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=2']
    if data.get('ssh_config'): args += ['-F', data['ssh_config']]
    return args


def ssh(data, args, content=None, timeout=45):
    result = subprocess.run(ssh_base(data)+[data['host'], shlex.join(args)], input=content,
        capture_output=True, timeout=timeout)
    if result.returncode: raise RuntimeError('Pinned SSH operation failed')
    return result.stdout


def prepare(host, ssh_config=None):
    if not re.fullmatch(r'(?:root@)?[a-zA-Z0-9_.-]{1,253}', host): raise ValueError('Invalid SSH target')
    if ssh_config and not Path(ssh_config).is_file(): raise ValueError('Missing SSH configuration')
    manifest = json.loads(MANIFEST.read_text())
    data = {'host': host, 'ssh_config': str(Path(ssh_config).resolve()) if ssh_config else None,
            'remote_dir': '/var/tmp/teavpn-naive-lab-'+secrets.token_hex(8)}
    binaries = {}
    for asset, name, repository, tag in [
        (local_asset(), 'naive', 'naiveproxy', manifest['client_tag']),
        ('caddy-forwardproxy-naive', 'caddy', 'forwardproxy', manifest['server_tag'])]:
        filename = ('naiveproxy-'+tag+'-'+asset if name == 'naive' else asset)+'.tar.xz'
        cache = LAB/'bin'/filename
        if cache.exists(): raw = cache.read_bytes()
        else:
            url = 'https://github.com/klzgrad/'+repository+'/releases/download/'+tag+'/'+filename
            with urllib.request.urlopen(url, timeout=45) as response: raw = response.read(100*1024*1024+1)
            if len(raw) > 100*1024*1024: raise ValueError('Release exceeds download budget')
            private(cache, raw)
        raw = extract_binary(raw, manifest['assets'][asset], name)
        binary = LAB/'bin'/name
        private(binary, raw); binary.chmod(0o700)
        binaries[name] = hashlib.sha256(raw).hexdigest()
    ssh(data, ['python3', '-c', "import os,sys;os.mkdir(sys.argv[1],0o711)", data['remote_dir']])
    for name, local in [('caddy', LAB/'bin/caddy'), ('worker.py', Path(__file__).with_name('naive_lab_remote.py'))]:
        code = "import os,sys;fd=os.open(sys.argv[1],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o755 if sys.argv[2]=='caddy' else 0o644);f=os.fdopen(fd,'wb');f.write(sys.stdin.buffer.read());f.close()"
        ssh(data, ['python3', '-c', code, data['remote_dir']+'/'+name, name], content=local.read_bytes(), timeout=60)
    code = "import hashlib,json,sys;from pathlib import Path;p=Path(sys.argv[1]);print(json.dumps({'sha256':hashlib.sha256((p/'caddy').read_bytes()).hexdigest(),'tls_ready':all((Path('/etc/teavpn/tls/teavpn.cc')/n).is_file() for n in ['fullchain.pem','privkey.pem'])}))"
    inspected = json.loads(ssh(data, ['python3', '-c', code, data['remote_dir']]))
    if inspected != {'sha256': binaries['caddy'], 'tls_ready': True}: raise RuntimeError('Remote preflight failed')
    data['binaries'] = binaries
    save(LAB/'private/settings.json', data)
    return {'prepared': True, 'client_tag': manifest['client_tag'], 'server_tag': manifest['server_tag'],
            'upstream_hashes_verified': True, 'remote_binary_verified': True}


def free_port():
    with socket.socket() as connection:
        connection.bind(('127.0.0.1', 0)); return connection.getsockname()[1]


def stop(process):
    if process and process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try: process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL); process.wait(timeout=3)


def wait_port(port, process):
    deadline = time.monotonic()+15
    while time.monotonic() < deadline and process.poll() is None:
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=.2): return
        except OSError: time.sleep(.1)
    raise RuntimeError('Lab listener did not start')


def event(process, timeout=20):
    if not select.select([process.stdout], [], [], timeout)[0]: raise RuntimeError('Lab response timeout')
    return json.loads(process.stdout.readline())


def client_config(port, forward_port, user, password):
    if not all(re.fullmatch(r'[A-Za-z0-9_-]{16,96}', value) for value in (user, password)):
        raise ValueError('Invalid lab credentials')
    return {'listen': 'socks://127.0.0.1:'+str(port),
            'proxy': 'https://'+user+':'+password+'@teavpn.cc:'+str(forward_port),
            'host-resolver-rules': 'MAP teavpn.cc 127.0.0.1'}


def curl(port, url, limit=20):
    return subprocess.run(['curl', '--disable', '--fail', '--silent', '--noproxy', '',
        '--connect-timeout', '5', '--max-time', str(limit), '--proto', '=https',
        '--proxy', 'socks5h://127.0.0.1:'+str(port), url], capture_output=True, timeout=limit+3)


def test(expected_ip, seconds=180):
    import ipaddress
    if not ipaddress.ip_address(expected_ip).is_global: raise ValueError('Expected public server IP required')
    if type(seconds) is not int or not 15 <= seconds <= 180: raise ValueError('Invalid test lifetime')
    data = json.loads((LAB/'private/settings.json').read_text())
    for name, digest in data['binaries'].items():
        if hashlib.sha256((LAB/'bin'/name).read_bytes()).hexdigest() != digest:
            raise ValueError('Local binary changed')
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(3)
    directory = LAB/'private'/run_id; directory.mkdir(mode=0o700)
    result = {'passed': False, 'run_id': run_id, 'transport': 'naive-https-h2-over-ssh',
              'proves_whitelist_bypass': False, 'public_ingress_tested': False}
    remote = tunnel = client = None
    final = None
    with (directory/'processes.log').open('wb') as log:
        try:
            remote = subprocess.Popen(ssh_base(data)+[data['host'], shlex.join([
                'python3', data['remote_dir']+'/worker.py'])], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=log, text=True, start_new_session=True)
            user, password = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
            remote.stdin.write(json.dumps({'seconds': seconds, 'sha256': data['binaries']['caddy'],
                'user': user, 'password': password})+'\n'); remote.stdin.flush()
            started = event(remote)
            if started.get('event') != 'started' or not 60000 <= started.get('uid', 0) < 64000:
                raise RuntimeError('Isolated server did not start')
            result['isolated_uid'] = started['uid']
            forward_port = free_port()
            tunnel = subprocess.Popen(ssh_base(data)+['-o', 'ExitOnForwardFailure=yes', '-N', '-L',
                '127.0.0.1:'+str(forward_port)+':127.0.0.1:'+str(started['port']), data['host']],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
            wait_port(forward_port, tunnel)
            for wrong_password in [True, False]:
                port = free_port()
                config = directory/('denied.json' if wrong_password else 'client.json')
                save(config, client_config(port, forward_port, user,
                    secrets.token_urlsafe(32) if wrong_password else password))
                client = subprocess.Popen([str(LAB/'bin/naive'), str(config)], stdin=subprocess.DEVNULL,
                    stdout=log, stderr=log, start_new_session=True)
                wait_port(port, client)
                response = curl(port, 'https://www.cloudflare.com/cdn-cgi/trace', 8 if wrong_password else 20)
                if wrong_password:
                    if response.returncode == 0: raise RuntimeError('Wrong credentials unexpectedly accepted')
                    result['wrong_credentials_rejected'] = True
                    stop(client); client = None
                    continue
                if response.returncode: raise RuntimeError('Authenticated HTTPS tunnel failed')
                trace = dict(line.split('=', 1) for line in response.stdout.decode().splitlines() if '=' in line)
                if trace.get('ip') != expected_ip: raise RuntimeError('Unexpected tunnel exit IP')
                result.update(https_trace=True, exit_ip_matches=True, certificate_verified=True, h2_only_server=True)
                start = time.monotonic()
                response = curl(port, 'https://speed.cloudflare.com/__down?bytes=262144')
                if response.returncode or len(response.stdout) != 262144: raise RuntimeError('Bounded transfer failed')
                result.update(download_bytes=len(response.stdout), download_seconds=round(time.monotonic()-start, 3))
        except Exception as error:
            result['error_type'] = type(error).__name__
        finally:
            stop(client); stop(tunnel)
            if remote:
                try:
                    remote.stdin.write('stop\n'); remote.stdin.flush()
                    final = event(remote, 20)
                    remote.wait(timeout=5)
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired): pass
                stop(remote)
                remote.stdin.close(); remote.stdout.close()
    if final:
        save(directory/'remote-final.json', final)
        result['cleanup_confirmed'] = final.get('cleanup_confirmed') is True
        result['production_unchanged'] = final.get('production_unchanged') is True
    result['passed'] = bool(result.get('download_bytes') == 262144 and result.get('wrong_credentials_rejected')
        and result.get('cleanup_confirmed') and result.get('production_unchanged') and 'error_type' not in result)
    save(LAB/'reports/latest.json', result)
    return result


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    prepare_parser = commands.add_parser('prepare')
    prepare_parser.add_argument('--host', required=True)
    prepare_parser.add_argument('--ssh-config')
    test_parser = commands.add_parser('test')
    test_parser.add_argument('--expected-ip', required=True)
    test_parser.add_argument('--seconds', type=int, default=180)
    args = parser.parse_args()
    try:
        result = prepare(args.host, args.ssh_config) if args.command == 'prepare' else test(args.expected_ip, args.seconds)
        print(json.dumps(result))
        if result.get('passed') is False: raise SystemExit(1)
    except Exception:
        print(json.dumps({'error': 'Naive lab failed; check private configuration and logs'}))
        raise SystemExit(1)
