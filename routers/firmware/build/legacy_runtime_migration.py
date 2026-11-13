#!/usr/bin/python3
"""One-time, locally authenticated TeaVPN runtime migration; never flashes OpenWrt.

Upload this file and a trusted baseline kit over an already pinned SSH connection.
`plan` is read-only outside that kit. `launch` starts a detached ash supervisor;
`apply` is its bounded child. `recover` runs synchronously at START15 before the
old START18 controller and restores the complete preceding runtime after a cut.
Existing SSIDs, network layout, WAN/PPPoE, passwords, pairing and settings remain
byte-for-byte unchanged. In a legacy installation VPN still covers its old LAN;
this migration deliberately does not create the newer three-network layout.
"""
from __future__ import annotations
import argparse
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path('/')
BOARD = 'xiaomi,mi-router-ax3000t'
OPENWRT = '25.12.6'
MAX_FILE, MAX_TOTAL = 2 * 1024 * 1024, 8 * 1024 * 1024
LIB = frozenset(('core.py', 'engine.py', 'api.py', 'networking.py', 'devices.py', 'worker.py', 'cgi.py',
    'fleet_agent.py', 'controller.uc', 'state.uc', 'read-api.uc', 'xray-gate.uc', 'portal.py', 'portal-api.uc',
    'firewall-hook', 'xray-launch'))
SUPPORT = frozenset(('/etc/init.d/teavpn', '/etc/init.d/teavpnd', '/etc/init.d/teavpn-xray',
    '/etc/init.d/teavpn-fleet', '/etc/init.d/teavpn-ota', '/etc/hotplug.d/iface/95-teavpn-dhcp-recheck',
    '/etc/hotplug.d/iface/96-teavpn-devices', '/etc/hotplug.d/iface/97-teavpn-controller',
    '/etc/uci-defaults/91-teavpn-portal', '/lib/upgrade/keep.d/teavpn', '/www/cgi-bin/teavpn',
    '/www/teavpn-portal/cgi-bin/teavpn-portal', '/www/teavpn-portal/cgi-bin/teavpn-captive-redirect',
    '/www/teavpn-portal/index.html', '/usr/libexec/teavpn-ota/updater.py', '/usr/libexec/teavpn-ota/launch'))
NATIVE = frozenset(('/usr/sbin/teavpnd', '/usr/share/teavpn/native.json'))
SERVICES = ('teavpn', 'teavpnd', 'teavpn-xray', 'teavpn-fleet', 'teavpn-ota')
STARTS = {'teavpn': 18, 'teavpnd': 17, 'teavpn-xray': 19, 'teavpn-fleet': 99, 'teavpn-ota': 16}
PROTECTED = ('/etc/teavpn/device.json', '/etc/teavpn/settings.json', '/etc/teavpn/defaults.json',
    '/etc/teavpn/fleet.json', '/etc/teavpn/devices.json', '/etc/teavpn/updates.json', '/etc/shadow',
    '/etc/passwd', '/etc/dropbear/dropbear_ed25519_host_key', '/etc/dropbear/dropbear_rsa_host_key')
ACTIVE = ('installing', 'awaiting_health')
BOOT_HOOK = b'''#!/bin/sh /etc/rc.common
START=15
STOP=91
start() {
    /usr/bin/python3 /etc/teavpn/bootstrap-migration/migration.py recover >/dev/null 2>&1
}
'''
INIT_GUARD = b'''# Stable first-migration recovery barrier (separate from application OTA).
if [ -f /etc/teavpn/bootstrap-migration/pending ] && [ "$TEAVPN_BOOTSTRAP_HEALTH" != 1 ]; then
    /usr/bin/python3 /etc/teavpn/bootstrap-migration/migration.py recover --restart || exit 1
fi
'''
SUPERVISOR = b'''#!/bin/ash
# Fixed interpreter/path; arguments are passed as positional values, never eval.
/bin/sleep 1
/usr/bin/python3 /etc/teavpn/bootstrap-migration/migration.py apply --bundle "$1" --expected-device-id "$2"
result=$?
if [ "$result" -ne 0 ]; then
    /usr/bin/python3 /etc/teavpn/bootstrap-migration/migration.py recover --restart
fi
exit "$result"
'''

class MigrationError(Exception):
    pass


def boundary(label):
    """Fault-injection seam for durable-write and power-interruption tests."""


def rooted(path):
    return ROOT / str(path).lstrip('/')


