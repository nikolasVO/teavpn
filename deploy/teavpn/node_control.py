#!/usr/bin/env python3
"""Restricted, root-owned node helper. SSH forced command; accepts bounded JSON only."""
import copy, fcntl, json, os, re, secrets, stat, subprocess, sys, tempfile, time, uuid, urllib.request
import yaml
from pathlib import Path
from datetime import datetime, timezone
from harden_xray import harden, PRIVATE_TARGETS, prepare_routing_api

CONFIG = Path('/usr/local/etc/xray/config.json')
MANIFEST = Path('/etc/teavpn/clients.json')
ACCESS_LOG = Path('/var/log/xray/access.log')
DOMAIN_STATE = Path('/etc/teavpn/domains-offset.json')
RELAY_ROLE = Path('/etc/teavpn/relay-role.json')
ROUTING_PENDING = Path('/etc/teavpn/routing-update-pending.json')
XRAY_BACKUPS = Path('/var/backups/teavpn/xray')
XRAY_BINARY = '/usr/local/bin/xray'
STRICT_OWNER_FLOOR = Path('/etc/teavpn/strict-owner-floor.json')
STRICT_FLOOR_UID = 0
ROUTING_API = '127.0.0.1:10085'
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


def strict_markers(clients, *, persist=False):
    """A legacy projection can never downgrade a previously strict UUID.

    Full entitlements still reach the dedicated runtime. The root-only floor
    survives removal from a later client list and rejects corrupt state rather
    than treating it as an empty set. No file is created for unmarked legacy
    installations, and no existing client is newly classified by inference.
    """
    if not isinstance(clients, list) or len(clients) > 10000:
        raise ValueError('Invalid entitlement list')
    owners = set()
    if STRICT_OWNER_FLOOR.exists() or STRICT_OWNER_FLOOR.is_symlink():
        info = STRICT_OWNER_FLOOR.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != STRICT_FLOOR_UID
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 1_000_000):
            raise ValueError('Private strict owner floor required')
        document = json.loads(STRICT_OWNER_FLOOR.read_text())
        if (set(document) != {'schema_version', 'owners'} or type(document['schema_version']) is not int
                or document['schema_version'] != 1 or not isinstance(document['owners'], list)
                or len(document['owners']) > 10000):
            raise ValueError('Invalid strict owner floor')
        owners = {str(uuid.UUID(value)) for value in document['owners']}
        if len(owners) != len(document['owners']) or sorted(owners) != document['owners']:
            raise ValueError('Noncanonical strict owner floor')
    stored = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else []
    for row in stored + clients:
        marker = row.get('pinned_ru_enrolled')
        if 'pinned_ru_enrolled' in row and type(marker) is not bool:
            raise ValueError('Strict entitlement marker must be boolean')
        if marker is True:
            owners.add(str(uuid.UUID(row['uuid'])))
    if len(owners) > 10000:
        raise ValueError('Strict owner floor capacity exceeded')
    result = [({**row, 'pinned_ru_enrolled': True} if str(uuid.UUID(row['uuid'])) in owners else row) for row in clients]
    if persist and owners:
        value = {'schema_version': 1, 'owners': sorted(owners)}
        if not STRICT_OWNER_FLOOR.exists() or json.loads(STRICT_OWNER_FLOOR.read_text()) != value:
            atomic_json(STRICT_OWNER_FLOOR, value)
            STRICT_OWNER_FLOOR.chmod(0o600)
            descriptor = os.open(STRICT_OWNER_FLOOR.parent, os.O_RDONLY)
            try: os.fsync(descriptor)
            finally: os.close(descriptor)
    return result


def legacy_clients(clients):
    return [row for row in strict_markers(clients) if row.get('pinned_ru_enrolled') is not True]


def candidate(current, clients, bindings=None):
    clients = legacy_clients(clients)
    role = {}
    if RELAY_ROLE.exists():
        from relay_routing import with_auto_domains
        role = with_auto_domains(json.loads(RELAY_ROLE.read_text()))
    if (any(str(r.get('ruleTag', '')).startswith('pinned-ru-') for r in current.get('routing', {}).get('rules', []))
            and role.get('pinned_ru') is None):
        raise ValueError('Mandatory strict routing cannot be removed by a legacy sync or rollback')
    if role:
        from relay_routing import entitled_clients
        clients = entitled_clients(clients, role)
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
    if role.get('mode') in ('ingress', 'exit'):
        from relay_routing import apply_relay
        config = apply_relay(config, active(clients), role)
    if role.get('mode') == 'ingress':
        config = prepare_routing_api(config)
    return config


def atomic_json(target, data):
    fd, name = tempfile.mkstemp(dir=target.parent, prefix='.teavpn-', suffix='.json')
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(name,target)
    finally: Path(name).unlink(missing_ok=True)


