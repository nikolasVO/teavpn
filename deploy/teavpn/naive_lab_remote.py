"""Ephemeral NaiveProxy H2 server, controlled by pinned SSH stdin only."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import resource
import secrets
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time


def state():
    paths = ['/usr/local/etc/xray/config.json', '/etc/teavpn/manifest.json',
             '/etc/teavpn/tls/teavpn.cc/fullchain.pem', '/etc/teavpn/tls/teavpn.cc/privkey.pem']
    return {'hashes': {name: hashlib.sha256(Path(name).read_bytes()).hexdigest()
                      for name in paths if Path(name).is_file()},
            'services': {name: subprocess.run(['systemctl', 'is-active', name], capture_output=True,
                text=True, timeout=5).stdout.strip() for name in
                ['xray.service', 'teavpn-ingress-front.service', 'nginx.service']}}


def free_port():
    with socket.socket() as connection:
        connection.bind(('127.0.0.1', 0))
        return connection.getsockname()[1]


def caddyfile(directory, port, user, password):
    if not all(re.fullmatch(r'[A-Za-z0-9_-]{16,96}', value) for value in [user, password]):
        raise ValueError('Invalid ephemeral credentials')
    return '''{
 admin off
 auto_https off
 order forward_proxy before respond
 servers {
  protocols h2
 }
}
:%d {
 bind 127.0.0.1
 tls %s/fullchain.pem %s/privkey.pem
 forward_proxy {
  basic_auth %s %s
  hide_ip
  hide_via
  probe_resistance
  ports 443
  acl {
   deny 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.168.0.0/16 224.0.0.0/3 ::/128 ::1/128 fc00::/7 fe80::/10 ff00::/8
   allow all
  }
 }
 respond "TeaVPN HTTPS transport test" 200
}
''' % (port, directory, directory, user, password)


def stop(process):
    if process and process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=3)


def unused_uid():
    occupied = {row.pw_uid for row in pwd.getpwall()}
    for path in Path('/proc').glob('[0-9]*/status'):
        try:
            match = re.search(r'^Uid:\s+(\d+)', path.read_text(), re.M)
            if match: occupied.add(int(match[1]))
        except OSError:
            pass
    for _ in range(100):
        candidate = 60000 + secrets.randbelow(4000)
        if candidate not in occupied: return candidate
    raise RuntimeError('No isolated UID available')


def serve(base, request):
    if (os.geteuid() != 0 or request.get('seconds') not in range(15, 181)
            or hashlib.sha256((base/'caddy').read_bytes()).hexdigest() != request.get('sha256')):
        raise ValueError('Invalid lab preflight')
    before = state()
    if before['services']['xray.service'] != 'active':
        raise ValueError('Production is not ready')
    directory = Path(tempfile.mkdtemp(prefix='run-', dir=base))
    process = None
    uid, port = unused_uid(), free_port()
    interrupted = [False]
    for signum in [signal.SIGTERM, signal.SIGINT, signal.SIGHUP]:
        signal.signal(signum, lambda *_: interrupted.__setitem__(0, True))
    try:
        for name in ['fullchain.pem', 'privkey.pem']:
            shutil.copyfile(Path('/etc/teavpn/tls/teavpn.cc')/name, directory/name)
        (directory/'Caddyfile').write_text(caddyfile(directory, port, request['user'], request['password']))
        for path in directory.iterdir():
            path.chmod(0o600); os.chown(path, uid, uid)
        os.chown(directory, uid, uid)
        def isolated():
            os.setgroups([]); os.setgid(uid); os.setuid(uid); os.umask(0o077); os.nice(10)
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
            resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
            resource.setrlimit(resource.RLIMIT_FSIZE, (2*1024*1024, 2*1024*1024))
        with (directory/'server.log').open('w+b') as log:
            process = subprocess.Popen([str(base/'caddy'), 'run', '--config', str(directory/'Caddyfile'),
                '--adapter', 'caddyfile'], cwd=directory, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                start_new_session=True, preexec_fn=isolated,
                env={'PATH': '/usr/bin:/bin', 'HOME': str(directory), 'GOMAXPROCS': '2', 'GOMEMLIMIT': '96MiB'})
            print(json.dumps({'event': 'started', 'port': port, 'uid': uid, 'before': before}), flush=True)
            deadline = time.monotonic() + request['seconds']
            reason = 'deadline'
            while time.monotonic() < deadline and not interrupted[0] and process.poll() is None:
                readable, _, _ = select.select([sys.stdin], [], [], .25)
                if readable:
                    sys.stdin.readline(); reason = 'controller_closed'; break
                try:
                    rss = re.search(r'^VmRSS:\s+(\d+)', (Path('/proc')/str(process.pid)/'status').read_text(), re.M)
                    if rss and int(rss[1]) > 192*1024:
                        reason = 'memory_limit'; break
                except OSError:
                    pass
            stop(process)
            log.seek(0, 2); log.seek(max(0, log.tell()-8192)); tail = log.read().decode('utf-8', 'replace')
        shutil.rmtree(directory)
        print(json.dumps({'event': 'finished', 'reason': reason, 'cleanup_confirmed': True,
            'production_unchanged': state() == before, 'private_log': tail}), flush=True)
    finally:
        stop(process)
        if directory.exists(): shutil.rmtree(directory)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        base = Path(__file__).resolve().parent
        if not re.fullmatch(r'/var/tmp/teavpn-naive-lab-[0-9a-f]{16}', str(base)):
            raise ValueError('Invalid lab directory')
        line = sys.stdin.readline(4097)
        if len(line) > 4096 or not line.endswith('\n'): raise ValueError('Invalid request')
        serve(base, json.loads(line))
    except Exception:
        print(json.dumps({'event': 'error', 'message': 'Naive lab failed; inspect private logs'}), flush=True)
        sys.exit(1)
