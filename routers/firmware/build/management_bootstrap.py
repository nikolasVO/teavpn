#!/usr/bin/env python3
"""Local management-only upgrade for an already installed ucode TeaVPN router.

The generated standalone file contains four public modules, no credentials.
Network configuration, customer pairing, VPN engine and OpenWrt stay untouched.
Payload order is deliberate: both old and new init files can use every prefix
of an interrupted install. A pending transaction is recovered before a retry.
"""
import argparse
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid

PAYLOAD = {}
ROOT = Path('/')
TARGETS = (
    '/usr/lib/teavpn/service_console.py',
    '/usr/lib/teavpn/fleet-controller.uc',
    '/usr/lib/teavpn/fleet_agent.py',
    '/etc/init.d/teavpn-fleet',
)
PROTECTED = ('/etc/teavpn/device.json', '/etc/teavpn/settings.json',
             '/etc/teavpn/defaults.json', '/etc/teavpn/fleet.json',
             '/etc/teavpn/devices.json', '/etc/teavpn/updates.json',
             '/etc/shadow', '/etc/passwd', '/etc/dropbear/dropbear_ed25519_host_key')


class UpgradeError(Exception):
    pass


def path(name):
    value = ROOT / name.lstrip('/')
    if '..' in value.parts:
        raise UpgradeError('UNSAFE_PATH')
    for parent in (value, *value.parents):
        if parent.is_symlink():
            raise UpgradeError('SYMLINK_FORBIDDEN')
        if parent == ROOT:
            break
    return value


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(name):
    p = path(name)
    if not p.exists():
        return None
    if not p.is_file() or p.stat().st_size > 2 * 1024 * 1024:
        raise UpgradeError('UNSUPPORTED_FILE')
    return p.read_bytes()