def _without_tag(rule):
    return {key: value for key, value in rule.items() if key != 'ruleTag'}


def _fallback_rule(rule, country_rules):
    keys = set(rule) - {'ruleTag'}
    return (keys == {'type', 'inboundTag', 'user', 'domain', 'outboundTag'}
            and rule.get('type') == 'field' and rule.get('outboundTag') == 'direct'
            and bool(rule.get('domain'))
            and all(isinstance(name, str) and re.fullmatch(r'full:(?=.{1,253}$)(?:[a-z0-9-]+\.)+[a-z]{2,63}', name)
                    for name in rule['domain'])
            and any(rule['user'] == item.get('user')
                    and rule['inboundTag'] == item.get('inboundTag') for item in country_rules))


def routing_hot_eligible(current, updated):
    """Only exact-domain fallback changes can use Xray's non-atomic router API."""
    if current == updated or {k: v for k, v in current.items() if k != 'routing'} != {k: v for k, v in updated.items() if k != 'routing'}:
        return False
    api = current.get('api', {})
    if api.get('tag') != 'api' or 'RoutingService' not in api.get('services', []):
        return False
    if not any(i.get('tag') == 'api-in' and i.get('listen') == '127.0.0.1' and i.get('port') == 10085
               for i in current.get('inbounds', [])):
        return False
    outbounds = current.get('outbounds', [])
    if not outbounds or outbounds[0].get('tag') != 'block' or outbounds[0].get('protocol') != 'blackhole':
        return False
    before, after = current.get('routing', {}), updated.get('routing', {})
    # AddRule does not update domainStrategy. Balancers and all other options
    # must remain identical; only the bounded fallback rules may change.
    if {k: v for k, v in before.items() if k != 'rules'} != {k: v for k, v in after.items() if k != 'rules'}:
        return False
    static = []
    for routing in (before, after):
        rules = routing.get('rules', [])
        tags = [rule.get('ruleTag') for rule in rules]
        if not rules or not all(tags) or len(tags) != len(set(tags)):
            return False
        if _without_tag(rules[0]) != {'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'}:
            return False
        guards = [n for n, rule in enumerate(rules)
                  if _without_tag(rule) == {'type': 'field', 'ip': PRIVATE_TARGETS, 'outboundTag': 'block'}]
        if len(guards) != 1:
            return False
        guard = guards[0]
        # The only routes before isolation are the API and the fixed panel bridge.
        if any(rule.get('outboundTag') not in ('api', 'tea-control-443', 'tea-control-80') for rule in rules[:guard]):
            return False
        final = _without_tag(rules[-1])
        inbound_tags = [i['tag'] for i in current.get('inbounds', []) if i.get('protocol') == 'vless']
        if final != {'type': 'field', 'inboundTag': inbound_tags, 'outboundTag': 'block'}:
            return False
        country_rules = [rule for rule in rules if str(rule.get('balancerTag', '')).startswith('tea-country-') and rule.get('user')]
        if not country_rules:
            return False
        dynamic = [rule for rule in rules if _fallback_rule(rule, country_rules)]
        if any(rules.index(rule) <= guard for rule in dynamic):
            return False
        static.append([_without_tag(rule) for rule in rules if rule not in dynamic])
    return static[0] == static[1]


def _routing_command(verb, filename=None):
    args = [XRAY_BINARY, 'api', verb, '--server=' + ROUTING_API, '--timeout=5']
    if filename is not None:
        args.append(str(filename))
    return subprocess.run(args, capture_output=True, text=True, timeout=8, check=True)


def _verify_routing(config):
    actual = json.loads(_routing_command('lsrules').stdout).get('rules', [])
    expected = config['routing']['rules']
    if [(item.get('ruleTag', ''), item.get('tag', '')) for item in actual] != [
            (item['ruleTag'], item.get('outboundTag', '')) for item in expected]:
        raise RuntimeError('Xray runtime routing does not match the validated configuration')


def _restore_routing(previous, rollback):
    """Rollback ambiguous RPC outcomes; restart only if API rollback also fails."""
    atomic_json(CONFIG, previous)
    try:
        _routing_command('adrules', rollback)
        _verify_routing(previous)
        emergency = False
    except Exception:
        pending = json.loads(ROUTING_PENDING.read_text())
        if pending.get('emergency_restart_attempted'):
            raise RuntimeError('Routing recovery requires operator inspection; emergency restart was already attempted')
        # Persist this before the restart so a broken API cannot make every
        # expiry/controller retry terminate all live tunnels again.
        atomic_json(ROUTING_PENDING, {**pending, 'emergency_restart_attempted': True})
        subprocess.run(['systemctl', 'restart', 'xray'], capture_output=True, timeout=30, check=True)
        subprocess.run(['systemctl', 'is-active', '--quiet', 'xray'], capture_output=True, timeout=5, check=True)
        _verify_routing(previous)
        emergency = True
    ROUTING_PENDING.unlink(missing_ok=True)
    return emergency