def directory():
    return rooted('/etc/teavpn/bootstrap-migration')


def safe(path, create=False):
    try:
        relative = Path(path).relative_to(ROOT)
    except ValueError:
        raise MigrationError('UNSAFE_PATH') from None
    if '..' in relative.parts:
        raise MigrationError('UNSAFE_PATH')
    current = ROOT
    for part in relative.parts[:-1]:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if not create:
                return  # A missing ancestor also makes this target absent.
            current.mkdir(mode=0o700 if directory() in (current, *current.parents) else 0o755)
            sync(current.parent)
            info = current.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise MigrationError('UNSAFE_PATH')
    if path.is_symlink():
        raise MigrationError('UNSAFE_PATH')


def sync(path):
    fd = os.open(str(path), os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write(path, data, mode=0o600, label='write'):
    safe(path, create=True)
    fd, temporary = tempfile.mkstemp(prefix='.migration-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        boundary(label + ':file-synced')
        os.replace(temporary, path)
        sync(path.parent)
        boundary(label + ':durable')
    finally:
        Path(temporary).unlink(missing_ok=True)


def json_write(path, value, label='journal'):
    write(path, json.dumps(value, sort_keys=True, separators=(',', ':')).encode(), label=label)


def read(path, maximum=MAX_FILE):
    safe(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > maximum:
        raise MigrationError('UNSAFE_FILE')
    raw = path.read_bytes()
    if len(raw) > maximum:
        raise MigrationError('UNSAFE_FILE')
    return raw


def json_read(path, default=None):
    try:
        return json.loads(read(path, 256 * 1024))
    except FileNotFoundError:
        return default
    except (ValueError, TypeError):
        raise MigrationError('INVALID_JSON') from None


def system_bytes(path, maximum):
    # sysfs netdevs and /proc/device-tree are kernel-owned symlinks. Resolve
    # those fixed public paths, keeping all mutable payload/backup paths strict.
    resolved = rooted(path).resolve(strict=True)
    safe(resolved)
    with resolved.open('rb') as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise MigrationError('INVALID_SYSTEM_IDENTITY')
    return raw


def run(argv, timeout=15, check=True, health=False):
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=timeout, env={**os.environ,
                'TEAVPN_BOOTSTRAP_HEALTH': '1' if health else '', 'PATH': '/usr/sbin:/usr/bin:/sbin:/bin'})
    except (OSError, subprocess.TimeoutExpired):
        raise MigrationError('LOCAL_COMMAND_FAILED') from None
    if check and result.returncode:
        raise MigrationError('LOCAL_COMMAND_FAILED')
    return result


@contextlib.contextmanager
def locked():
    path = directory() / 'lock'
    safe(path, create=True)
    directory().chmod(0o700)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise MigrationError('MIGRATION_BUSY') from None
        yield
    finally:
        os.close(fd)


def allowed(target, key_id):
    if (not isinstance(target, str) or str(PurePosixPath(target)) != target
            or '..' in PurePosixPath(target).parts or '\\' in target):
        return False
    return (target in SUPPORT or target in NATIVE or target == '/etc/teavpn/ota-keys/' + key_id + '.pub'
        or target.startswith('/usr/lib/teavpn/') and target.removeprefix('/usr/lib/teavpn/') in LIB
        or target == '/www/teavpn/index.html'
        or bool(re.fullmatch(r'/www/teavpn/assets/index-[A-Za-z0-9_-]+\.(?:js|css)', target)))


def expected_mode(target):
    return 0o755 if (target.startswith(('/etc/init.d/', '/etc/hotplug.d/', '/etc/uci-defaults/'))
        or '/cgi-bin/' in target or target in ('/usr/lib/teavpn/firewall-hook', '/usr/lib/teavpn/xray-launch',
            '/usr/libexec/teavpn-ota/updater.py', '/usr/libexec/teavpn-ota/launch', '/usr/sbin/teavpnd')) else 0o644


def load_bundle(bundle):
    bundle = Path(bundle)
    safe(bundle / 'manifest.json')
    value = json_read(bundle / 'manifest.json')
    if (not isinstance(value, dict) or value.get('format') != 1
            or value.get('kind') != 'trusted-baseline-review' or value.get('board') != BOARD
            or value.get('openwrt') != OPENWRT or value.get('installation_supported') is not False
            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,31}', value.get('key_id', ''))):
        raise MigrationError('INVALID_BASELINE')
    files = value.get('files')
    if not isinstance(files, list) or not 5 <= len(files) <= 64:
        raise MigrationError('INVALID_BASELINE')
    seen, total = set(), 0
    for item in files:
        if not isinstance(item, dict):
            raise MigrationError('INVALID_BASELINE_FILE')
        target, filename = item.get('target'), item.get('file', '')
        if (not allowed(target, value['key_id']) or target in seen
                or not re.fullmatch(r'payload-[0-9]+', filename) or type(item.get('size')) is not int
                or not 0 < item['size'] <= MAX_FILE or type(item.get('mode')) is not int
                or item['mode'] != expected_mode(target)):
            raise MigrationError('INVALID_BASELINE_FILE')
        raw = read(bundle / filename)
        if len(raw) != item['size'] or hashlib.sha256(raw).hexdigest() != item.get('sha256'):
            raise MigrationError('BASELINE_HASH_MISMATCH')
        if target.endswith('.py'):
            compile(raw, target, 'exec')
        seen.add(target)
        total += len(raw)
    required = SUPPORT | {'/usr/lib/teavpn/' + name for name in LIB} | {
        '/etc/teavpn/ota-keys/' + value['key_id'] + '.pub', '/www/teavpn/index.html'}
    if not required <= seen or not any(name.startswith('/www/teavpn/assets/') for name in seen):
        raise MigrationError('INCOMPLETE_BASELINE')
    if total > MAX_TOTAL or (seen & NATIVE and seen & NATIVE != NATIVE):
        raise MigrationError('INVALID_BASELINE_SIZE_OR_NATIVE')
    key_item = next(item for item in files if item['target'].startswith('/etc/teavpn/ota-keys/'))
    try:
        lines = read(bundle / key_item['file'], 4096).decode('ascii').strip().splitlines()
        key = base64.b64decode(lines[1], validate=True)
        if len(lines) != 2 or not lines[0].startswith('untrusted comment: ') or len(key) != 42 or key[:2] != b'Ed':
            raise ValueError()
    except (ValueError, IndexError, UnicodeError):
        raise MigrationError('INVALID_PUBLIC_KEY') from None
    index_item = next(item for item in files if item['target'] == '/www/teavpn/index.html')
    html = read(bundle / index_item['file']).decode('utf-8')
    references = re.findall(r'''(?:src|href)=["'](?:\./|/teavpn/)?assets/([^"']+)["']''', html)
    if not references or any('/www/teavpn/assets/' + name not in seen for name in references):
        raise MigrationError('INCOMPLETE_BASELINE_UI')
    return value


def identity(expected_device_id):
    try:
        if str(uuid.UUID(expected_device_id)) != expected_device_id:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise MigrationError('EXPECTED_DEVICE_UUID_REQUIRED') from None
    try:
        board = json.loads(run(['ubus', 'call', 'system', 'board']).stdout)
    except (ValueError, TypeError):
        raise MigrationError('UNSUPPORTED_BOARD_OR_OPENWRT') from None
    if (board.get('board_name') != BOARD or board.get('rootfs_type') != 'squashfs'
            or board.get('release', {}).get('version') != OPENWRT):
        raise MigrationError('UNSUPPORTED_BOARD_OR_OPENWRT')
    device = json_read(rooted('/etc/teavpn/device.json'), {})
    if not isinstance(device, dict) or device.get('id') != expected_device_id or not device.get('access_token'):
        raise MigrationError('DEVICE_ID_MISMATCH_OR_UNPAIRED')
    result = {'board': BOARD, 'openwrt': OPENWRT, 'deviceId': expected_device_id}
    try:
        mac = system_bytes('/sys/class/net/br-lan/address', 64).decode().strip().lower()
        if re.fullmatch(r'[0-9a-f]{2}(?::[0-9a-f]{2}){5}', mac) and not int(mac[:2], 16) & 1 and mac != '00:00:00:00:00:00':
            result['mac'] = mac
    except (OSError, MigrationError, UnicodeError):
        pass
    try:
        serial = system_bytes('/proc/device-tree/serial-number', 128).decode().strip('\x00\n')
        if re.fullmatch(r'[A-Za-z0-9_./-]{1,80}', serial):
            result['serial'] = serial
    except (OSError, MigrationError, UnicodeError):
        pass
    return result


def protected_paths():
    # Capture every UCI file, not just the packages known to this migration.
    config = rooted('/etc/config')
    if config.is_symlink():
        raise MigrationError('UNSAFE_PATH')
    paths = sorted(set(PROTECTED) | {'/etc/config/' + path.name for path in config.iterdir()})
    if len(paths) > 128 or any(not (name in PROTECTED or re.fullmatch(r'/etc/config/[A-Za-z0-9_-]+', name)) for name in paths):
        raise MigrationError('UNSUPPORTED_UCI_FILES')
    return paths


def fingerprints(paths):
    result = {}
    for name in paths:
        path = rooted(name)
        safe(path)
        result[name] = hashlib.sha256(read(path)).hexdigest() if path.exists() else None
    return result


def validate_candidate(bundle, manifest):
    """Compile candidate modules in a private mirror; never execute their code."""
    check = bundle / 'check'
    safe(check / '_verify.uc', create=True)
    modules = []
    for item in manifest['files']:
        target, raw = item['target'], read(bundle / item['file'])
        if target.endswith('.uc'):
            name = PurePosixPath(target).name
            if raw.startswith(b'#!'):
                raw = b'\n' + raw.partition(b'\n')[2]
            write(check / name, raw)
            modules.append(name)
        elif target == '/usr/sbin/teavpnd':
            metadata_item = next(item for item in manifest['files'] if item['target'] == '/usr/share/teavpn/native.json')
            metadata = json_read(bundle / metadata_item['file'])
            if (len(raw) < 64 or raw[:6] != b'\x7fELF\x02\x01' or raw[18:20] != b'\xb7\x00'
                    or not isinstance(metadata, dict) or metadata.get('protocol') != 1
                    or metadata.get('platform', {}).get('openwrt') != OPENWRT
                    or metadata.get('binarySha256') != hashlib.sha256(raw).hexdigest()):
                raise MigrationError('INVALID_NATIVE_RUNTIME')
        elif target in SUPPORT and item['mode'] == 0o755 and not target.endswith('.py'):
            # CGI and shell init scripts are syntax-checked without running.
            run(['/bin/ash', '-n', str(bundle / item['file'])])
    wrapper = ''.join("import * as m%d from './%s';\n" % (i, name) for i, name in enumerate(modules))
    write(check / '_verify.uc', wrapper.encode())
    run(['ucode', '-c', '-o', '/dev/null', str(check / '_verify.uc')])
    imports = ''.join("import * as m%d from '%s';\n" % (i, name) for i, name in enumerate(('fs', 'ubus', 'uloop', 'rtnl', 'digest', 'math')))
    write(check / '_modules.uc', imports.encode())
    run(['ucode', '-c', '-o', '/dev/null', str(check / '_modules.uc')])


def plan(bundle, expected_device_id):
    manifest = load_bundle(bundle)
    verified = identity(expected_device_id)
    maintenance = rooted('/etc/teavpn/ota/maintenance')
    if maintenance.exists() and read(maintenance, 128) != b'bootstrap\n':
        raise MigrationError('APPLICATION_UPDATE_ALREADY_ACTIVE')
    enrollment = json_read(rooted('/etc/teavpn/fleet.json'), {})
    if isinstance(enrollment, dict) and enrollment.get('agent_token') and not enrollment.get('disabled'):
        # This one-time transition is for pre-management legacy installations.
        # An already-enrolled agent could fetch another OTA during local health.
        raise MigrationError('EXISTING_MANAGEMENT_REQUIRES_SEPARATE_MIGRATION')
    missing = [name for name in ('python3', 'ucode', 'usign', 'ubus', 'uci', 'nft', 'uhttpd', 'xray') if not shutil.which(name)]
    if missing:
        raise MigrationError('REQUIRED_PACKAGES_MISSING')
    if shutil.disk_usage(rooted('/etc/teavpn')).free < 24 * 1024 * 1024:
        raise MigrationError('INSUFFICIENT_OVERLAY_SPACE')
    try:
        memory = system_bytes('/proc/meminfo', 8192).decode('ascii')
        available = re.search(r'^MemAvailable:\s+([0-9]+) kB$', memory, re.M)
        if available and int(available[1]) < 24 * 1024:
            raise MigrationError('INSUFFICIENT_FREE_RAM_REBOOT_AND_RETRY')
    except FileNotFoundError:
        pass
    validate_candidate(Path(bundle), manifest)
    return {'state': 'ready', **verified, 'files': len(manifest['files']), 'firmwareFlashed': False,
        'networkLayoutChanged': False, 'subscriptionChanged': False, 'enrollmentRequired': True,
        'protected': fingerprints(protected_paths())}


def service(name, action, check=True):
    if rooted('/etc/init.d/' + name).exists():
        return run([str(rooted('/etc/init.d/' + name)), action], timeout=25, check=check, health=True)
    return None


def stop_services():
    for name in ('teavpn-fleet', 'teavpn', 'teavpnd', 'teavpn-xray'):
        service(name, 'stop', check=False)
    # Old Python owned its Xray child directly. An init stop ACK alone is not
    # proof that this second owner has released its listeners and state lock.
    deadline = time.monotonic() + 15
    owners = {b'/usr/lib/teavpn/engine.py', b'/usr/lib/teavpn/controller.uc',
        b'/usr/lib/teavpn/fleet_agent.py', b'/usr/sbin/teavpnd'}
    while time.monotonic() < deadline:
        busy = False
        for process in rooted('/proc').iterdir():
            if not process.name.isdigit():
                continue
            try:
                args = read(process / 'cmdline', 8192).split(b'\0')
                busy |= bool(owners.intersection(args) or b'/tmp/teavpn/xray.json' in args and b'run' in args)
            except (OSError, MigrationError):
                pass
        if not busy:
            return
        time.sleep(0.1)
    raise MigrationError('PREVIOUS_RUNTIME_STILL_RUNNING')


def links():
    result = {}
    for path in rooted('/etc/rc.d').iterdir():
        if any(re.fullmatch(r'[SK][0-9]{2}' + name, path.name) for name in SERVICES):
            if not path.is_symlink() or not re.fullmatch(r'\.\./init\.d/(?:' + '|'.join(SERVICES) + ')', os.readlink(path)):
                raise MigrationError('UNSAFE_SERVICE_LINK')
            result[path.name] = os.readlink(path)
    return result


def set_links(value):
    rc = rooted('/etc/rc.d')
    for path in list(rc.iterdir()):
        if any(re.fullmatch(r'[SK][0-9]{2}' + name, path.name) for name in SERVICES):
            if not path.is_symlink():
                raise MigrationError('UNSAFE_SERVICE_LINK')
            path.unlink()
            sync(rc)
            boundary('unlink-' + path.name + ':durable')
    for name, target in sorted(value.items()):
        path = rc / name
        path.symlink_to(target)
        sync(rc)
        boundary('symlink-' + name + ':durable')


def stable_helpers():
    # Establish a self-contained recovery executable and early boot link before
    # even stopping a resident service. The helper is outside the payload.
    source = Path(__file__).resolve().read_bytes()
    write(directory() / 'migration.py', source, 0o700, 'stable-helper')
    write(directory() / 'supervisor', SUPERVISOR, 0o700, 'stable-supervisor')
    hook = rooted('/etc/init.d/teavpn-bootstrap-recovery')
    if hook.exists() and read(hook) != BOOT_HOOK:
        raise MigrationError('BOOT_RECOVERY_HOOK_CONFLICT')
    write(hook, BOOT_HOOK, 0o755, 'boot-hook')
    link = rooted('/etc/rc.d/S15teavpn-bootstrap-recovery')
    if link.is_symlink():
        if os.readlink(link) != '../init.d/teavpn-bootstrap-recovery':
            raise MigrationError('BOOT_RECOVERY_LINK_CONFLICT')
    elif link.exists():
        raise MigrationError('BOOT_RECOVERY_LINK_CONFLICT')
    else:
        link.symlink_to('../init.d/teavpn-bootstrap-recovery')
        sync(link.parent)
    boundary('boot-link:durable')


def snapshot(manifest, verified):
    originals = []
    for index, item in enumerate(manifest['files']):
        path = rooted(item['target'])
        safe(path, create=True)
        record = {'target': item['target'], 'exists': path.exists()}
        if record['exists']:
            raw = read(path)
            record.update(mode=stat.S_IMODE(path.stat().st_mode), sha256=hashlib.sha256(raw).hexdigest())
            write(directory() / 'backups' / str(index), raw, label='backup-' + str(index))
        originals.append(record)
    protected_backup = []
    for index, (name, digest) in enumerate(verified['protected'].items()):
        path = rooted(name)
        record = {'target': name, 'exists': digest is not None}
        if record['exists']:
            raw = read(path)
            record.update(mode=stat.S_IMODE(path.stat().st_mode), sha256=hashlib.sha256(raw).hexdigest())
            write(directory() / 'protected' / str(index), raw, label='protected-' + str(index))
        protected_backup.append(record)
    transaction = {'format': 1, 'state': 'installing', 'key_id': manifest['key_id'],
        'deviceId': verified['deviceId'], 'protected': verified['protected'], 'prior': originals,
        'protected_backup': protected_backup, 'prior_links': links(),
        'native': any(item['target'] in NATIVE for item in manifest['files'])}
    json_write(directory() / 'journal.json', transaction, 'journal-installing')
    return transaction


def guarded_init(raw):
    if INIT_GUARD in raw:
        return raw
    first, separator, rest = raw.partition(b'\n')
    if not first.startswith(b'#!/bin/sh /etc/rc.common'):
        raise MigrationError('UNSUPPORTED_INIT_SCRIPT')
    return first + b'\n' + INIT_GUARD + rest


def clear_own_maintenance():
    path = rooted('/etc/teavpn/ota/maintenance')
    try:
        if read(path, 128) == b'bootstrap\n':
            path.unlink()
            sync(path.parent)
    except FileNotFoundError:
        pass


def clear_pending():
    path = directory() / 'pending'
    path.unlink(missing_ok=True)
    sync(directory())


def local_health(started, timeout=60, native=False):
    deadline, consecutive = time.monotonic() + timeout, 0
    while time.monotonic() < deadline:
        try:
            ubus = run(['ubus', '-t', '2', 'list', 'teavpn'], timeout=4, check=False)
            path = rooted('/tmp/teavpn/public-status.json')
            value = json_read(path, {})
            fresh = path.stat().st_mtime >= started and time.time() - path.stat().st_mtime < 15
            good = (not ubus.returncode and b'teavpn' in ubus.stdout.splitlines()
                and fresh and isinstance(value.get('data', {}).get('router'), dict))
            if good and native:
                probe = run(['ubus', '-t', '2', 'call', 'teavpn.native', 'capabilities', '{}'], timeout=4, check=False)
                capabilities = json.loads(probe.stdout) if not probe.returncode else {}
                good = capabilities.get('protocol') == 1 and capabilities.get('nativeProbe') is True
        except (OSError, MigrationError, AttributeError, ValueError, TypeError):
            good = False
        consecutive = consecutive + 1 if good else 0
        if consecutive >= 3:
            return True
        time.sleep(2)
    return False


def rollback(transaction, restart=False):
    prior = transaction.get('prior')
    if (transaction.get('format') != 1 or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,31}', transaction.get('key_id', ''))
            or not isinstance(prior, list) or not 5 <= len(prior) <= 64):
        raise MigrationError('RECOVERY_JOURNAL_INVALID')
    seen = set()
    for index, item in enumerate(prior):
        if (not isinstance(item, dict) or not allowed(item.get('target'), transaction['key_id'])
                or item['target'] in seen or type(item.get('exists')) is not bool):
            raise MigrationError('RECOVERY_JOURNAL_INVALID')
        seen.add(item['target'])
        if item['exists']:
            raw = read(directory() / 'backups' / str(index))
            if (hashlib.sha256(raw).hexdigest() != item.get('sha256') or type(item.get('mode')) is not int
                    or item['mode'] & ~0o777):
                raise MigrationError('RECOVERY_BACKUP_INVALID')
        safe(rooted(item['target']), create=True)
    protected = transaction.get('protected_backup')
    if not isinstance(protected, list) or not 1 <= len(protected) <= 128:
        raise MigrationError('RECOVERY_JOURNAL_INVALID')
    for index, item in enumerate(protected):
        if not isinstance(item, dict):
            raise MigrationError('RECOVERY_JOURNAL_INVALID')
        target = item.get('target', '')
        if (not (target in PROTECTED or re.fullmatch(r'/etc/config/[A-Za-z0-9_-]+', target))
                or type(item.get('exists')) is not bool):
            raise MigrationError('RECOVERY_JOURNAL_INVALID')
        safe(rooted(target), create=True)
        if item['exists']:
            raw = read(directory() / 'protected' / str(index))
            if (hashlib.sha256(raw).hexdigest() != item.get('sha256') or type(item.get('mode')) is not int
                    or item['mode'] & ~0o777):
                raise MigrationError('RECOVERY_BACKUP_INVALID')
    old_links = transaction.get('prior_links')
    if not isinstance(old_links, dict) or any(not re.fullmatch(r'[SK][0-9]{2}(?:' + '|'.join(SERVICES) + ')', name)
            or target != '../init.d/' + name[3:] for name, target in old_links.items()):
        raise MigrationError('RECOVERY_LINKS_INVALID')
    if restart:
        stop_services()
    # Keep init guards until all old libraries/protected settings are durable.
    for index, item in enumerate(prior):
        if item['target'].startswith('/etc/init.d/'):
            continue
        path = rooted(item['target'])
        if item['exists']:
            write(path, read(directory() / 'backups' / str(index)), item['mode'], 'restore-' + str(index))
        else:
            path.unlink(missing_ok=True)
            sync(path.parent)
            boundary('remove-' + str(index) + ':durable')
    for index, item in enumerate(protected):
        path = rooted(item['target'])
        if item['exists']:
            write(path, read(directory() / 'protected' / str(index)), item['mode'], 'restore-protected-' + str(index))
        elif path.exists():
            path.unlink()
            sync(path.parent)
            boundary('remove-protected-' + str(index) + ':durable')
    for index, item in enumerate(prior):
        if not item['target'].startswith('/etc/init.d/'):
            continue
        path = rooted(item['target'])
        if item['exists']:
            write(path, read(directory() / 'backups' / str(index)), item['mode'], 'restore-' + str(index))
        else:
            path.unlink(missing_ok=True)
            sync(path.parent)
            boundary('remove-' + str(index) + ':durable')
    set_links(old_links)
    transaction['state'] = 'rolled_back'
    json_write(directory() / 'journal.json', transaction, 'journal-rolled-back')
    clear_pending()
    clear_own_maintenance()
    if restart:
        for name in ('teavpnd', 'teavpn', 'teavpn-fleet'):
            if any(link.startswith('S') and link.endswith(name) for link in old_links):
                service(name, 'start')
    return status()


def recover(restart=False):
    with locked():
        transaction = json_read(directory() / 'journal.json', {})
        if transaction.get('state') in ACTIVE:
            transaction.setdefault('errorCode', 'MIGRATION_INTERRUPTED')
            return rollback(transaction, restart)
        if transaction and transaction.get('state') not in ('healthy', 'rolled_back', 'failed'):
            raise MigrationError('RECOVERY_JOURNAL_INVALID')
        if transaction.get('state') in ('healthy', 'rolled_back'):
            clear_pending()
            clear_own_maintenance()
        return status()


def apply(bundle, expected_device_id):
    with locked():
        previous = json_read(directory() / 'journal.json', {})
        if previous.get('state') == 'healthy':
            if previous.get('deviceId') != expected_device_id:
                raise MigrationError('DEVICE_ID_MISMATCH_OR_UNPAIRED')
            return status()
        if previous.get('state') in ACTIVE:
            rollback(previous, restart=True)
        verified = plan(bundle, expected_device_id)
        manifest = load_bundle(bundle)
        stable_helpers()
        transaction = snapshot(manifest, verified)
        try:
            write(directory() / 'pending', b'bootstrap\n', label='pending')
            # Stable CGI/hotplug readers respect this barrier during replacement.
            write(rooted('/etc/teavpn/ota/maintenance'), b'bootstrap\n', label='maintenance')
            stop_services()
            # Guard every old service before replacing even the first library.
            # Otherwise a failed START15 recovery could fall through to an old
            # unguarded START18 script importing a partly replaced generation.
            for name in SERVICES:
                path = rooted('/etc/init.d/' + name)
                if path.exists():
                    write(path, guarded_init(read(path)), stat.S_IMODE(path.stat().st_mode), 'old-init-guard-' + name)
            for index, item in enumerate(manifest['files']):
                raw = read(Path(bundle) / item['file'])
                if hashlib.sha256(raw).hexdigest() != item['sha256']:
                    raise MigrationError('BASELINE_HASH_MISMATCH')
                if item['target'].startswith('/etc/init.d/'):
                    raw = guarded_init(raw)
                write(rooted(item['target']), raw, item['mode'], 'install-' + str(index))
            expected_links = dict(transaction['prior_links'])
            for name, start in STARTS.items():
                if name == 'teavpnd' and not transaction['native']:
                    continue
                expected_links['S%02d%s' % (start, name)] = '../init.d/' + name
            set_links(expected_links)
            if fingerprints(protected_paths()) != verified['protected']:
                raise MigrationError('PROTECTED_SETTINGS_CHANGED')
            transaction['state'] = 'awaiting_health'
            json_write(directory() / 'journal.json', transaction, 'journal-awaiting-health')
            # No network/UCI/SSID/firewall reload; the controller replaces its
            # legacy LAN guard on its own before contacting the subscription API.
            started = time.time()
            if transaction['native']:
                service('teavpnd', 'start')
            service('teavpn', 'start')
            if not local_health(started, 60, transaction['native']):
                raise MigrationError('LOCAL_HEALTH_FAILED')
            if fingerprints(protected_paths()) != verified['protected']:
                raise MigrationError('PROTECTED_SETTINGS_CHANGED')
            transaction['state'] = 'healthy'
            json_write(directory() / 'journal.json', transaction, 'journal-healthy')
            clear_pending()
            clear_own_maintenance()
            return status()
        except Exception as exc:
            transaction['errorCode'] = str(exc) if isinstance(exc, MigrationError) else 'MIGRATION_FAILED'
            rollback(transaction, restart=True)
            return status()


def status():
    transaction = json_read(directory() / 'journal.json', {})
    return {key: transaction[key] for key in ('state', 'deviceId', 'errorCode') if key in transaction} or {'state': 'ready'}


def launch(bundle, expected_device_id):
    with locked():
        identity(expected_device_id)
        # Validate every staged byte before a detached job is acknowledged.
        load_bundle(bundle)
        previous = json_read(directory() / 'journal.json', {})
        if previous.get('state') == 'healthy':
            if previous.get('deviceId') != expected_device_id:
                raise MigrationError('DEVICE_ID_MISMATCH_OR_UNPAIRED')
            return status()
        pid = json_read(directory() / 'launch.json', {}).get('pid')
        if type(pid) is int and pid > 1:
            try:
                command = read(rooted('/proc/' + str(pid) + '/cmdline'), 8192)
                if b'/etc/teavpn/bootstrap-migration/supervisor' in command.split(b'\x00'):
                    return {'state': 'installing', 'started': True}
            except (OSError, MigrationError):
                pass
        stable_helpers()
        log = directory() / 'migration.log'
        safe(log)
        fd = os.open(log, os.O_CREAT | os.O_APPEND | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            child = subprocess.Popen(['/bin/ash', str(directory() / 'supervisor'), str(Path(bundle)), expected_device_id],
                stdin=subprocess.DEVNULL, stdout=fd, stderr=fd, close_fds=True, start_new_session=True)
        finally:
            os.close(fd)
        json_write(directory() / 'launch.json', {'pid': child.pid}, 'launch')
        return {'state': 'installing', 'started': True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan', 'launch', 'apply', 'recover', 'status'))
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--expected-device-id')
    parser.add_argument('--restart', action='store_true')
    args = parser.parse_args(argv)
    try:
        if os.geteuid() != 0:
            raise MigrationError('ROOT_REQUIRED')
        if args.action in ('plan', 'launch', 'apply') and (args.bundle is None or not args.bundle.is_absolute() or not args.expected_device_id):
            raise MigrationError('BUNDLE_AND_EXPECTED_DEVICE_REQUIRED')
        if args.action == 'apply':
            # All external operations also have their own shorter deadlines.
            def expired(*_):
                raise MigrationError('MIGRATION_TIMEOUT')
            signal.signal(signal.SIGALRM, expired)
            signal.alarm(600)
        result = (recover(args.restart) if args.action == 'recover' else status() if args.action == 'status'
            else globals()[args.action](args.bundle, args.expected_device_id))
        print(json.dumps(result, sort_keys=True))
        return 0 if result['state'] not in ('rolled_back', 'failed') else 2
    except (MigrationError, OSError, ValueError, SyntaxError, TypeError, AttributeError) as exc:
        # Never print raw exception/system responses: they may contain secrets.
        code = str(exc) if isinstance(exc, MigrationError) and re.fullmatch(r'[A-Z][A-Z0-9_]{1,95}', str(exc)) else 'MIGRATION_NOT_COMPLETED'
        result = {'state': 'failed', 'errorCode': code}
        try:
            if str(uuid.UUID(args.expected_device_id)) == args.expected_device_id:
                result['deviceId'] = args.expected_device_id
        except (ValueError, TypeError, AttributeError):
            pass
        if args.action == 'apply':
            try:
                with locked():
                    previous = json_read(directory() / 'journal.json', {})
                    if previous.get('state') not in (*ACTIVE, 'healthy', 'rolled_back'):
                        json_write(directory() / 'journal.json', result, 'journal-failed')
            except (MigrationError, OSError):
                pass
        print(json.dumps(result))
        return 2


if __name__ == '__main__':
    sys.exit(main())