def sync_dir(directory):
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write(name, raw, mode=0o600):
    p = path(name)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix='.management-', dir=p.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, p)
        sync_dir(p.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run(args, timeout=15):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=timeout, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    if result.returncode:
        raise UpgradeError('CHECK_OR_SERVICE_FAILED:' + Path(args[0]).name)
    return result.stdout


def payload():
    if set(PAYLOAD) != set(TARGETS):
        raise UpgradeError('BUILD_STANDALONE_PACKAGE_FIRST')
    result = {}
    for name in TARGETS:
        item = PAYLOAD[name]
        raw = base64.b64decode(item['data'], validate=True)
        if digest(raw) != item['sha256'] or not 0 < len(raw) <= 100000:
            raise UpgradeError('PAYLOAD_CHECKSUM_INVALID')
        if item['mode'] != (0o755 if name.startswith('/etc/init.d/') else 0o644):
            raise UpgradeError('PAYLOAD_MODE_INVALID')
        if name.endswith('.py'):
            compile(raw, name, 'exec')
        result[name] = raw
    # An old controller may still call cycle(); it must become a no-op after
    # the independent service is installed, without restarting the VPN.
    if b'if not independent and independent_available():' not in result[TARGETS[2]]:
        raise UpgradeError('LEGACY_CONTROLLER_GUARD_MISSING')
    return result


def protected():
    names = set(PROTECTED)
    config = path('/etc/config')
    if config.is_dir():
        for p in config.iterdir():
            if not re.fullmatch(r'[A-Za-z0-9_-]+', p.name):
                raise UpgradeError('UNSUPPORTED_UCI_NAME')
            names.add('/etc/config/' + p.name)
    return {name: digest(raw) if (raw := read(name)) is not None else None for name in sorted(names)}


def links():
    result = {}
    directory = path('/etc/rc.d')
    for p in directory.iterdir():
        if re.fullmatch(r'[SK][0-9]{2}teavpn-fleet', p.name):
            if not p.is_symlink() or os.readlink(p) != '../init.d/teavpn-fleet':
                raise UpgradeError('UNSAFE_SERVICE_LINK')
            result[p.name] = os.readlink(p)
    return result


def restore_links(values):
    directory = path('/etc/rc.d')
    for name, target in values.items():
        if not re.fullmatch(r'[SK][0-9]{2}teavpn-fleet', name) or target != '../init.d/teavpn-fleet':
            raise UpgradeError('UNSAFE_SAVED_LINK')
    # Validate every current link before removing any of them.
    for name in links():
        (directory / name).unlink()
    for name, target in values.items():
        (directory / name).symlink_to(target)
    sync_dir(directory)


def state(value=None):
    name = '/etc/teavpn/management-bootstrap/state.json'
    if value is not None:
        write(name, json.dumps(value, sort_keys=True).encode())
    raw = read(name)
    return json.loads(raw) if raw else None


@contextlib.contextmanager
def locked():
    directory = path('/tmp/teavpn')
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path('/tmp/teavpn/management-upgrade.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UpgradeError('ANOTHER_MANAGEMENT_UPGRADE_RUNNING') from None
        yield


def preflight(device_id, files):
    if not device_id or str(uuid.UUID(device_id)) != device_id:
        raise UpgradeError('EXPECTED_DEVICE_ID_REQUIRED')
    board = json.loads(run(['ubus', 'call', 'system', 'board']))
    if (board.get('board_name') != 'xiaomi,mi-router-ax3000t'
            or board.get('rootfs_type') != 'squashfs'
            or board.get('release', {}).get('version') != '25.12.6'):
        raise UpgradeError('UNSUPPORTED_BOARD_OR_OPENWRT')
    device = json.loads(read('/etc/teavpn/device.json') or b'{}')
    if device.get('id') != device_id:
        raise UpgradeError('CUSTOMER_DEVICE_MISMATCH')
    defaults = json.loads(read('/etc/teavpn/defaults.json') or b'{}')
    if defaults.get('website_url', '').rstrip('/') != 'https://teavpn.cc':
        raise UpgradeError('MANAGEMENT_ORIGIN_NEEDS_MIGRATION')
    init = read('/etc/init.d/teavpn') or b''
    if b'/usr/bin/ucode' not in init or read('/usr/lib/teavpn/controller.uc') is None:
        raise UpgradeError('LEGACY_BASELINE_MIGRATION_REQUIRED')
    if read('/etc/teavpn/ota/recovery-blocked') is not None:
        raise UpgradeError('OTA_RECOVERY_PENDING')
    transaction = read('/etc/teavpn/ota/transaction.json')
    if transaction and json.loads(transaction).get('phase') in ('installing', 'awaiting_health'):
        raise UpgradeError('OTA_INSTALLATION_RUNNING')
    for directory in ('/overlay', '/tmp'):
        if shutil.disk_usage(path(directory)).free < 4 * 1024 * 1024:
            raise UpgradeError('INSUFFICIENT_FREE_SPACE')
    for name in TARGETS:
        read(name)  # Reject symlinks and unusual previous files before writes.
    links()
    with tempfile.TemporaryDirectory(prefix='teavpn-management-check-', dir=path('/tmp')) as temporary:
        stage = Path(temporary)
        for name, raw in files.items():
            (stage / Path(name).name).write_bytes(raw)
        run(['ucode', '-c', '-o', '/dev/null', str(stage / 'fleet-controller.uc')])
        run(['/bin/sh', '-n', str(stage / 'teavpn-fleet')])
        # Import the candidate agent with the installed core/networking. This
        # reads public status only; it does not enroll or contact the server.
        code = ('import sys,json;sys.path[:0]=[sys.argv[1],sys.argv[2]];'
                'import fleet_agent,service_console,networking;'
                'assert callable(networking.network_status);'
                'fleet_agent.public_status();fleet_agent.telemetry();print("ok")')
        run([sys.executable, '-B', '-c', code, str(stage), str(path('/usr/lib/teavpn'))], timeout=20)
    return {'compatible': True, 'network_changes': False, 'firmware_flash': False}


def service_ready():
    try:
        info = json.loads(run(['ubus', 'call', 'service', 'list', '{"name":"teavpn-fleet"}']))
        instances = info.get('teavpn-fleet', {}).get('instances', {})
        return bool(instances and any(v.get('running') is True for v in instances.values())
                    and json.loads(run(['ubus', 'call', 'teavpn.management', 'poll', '{}'])).get('queued'))
    except (UpgradeError, ValueError):
        return False


def restore(record):
    # Never invoke stop on the previous compatibility init: it may control the
    # main VPN service. Only the newly installed procd init may be stopped.
    current = read('/etc/init.d/teavpn-fleet')
    stop_confirmed = True
    if current and digest(current) == PAYLOAD[TARGETS[-1]]['sha256']:
        try:
            run([str(path('/etc/init.d/teavpn-fleet')), 'stop'])
        except (UpgradeError, OSError, subprocess.SubprocessError):
            # A failed service manager must not prevent restoring the files.
            # Record the unconfirmed stop separately for the local operator.
            stop_confirmed = False
    backup_name = record['backup']
    if not re.fullmatch(r'/etc/teavpn/management-bootstrap/backup-[0-9a-f-]{36}\.json', backup_name):
        raise UpgradeError('INVALID_BACKUP_PATH')
    previous = json.loads(read(backup_name))
    if set(previous) != set(TARGETS):
        raise UpgradeError('INVALID_BACKUP_CONTENT')
    # Disable the independent capability first; legacy polling can then resume.
    for name in reversed(TARGETS):
        item = previous[name]
        if item is None:
            p = path(name)
            p.unlink(missing_ok=True)
            sync_dir(p.parent)
        else:
            write(name, base64.b64decode(item['data'], validate=True), item['mode'])
    restore_links(record['links'])
    if protected() != record['protected']:
        raise UpgradeError('PROTECTED_CONFIGURATION_CHANGED')
    record['phase'] = 'rolled_back'
    record['service_stop_confirmed'] = stop_confirmed
    state(record)
    if not stop_confirmed:
        raise UpgradeError('FILES_RESTORED_SERVICE_STOP_UNCONFIRMED')
    return {'rolled_back': True, 'network_changes': False, 'firmware_flash': False}


def apply(device_id, files):
    with locked():
        prior = state()
        if prior and prior.get('phase') == 'installing':
            restore(prior)
        preflight(device_id, files)
        if prior and prior.get('phase') == 'installed' and all(read(n) == raw for n, raw in files.items()):
            if not service_ready():
                run([str(path('/etc/init.d/teavpn-fleet')), 'start'])
            if not service_ready():
                raise UpgradeError('INSTALLED_SERVICE_NOT_READY')
            return {'installed': True, 'already_current': True, 'enrollment_required': read('/etc/teavpn/fleet.json') is None}
        snapshot = {}
        for name in TARGETS:
            raw = read(name)
            snapshot[name] = None if raw is None else {'data': base64.b64encode(raw).decode(), 'mode': stat.S_IMODE(path(name).stat().st_mode)}
        backup_name = '/etc/teavpn/management-bootstrap/backup-' + str(uuid.uuid4()) + '.json'
        write(backup_name, json.dumps(snapshot).encode())
        record = {'phase': 'installing', 'backup': backup_name, 'links': links(), 'protected': protected(),
                  'payload_hashes': {n: digest(raw) for n, raw in files.items()}}
        state(record)
        try:
            # The init is installed last; every prefix has all dependencies of
            # its active init, including after a power interruption.
            for name, raw in files.items():
                write(name, raw, PAYLOAD[name]['mode'])
            run([str(path('/etc/init.d/teavpn-fleet')), 'enable'])
            run([str(path('/etc/init.d/teavpn-fleet')), 'restart'])
            deadline = time.monotonic() + 15
            while not service_ready():
                if time.monotonic() >= deadline:
                    raise UpgradeError('MANAGEMENT_SERVICE_NOT_READY')
                time.sleep(.25)
            if protected() != record['protected']:
                raise UpgradeError('PROTECTED_CONFIGURATION_CHANGED')
            record['phase'] = 'installed'
            state(record)
        except BaseException:
            restore(record)
            raise
        return {'installed': True, 'independent_management': True, 'service_console_v1': True,
                'network_changes': False, 'firmware_flash': False,
                'enrollment_required': read('/etc/teavpn/fleet.json') is None}


def build(destination):
    sources = Path(__file__).resolve().parents[1] / 'package/files'
    values = {}
    for name in TARGETS:
        raw = (sources / name.lstrip('/')).read_bytes()
        values[name] = {'data': base64.b64encode(raw).decode(), 'sha256': digest(raw),
                        'mode': 0o755 if name.startswith('/etc/init.d/') else 0o644}
    source = Path(__file__).read_text()
    marker = 'PAYLOAD = ' + '{}'
    if source.count(marker) != 1:
        raise UpgradeError('INVALID_BUILD_TEMPLATE')
    raw = source.replace(marker, 'PAYLOAD = ' + repr(values)).encode()
    compile(raw, '<standalone-management-upgrade>', 'exec')
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    checksum = digest(raw)
    result = destination / ('teavpn-management-' + checksum[:16] + '.py')
    result.write_bytes(raw)
    result.chmod(0o644)
    return {'filename': result.name, 'sha256': checksum, 'size': len(raw), 'files': list(TARGETS)}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'check', 'apply', 'rollback', 'status'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--device-id')
    args = parser.parse_args()
    try:
        if args.action == 'build':
            value = build(args.output)
        else:
            files = payload()
            if os.geteuid() != 0:
                raise UpgradeError('ROOT_REQUIRED')
            if args.action == 'check':
                value = preflight(args.device_id, files)
            elif args.action == 'apply':
                value = apply(args.device_id, files)
            elif args.action == 'rollback':
                with locked():
                    record = state()
                    if not record or record.get('phase') not in ('installed', 'installing'):
                        raise UpgradeError('NO_ACTIVE_UPGRADE')
                    value = restore(record)
            else:
                value = {'phase': (state() or {}).get('phase', 'not_installed'), 'service_ready': service_ready()}
        print(json.dumps(value, ensure_ascii=False, sort_keys=True))
    except (UpgradeError, ValueError, OSError, subprocess.SubprocessError) as error:
        # Never print exception arguments from subprocesses or credential files.
        code = str(error) if isinstance(error, UpgradeError) else type(error).__name__
        print(json.dumps({'error': code, 'installed': False}, ensure_ascii=False))
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