def recover_routing_update():
    if not ROUTING_PENDING.exists():
        return None
    previous = json.loads(ROUTING_PENDING.read_text())['previous']
    fd, filename = tempfile.mkstemp(dir=CONFIG.parent, prefix='.routing-recovery-', suffix='.json')
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(previous, stream)
        subprocess.run([XRAY_BINARY, 'run', '-test', '-config', filename], capture_output=True, timeout=20, check=True)
        emergency = _restore_routing(previous, filename)
        return {'ready': False, 'changed': False, 'routing_update': 'recovered', 'emergency_restart': emergency}
    finally:
        Path(filename).unlink(missing_ok=True)


def hot_update_routing(current, updated, filename, rollback):
    # Validate both sides before entering Xray's incremental rebuild. No remove/
    # append calls are used; one RPC carries the complete ordered rule set.
    subprocess.run([XRAY_BINARY, 'run', '-test', '-config', str(rollback)], capture_output=True, timeout=20, check=True)
    try:
        _verify_routing(current)
    except Exception as error:
        return {'ready': False, 'changed': False, 'routing_update': 'unavailable', 'routing_error': type(error).__name__}
    atomic_json(ROUTING_PENDING, {'previous': current})
    try:
        _routing_command('adrules', filename)
        _verify_routing(updated)
        os.replace(filename, CONFIG)
        CONFIG.chmod(0o600)
        ROUTING_PENDING.unlink(missing_ok=True)
        return {'ready': True, 'changed': True, 'routing_update': 'hot'}
    except Exception as error:
        emergency = _restore_routing(current, rollback)
        return {'ready': False, 'changed': False, 'routing_update': 'rolled_back',
                'routing_error': type(error).__name__, 'emergency_restart': emergency}


def sync_hysteria(clients):
    clients = legacy_clients(clients)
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
    clients = strict_markers(clients, persist=True)
    legacy = [row for row in clients if row.get('pinned_ru_enrolled') is not True]
    strict_status = {}
    if Path('/etc/teavpn/pinned-ru-runtime.json').exists():
        # Publish entitlements before acquiring the strict gateway lock. Its
        # health timer reads this file under that lock and cannot resurrect a
        # centrally revoked credential from an earlier argument snapshot.
        MANIFEST.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        atomic_json(MANIFEST, clients)
        try:
            from pinned_ru_gateway import sync as sync_strict
            strict_status = {'strict_ready': sync_strict(clients)['ready']}
        except Exception as error:
            # Continue revoking expired legacy users even if strict failed shut.
            strict_status = {'strict_ready': False, 'strict_error': type(error).__name__}
    recovered = recover_routing_update()
    if recovered:
        return {**recovered, 'clients': len(active(clients)), **strict_status}
    current = json.loads(CONFIG.read_text())
    updated = candidate(current, clients)
    MANIFEST.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    # The manifest is retried by a local timer if a central sync is interrupted.
    atomic_json(MANIFEST, clients)
    role = json.loads(RELAY_ROLE.read_text()) if RELAY_ROLE.exists() else {}
    if role:
        from relay_routing import entitled_clients
        sync_hysteria(entitled_clients(legacy, role))
    else:
        sync_hysteria(legacy)
    awg_status = {}
    if Path('/etc/teavpn/infra-awg-peers.json').exists():
        try:
            from infra_awg_control import sync_entitlements
            sync_entitlements(legacy)
            awg_status = {'awg_ready': True}
        except Exception as error:
            # A failed optional peer cleanup must not prevent revoking expired
            # legacy Xray clients. Report it separately after applying Xray.
            awg_status = {'awg_ready': False, 'awg_error': type(error).__name__}
    infrastructure_restart = Path('/etc/teavpn/infra-restart-pending.json')
    if current == updated and not infrastructure_restart.exists(): return {'ready':awg_status.get('awg_ready',True),'changed':False,'clients':len(active(clients)),**awg_status,**strict_status}
    fd, filename = tempfile.mkstemp(dir=CONFIG.parent, prefix='.candidate-',suffix='.json')
    old = CONFIG.read_bytes()
    try:
        with os.fdopen(fd,'w') as f: json.dump(updated,f)
        test = subprocess.run(['/usr/local/bin/xray','run','-test','-config',filename],capture_output=True,timeout=20)
        if test.returncode: raise RuntimeError('Configuration validation failed')
        backup = XRAY_BACKUPS; backup.mkdir(mode=0o700,parents=True,exist_ok=True)
        rollback = backup/(str(time.time_ns())+'.json'); rollback.write_bytes(old); rollback.chmod(0o600)
        if not infrastructure_restart.exists() and routing_hot_eligible(current, updated):
            result = hot_update_routing(current, updated, filename, rollback)
            for saved in sorted(backup.glob('*.json'), key=lambda p: p.stat().st_mtime)[:-30]:
                saved.unlink()
            return {**result, 'ready': result['ready'] and awg_status.get('awg_ready', True),
                    'clients': len(active(clients)), **awg_status, **strict_status}
        os.replace(filename,CONFIG); CONFIG.chmod(0o600)
        r = subprocess.run(['systemctl','restart','xray'],capture_output=True,timeout=30)
        alive = subprocess.run(['systemctl','is-active','--quiet','xray'],capture_output=True,timeout=5)
        if r.returncode or alive.returncode:
            CONFIG.write_bytes(old); CONFIG.chmod(0o600)
            subprocess.run(['systemctl','restart','xray'],capture_output=True,timeout=30)
            raise RuntimeError('Node failed to start; previous configuration restored')
        infrastructure_restart.unlink(missing_ok=True)
        # Bounded configuration history; full daily backups are retained separately.
        for f in sorted(backup.glob('*.json'),key=lambda p:p.stat().st_mtime)[:-30]: f.unlink()
        return {'ready':awg_status.get('awg_ready',True),'changed':True,'clients':len(active(clients)),**awg_status,**strict_status}
    finally: Path(filename).unlink(missing_ok=True)


