"""Persistent strict enrollment and exact-byte policy verification; no WAN fallback."""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from datetime import datetime

STATE = Path('/etc/teavpn/pinned-ru-state.json')
KEYS = Path('/etc/teavpn/policy-keys')
SEED = Path(__file__).with_name('pinned_ru_domains.txt')
CAPABILITIES = ['pinned-ru-strict-v1', 'fakedns-vless-domain-v1', 'no-public-bypass-v1', 'persistent-fakedns-v1']
VERSION = '0.2.1'
ALLOCATOR_FORMAT = 'teavpn-persistent-fakedns-v1'
CORE_SHA256 = 'f4cd119a271d7d618771c053e36ee9320e590540df1722989993a2b8fe85c8ef'


class PolicyError(ValueError):
    pass


def parse(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise PolicyError('duplicate_json_key')
            result[key] = value
        return result
    if len(raw) > 262144:
        raise PolicyError('policy_size')
    return json.loads(raw, object_pairs_hook=unique)


def decode(value):
    if not isinstance(value, str) or len(value) > 524288:
        raise PolicyError('policy_encoding')
    try:
        raw = base64.b64decode(value, validate=True)
        if base64.b64encode(raw).decode() != value:
            raise ValueError()
        return raw
    except ValueError:
        raise PolicyError('policy_encoding') from None


def state():
    try:
        if STATE.stat().st_mode & 0o077:
            raise PolicyError('policy_state_permissions')
        value = parse(STATE.read_bytes())
        if value.get('enrolled') is not True:
            raise PolicyError('policy_state_corrupt')
        return value
    except FileNotFoundError:
        return {}


def save(value):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=STATE.parent, prefix='.pinned-ru-')
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(value, stream, sort_keys=True, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, STATE)
        directory = os.open(STATE.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(name).unlink(missing_ok=True)


def enrolled(remote=None):
    if isinstance(remote, dict) and 'pinned_ru' in remote:
        return True
    try:
        return bool(state().get('enrolled'))
    except (OSError, ValueError):
        return True


def verify(remote):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(str(STATE) + '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = state()
        # A bad or missing update cannot silently revert a previously enrolled router.
        previous['enrolled'] = True
        save(previous)
        envelope = remote.get('pinned_ru', previous.get('envelope'))
        try:
            if set(envelope or {}) != {'key_id', 'payload_b64', 'signature_b64'}:
                raise PolicyError('policy_missing')
            key_id = envelope['key_id']
            if not isinstance(key_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key_id):
                raise PolicyError('policy_key')
            key = KEYS / (key_id + '.pem')
            info = key.lstat()
            import stat
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise PolicyError('policy_key_permissions')
            raw, signature = decode(envelope['payload_b64']), decode(envelope['signature_b64'])
            inspected = subprocess.run(['openssl', 'rsa', '-pubin', '-in', str(key), '-text', '-noout'],
                                       capture_output=True, timeout=5)
            bits = re.search(rb'Public-Key:\s*\((\d+) bit\)', inspected.stdout)
            if inspected.returncode or not bits or not 2048 <= int(bits[1]) <= 8192:
                raise PolicyError('policy_key_strength')
            with tempfile.TemporaryDirectory(prefix='pinned-ru-') as temp:
                sig = Path(temp) / 'signature'
                sig.write_bytes(signature)
                checked = subprocess.run(['openssl', 'dgst', '-sha256', '-verify', str(key),
                    '-sigopt', 'rsa_padding_mode:pkcs1', '-signature', str(sig)], input=raw, capture_output=True, timeout=5)
            if checked.returncode:
                raise PolicyError('policy_signature')
            signed = parse(raw)
            if set(signed) != {'policy_b64', 'binding'}:
                raise PolicyError('policy_payload')
            policy_raw = decode(signed['policy_b64'])
            policy = parse(policy_raw)
            required = {'schema_version', 'policy_version', 'issued_at', 'mode', 'mandatory_domains',
                        'min_safe_policy_schema', 'min_safe_client_version', 'min_safe_router_version', 'capabilities'}
            if (set(policy) != required or policy.get('mode') != 'PINNED_RU_STRICT'
                    or policy.get('schema_version') != 1 or policy.get('min_safe_policy_schema') != 1
                    or type(policy.get('policy_version')) is not int or not 1 <= policy['policy_version'] < 2**53):
                raise PolicyError('policy_schema')
            domains = policy.get('mandatory_domains', [])
            if (not isinstance(domains, list) or len(domains) > 2000 or len(set(domains)) != len(domains)
                    or not set(SEED.read_text().splitlines()) <= set(domains)
                    or any(not isinstance(d, str) or not re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z0-9-]+', d) for d in domains)):
                raise PolicyError('mandatory_seed_removed')
            if not set(policy['capabilities']) <= set(CAPABILITIES) or not set(CAPABILITIES) <= set(policy['capabilities']):
                raise PolicyError('policy_capabilities')
            version_parts = lambda s: tuple(int(p) for p in s.split('.'))
            if (not re.fullmatch(r'\d+\.\d+\.\d+', policy['min_safe_router_version'])
                    or not version_parts('0.2.0') <= version_parts(policy['min_safe_router_version']) <= version_parts(VERSION)
                    or type(policy['min_safe_client_version']) is not int or policy['min_safe_client_version'] < 6):
                raise PolicyError('router_upgrade_required')
            issued = datetime.fromisoformat(policy['issued_at'].replace('Z', '+00:00'))
            if issued.tzinfo is None or issued.timestamp() > time.time() + 300:
                raise PolicyError('policy_time')
            peer = remote['outbound']['settings']['vnext'][0]
            scope = remote.get('routing_scope')
            if scope not in ('all_public_ru_safe', 'pinned_ru_split'):
                raise PolicyError('policy_routing_scope')
            binding = {'endpoint_host': peer['address'], 'endpoint_port': peer['port'], 'selected_country': remote['country'],
                       'routing_scope': scope,
                       'credential_sha256': hashlib.sha256(peer['users'][0]['id'].encode()).hexdigest()}
            if signed['binding'] != binding:
                raise PolicyError('policy_transport_mismatch')
            digest = hashlib.sha256(policy_raw).hexdigest()
            floor = previous.get('verified_version', 0)
            if policy['policy_version'] < floor or (policy['policy_version'] == floor and previous.get('policy_sha256') != digest):
                raise PolicyError('policy_rollback')
            application = ('applied' if previous.get('envelope') == envelope and
                           previous.get('applied_policy_version') == policy['policy_version'] else 'verified_not_applied')
            previous.update(envelope=envelope, verified_version=policy['policy_version'], received_policy_version=policy['policy_version'],
                            policy_sha256=digest, policy_application_status=application, last_error=None,
                            routing_scope=scope, mandatory_domains=domains)
            save(previous)
            return policy
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
            previous.update(policy_application_status='rejected', last_error='policy_verification_failed')
            save(previous)
            raise PolicyError('policy_verification_failed') from None


def mark_applied():
    value = state()
    if value.get('policy_application_status') not in ('verified_not_applied', 'applied'):
        raise PolicyError('policy_not_verified')
    value.update(applied_policy_version=value['verified_version'], policy_application_status='applied',
                 old_connections_reset_at=time.time())
    save(value)


def public_status():
    try:
        value = state()
    except (OSError, ValueError):
        return {'mode': 'PINNED_RU_STRICT', 'policy_application_status': 'rejected'}
    return {key: value.get(key) for key in ('enrolled', 'received_policy_version', 'verified_version',
        'applied_policy_version', 'policy_application_status', 'old_connections_reset_at', 'last_error', 'routing_scope')}


def runtime_env():
    """Provision once after signature verification; missing state never resets.

    Commit the initialization intent first. A crash during provisioning blocks
    startup and requires operator recovery, rather than recycling browser IPs.
    """
    descriptor = os.open(str(STATE) + '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        value = state()
        if (value.get('policy_application_status') not in ('verified_not_applied', 'applied')
                or value.get('routing_scope') not in ('all_public_ru_safe', 'pinned_ru_split')
                or not value.get('mandatory_domains')):
            raise PolicyError('policy_not_verified')
        directory = STATE.parent/'fakedns-state'
        if value.get('allocator_initialized') is not True:
            if directory.exists():
                raise PolicyError('allocator_state_already_exists')
            value['allocator_initialized'] = True
            save(value)
            directory.mkdir(mode=0o700)
            pool = '198.18.0.0/15'
            name = hashlib.sha256(pool.encode()).hexdigest()[:32]
            header = (json.dumps({'format': ALLOCATOR_FORMAT, 'pool': pool, 'capacity': 65535}, separators=(',', ':'))+'\n').encode()
            checkpoint = (json.dumps({'format': ALLOCATOR_FORMAT, 'records': 0,
                'sha256': hashlib.sha256(header).hexdigest()}, separators=(',', ':'))+'\n').encode()
            for suffix, content in (('.journal', header), ('.checkpoint', checkpoint)):
                fd = os.open(directory/(name+suffix), os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(content); stream.flush(); os.fsync(stream.fileno())
            for path in (directory, directory.parent):
                fd = os.open(path, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        if not directory.is_dir() or directory.is_symlink():
            raise PolicyError('allocator_state_missing')
        # The core validates checkpoint hash, journal continuity and permissions.
        environment = {**os.environ, 'TEAVPN_FAKEDNS_STATE_DIR': str(directory),
            'TEAVPN_FAKEDNS_MANDATORY_DOMAINS': json.dumps(value['mandatory_domains'], separators=(',', ':'))}
        environment.pop('TEAVPN_FAKEDNS_SAFE_RU_ONLY', None)
        if value['routing_scope'] == 'all_public_ru_safe':
            environment['TEAVPN_FAKEDNS_SAFE_RU_ONLY'] = '1'
        return environment


def configure(config):
    """Called only after verified enrollment; caller retains independent nft guard."""
    environment = runtime_env()
    config['env'] = {name: environment.get(name, '') for name in (
        'TEAVPN_FAKEDNS_STATE_DIR', 'TEAVPN_FAKEDNS_MANDATORY_DOMAINS', 'TEAVPN_FAKEDNS_SAFE_RU_ONLY')}
    config['fakedns'] = [{'ipPool': '198.18.0.0/15', 'poolSize': 65535}]
    config['dns'] = {'queryStrategy': 'UseIPv4', 'servers': ['fakedns']}
    for inbound in config['inbounds']:
        if inbound['tag'] == 'transparent':
            inbound['sniffing'] = {'enabled': True, 'destOverride': ['fakedns'], 'metadataOnly': True, 'routeOnly': False}
        else:
            inbound['sniffing'] = {'enabled': False}
    config['outbounds'] = [o for o in config['outbounds'] if o['tag'] != 'direct']
    config['outbounds'] += [{'tag': 'block', 'protocol': 'blackhole'}]
    next(o for o in config['outbounds'] if o['tag'] == 'dns-out')['settings'] = {'nonIPQuery': 'drop'}
    config['routing'] = {'domainStrategy': 'AsIs', 'rules': [
        {'type': 'field', 'inboundTag': ['transparent'], 'port': '53', 'outboundTag': 'dns-out'},
        {'type': 'field', 'ip': ['198.18.0.0/15', 'fc00::/18', '::/0'], 'outboundTag': 'block'},
        {'type': 'field', 'network': 'tcp,udp', 'outboundTag': 'proxy'}]}
    return config
