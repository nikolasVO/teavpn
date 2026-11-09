#!/usr/bin/env python3
"""Restricted, root-owned node helper. SSH forced command; accepts bounded JSON only."""
import copy, fcntl, json, os, re, secrets, subprocess, sys, tempfile, time, uuid, urllib.request
import yaml
from pathlib import Path
from datetime import datetime, timezone
from harden_xray import harden, PRIVATE_TARGETS

CONFIG = Path('/usr/local/etc/xray/config.json')
MANIFEST = Path('/etc/teavpn/clients.json')
ACCESS_LOG = Path('/var/log/xray/access.log')
DOMAIN_STATE = Path('/etc/teavpn/domains-offset.json')
ACCESS_LINE = re.compile(r'^(\d{4})/(\d\d)/(\d\d) (\d\d:\d\d:\d\d)\S* from \S+ accepted (?:tcp|udp):(\S+):(\d+) \[[^\]]*\] email: (\S+)')
IP_HOST = re.compile(r'^[\d.]+$|^\[')


def active(clients, now=None):
    now = now or datetime.now(timezone.utc)
    result = []
    for c in clients:
        uuid.UUID(c['uuid'])
        if c.get('status') not in ('active', 'provisioning'): continue
        expiry = c.get('expires_at')
        if expiry and datetime.fromisoformat(expiry.replace('Z', '+00:00')) <= now: continue
        quota = c.get('traffic_limit_gb')
        if quota and c.get('traffic_used_bytes', 0) >= float(quota) * 1073741824: continue
        result.append(c)
    if len(result) > 10000: raise ValueError('Too many clients')
    return result


def candidate(current, clients, bindings=None):
    config = harden(current)
    for inbound in config.get('inbounds', []):
        if inbound.get('port') in (2053,10085,8080,8081,2084):inbound['listen']='127.0.0.1'
        if inbound.get('protocol') != 'vless': continue
        settings = inbound['settings']
        old = {c['id']: c for c in settings.get('clients', [])}
        reality = inbound.get('streamSettings', {}).get('security') == 'reality'
        settings['clients'] = []
        for c in active(clients):
            entry = copy.deepcopy(old.get(c['uuid'], {'id':c['uuid'], 'email':c['uuid']}))
            if reality: entry['flow'] = 'xtls-rprx-vision'
            else: entry.pop('flow', None)
            settings['clients'].append(entry)
    # Optional additive infrastructure. Missing manifests preserve legacy output.
    # Read only root-owned bindings; never infer authorization from email prefixes.
    infrastructure_present = (bindings is not None or Path('/etc/teavpn/infra-bindings.json').exists()
                              or any(str(item.get('tag','')).startswith('teavpn-infra-') for item in config.get('outbounds',[])))
    if infrastructure_present:
        from infra_bindings import apply_bindings, read_manifest
        route_bindings = read_manifest() if bindings is None else bindings
        config = apply_bindings(config, route_bindings, {c['uuid'] for c in active(clients)})
    return config


def atomic_json(target, data):
    fd, name = tempfile.mkstemp(dir=target.parent, prefix='.teavpn-', suffix='.json')
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(name,target)
    finally: Path(name).unlink(missing_ok=True)


def sync_hysteria(clients):
    target=Path('/etc/hysteria/config.yaml')
    if not target.exists():return
    old=target.read_bytes();config=yaml.safe_load(old)
    if config.get('auth',{}).get('type')!='userpass':raise RuntimeError('Unsupported Hysteria authentication')
    updated=copy.deepcopy(config)
    updated['auth']['userpass']={c['uuid'][:8]:c['uuid'] for c in active(clients)}
    updated['acl']={'inline':['reject('+cidr+')' for cidr in PRIVATE_TARGETS]+['direct(all)']}
    stats=updated.get('trafficStats',{})
    if stats:
        stats['listen']='127.0.0.1:25413'
        if stats.get('secret')=='teavpnstats':stats['secret']=secrets.token_urlsafe(48)
    if config==updated:target.chmod(0o600);return
    backup=Path('/var/backups/teavpn/hysteria');backup.mkdir(mode=0o700,parents=True,exist_ok=True)
    copyfile=backup/(str(time.time_ns())+'.yaml');copyfile.write_bytes(old);copyfile.chmod(0o600)
    fd,name=tempfile.mkstemp(dir=target.parent,prefix='.teavpn-',suffix='.yaml')
    try:
        with os.fdopen(fd,'w') as handle:yaml.safe_dump(updated,handle)
        os.replace(name,target);target.chmod(0o600)
        subprocess.run(['systemctl','restart','hysteria-server'],capture_output=True,timeout=30,check=True)
        # A unit being active only at process launch does not prove that YAML parsed successfully.
        time.sleep(1)
        subprocess.run(['systemctl','is-active','--quiet','hysteria-server'],capture_output=True,timeout=5,check=True)
    except Exception:
        target.write_bytes(old);target.chmod(0o600)
        subprocess.run(['systemctl','restart','hysteria-server'],capture_output=True,timeout=30)
        raise RuntimeError('Hysteria update failed; previous configuration restored')
    finally:Path(name).unlink(missing_ok=True)
    for f in sorted(backup.glob('*.yaml'),key=lambda p:p.stat().st_mtime)[:-30]:f.unlink()


def hysteria_stats():
    target=Path('/etc/hysteria/config.yaml')
    if not target.exists():return None
    config=yaml.safe_load(target.read_text());stats=config.get('trafficStats')
    if not stats:return None
    # Fixed loopback endpoint; a config file cannot turn the helper into an arbitrary HTTP client.
    request=urllib.request.Request('http://127.0.0.1:25413/traffic',headers={'Authorization':str(stats['secret'])})
    with urllib.request.urlopen(request,timeout=5) as response:data=json.load(response)
    generation=subprocess.run(['systemctl','show','hysteria-server','-p','InvocationID','--value'],capture_output=True,text=True,timeout=5,check=True).stdout.strip()
    return {'generation':generation,'counters':{str(key)[:8]:{'up':int(v.get('tx',0)),'down':int(v.get('rx',0))} for key,v in data.items()}}