def domains():
    if os.environ.get('TEAVPN_LEGACY_DNS_HISTORY_ENABLED', '').strip().lower() != 'true':
        return {'pairs': [], 'lines': 0, 'disabled': True}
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
    if action == 'strict_health':
        if request.get('snapshot') is None:
            return {'ready': True, 'empty_monitor_state': True}
        from pinned_ru_service_health import apply
        return apply(request['snapshot'])
    if action == 'strict_stats_ack':
        from pinned_ru_stats import ack
        return ack(request.get('spool_ids'))
    if action == 'sync':
        result = sync(request['clients'])
        role = json.loads(RELAY_ROLE.read_text()) if RELAY_ROLE.exists() else {}
        if result.get('ready') and role.get('mode') == 'exit' and role.get('direct_fallback_country'):
            result['direct_fallback_ready'] = True
        return result
    if action == 'expire': return sync(json.loads(MANIFEST.read_text())) if MANIFEST.exists() else {'ready':False}
    if action == 'domains': return domains()
    if action == 'health':
        return {name:subprocess.run(['systemctl','is-active',name],capture_output=True,text=True,timeout=5).stdout.strip() for name in ['xray','nginx','hysteria-server','teavpn-expiry.timer']}
    if action == 'stats':
        strict = None
        strict_error = None
        if Path('/etc/teavpn/pinned-ru-runtime.json').exists():
            try:
                from pinned_ru_stats import sample
                strict = sample()
            except Exception as error:
                strict_error = type(error).__name__
        try:
            r = subprocess.run(['/usr/local/bin/xray','api','statsquery','-s','127.0.0.1:10085'],capture_output=True,text=True,timeout=10,check=True)
        except subprocess.SubprocessError as error:
            if not strict:
                raise
            return {'pinned_ru': strict, 'legacy_error': type(error).__name__, 'sampled_ns': time.time_ns()}
        generation = subprocess.run(['systemctl','show','xray','-p','InvocationID','--value'],capture_output=True,text=True,timeout=5,check=True).stdout.strip()
        stats = json.loads(r.stdout)
        sampled_ns = time.time_ns()
        emergency = [row for row in stats.get('stat', []) if re.fullmatch(
            r'user>>>[0-9a-f-]{36}_emergency_[A-Z]{2}>>>traffic>>>(?:uplink|downlink)', row.get('name', ''))]
        return {'generation':generation,'xray':stats,'hysteria':hysteria_stats(),'sampled_ns':sampled_ns,
                **({'emergency': {'billable': True, 'generation': generation, 'sampled_ns': sampled_ns,
                                  'xray': {'stat': emergency}}} if emergency else {}),
                **({'pinned_ru': strict} if strict else {}),
                **({'pinned_ru_error': strict_error} if strict_error else {})}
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
        try:
            role = json.loads(RELAY_ROLE.read_text()) if RELAY_ROLE.exists() else {}
            if req.get('action') in ('sync', 'strict_health') and role.get('require_fencing'):
                from controller_lease import accept_fence
                target = Path('/etc/teavpn/controller-fence.json')
                state = json.loads(target.read_text()) if target.exists() else {}
                atomic_json(target, accept_fence(req, state))
            print(json.dumps(dispatch(req)))
        except Exception as e:
            print(json.dumps({'ready':False,'error':type(e).__name__}),file=sys.stderr); raise SystemExit(1)

if __name__ == '__main__': main()