def sync(clients):
    current = json.loads(CONFIG.read_text())
    updated = candidate(current, clients)
    MANIFEST.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    # The manifest is retried by a local timer if a central sync is interrupted.
    atomic_json(MANIFEST, clients)
    sync_hysteria(clients)
    if Path('/etc/teavpn/infra-awg-peers.json').exists():
        from infra_awg_control import sync_entitlements
        sync_entitlements(clients)
    if current == updated: return {'ready':True,'changed':False,'clients':len(active(clients))}
    fd, filename = tempfile.mkstemp(dir=CONFIG.parent, prefix='.candidate-',suffix='.json')
    old = CONFIG.read_bytes()
    try:
        with os.fdopen(fd,'w') as f: json.dump(updated,f)
        test = subprocess.run(['/usr/local/bin/xray','run','-test','-config',filename],capture_output=True,timeout=20)
        if test.returncode: raise RuntimeError('Configuration validation failed')
        backup = Path('/var/backups/teavpn/xray'); backup.mkdir(mode=0o700,parents=True,exist_ok=True)
        rollback = backup/(str(time.time_ns())+'.json'); rollback.write_bytes(old); rollback.chmod(0o600)
        os.replace(filename,CONFIG); CONFIG.chmod(0o600)
        r = subprocess.run(['systemctl','restart','xray'],capture_output=True,timeout=30)
        alive = subprocess.run(['systemctl','is-active','--quiet','xray'],capture_output=True,timeout=5)
        if r.returncode or alive.returncode:
            CONFIG.write_bytes(old); CONFIG.chmod(0o600)
            subprocess.run(['systemctl','restart','xray'],capture_output=True,timeout=30)
            raise RuntimeError('Node failed to start; previous configuration restored')
        # Bounded configuration history; full daily backups are retained separately.
        for f in sorted(backup.glob('*.json'),key=lambda p:p.stat().st_mtime)[:-30]: f.unlink()
        return {'ready':True,'changed':True,'clients':len(active(clients))}
    finally: Path(filename).unlink(missing_ok=True)


def domains():
    # Incremental read of the access log; rotation (new inode or shrink) restarts from the beginning.
    st = ACCESS_LOG.stat()
    state = json.loads(DOMAIN_STATE.read_text()) if DOMAIN_STATE.exists() else {}
    offset = state.get('offset', 0) if state.get('inode') == st.st_ino and state.get('offset', 0) <= st.st_size else 0
    with ACCESS_LOG.open('rb') as f:
        f.seek(offset)
        data = f.read(60_000_000)
    end = data.rfind(b'\n') + 1
    agg, lines = {}, 0
    for raw in data[:end].decode('utf-8', 'replace').splitlines():
        m = ACCESS_LINE.match(raw)
        if not m: continue
        y, mo, d, t, host, port, email = m.groups()
        host = host.lower().rstrip('.')
        if port == '53' or IP_HOST.match(host) or '.' not in host: continue
        lines += 1
        key = (email.split('_', 1)[0][:8].lower(), host[:253])
        ts = f'{y}-{mo}-{d} {t}'
        if key in agg:
            a = agg[key]; a[0] += 1; a[2] = ts
        elif len(agg) < 100000:
            agg[key] = [1, ts, ts]
    DOMAIN_STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    atomic_json(DOMAIN_STATE, {'inode': st.st_ino, 'offset': offset + end})
    return {'pairs': [[u, h, a[0], a[1], a[2]] for (u, h), a in agg.items()], 'lines': lines}


def dispatch(request):
    action = request.get('action')
    if action == 'sync': return sync(request['clients'])
    if action == 'expire': return sync(json.loads(MANIFEST.read_text())) if MANIFEST.exists() else {'ready':False}
    if action == 'domains': return domains()
    if action == 'health':
        return {name:subprocess.run(['systemctl','is-active',name],capture_output=True,text=True,timeout=5).stdout.strip() for name in ['xray','nginx','hysteria-server','teavpn-expiry.timer']}
    if action == 'stats':
        r = subprocess.run(['/usr/local/bin/xray','api','statsquery','-s','127.0.0.1:10085'],capture_output=True,text=True,timeout=10,check=True)
        generation = subprocess.run(['systemctl','show','xray','-p','InvocationID','--value'],capture_output=True,text=True,timeout=5,check=True).stdout.strip()
        return {'generation':generation,'xray':json.loads(r.stdout),'hysteria':hysteria_stats(),'sampled_ns':time.time_ns()}
    if action == 'info':
        public=Path('/etc/teavpn/xray-public.json')
        keys=json.loads(public.read_text()) if public.exists() else dict(line.strip().split('=',1) for line in Path('/root/xray-keys.txt').read_text().splitlines() if '=' in line)
        return {k:keys.get(k,'') for k in ['PUBLIC_KEY','SHORT_ID']}
    raise ValueError('Unsupported node action')


def main():
    os.umask(0o077)
    req = {'action':'expire'} if sys.argv[1:] == ['--expire'] else json.loads(sys.stdin.read(4000000))
    with open('/run/lock/teavpn-node.lock','w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try: print(json.dumps(dispatch(req)))
        except Exception as e:
            print(json.dumps({'ready':False,'error':type(e).__name__}),file=sys.stderr); raise SystemExit(1)

if __name__ == '__main__': main()
