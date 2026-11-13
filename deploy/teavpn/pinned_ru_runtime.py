#!/usr/bin/env python3
"""Dedicated strict Xray process manager; never controls the legacy unit.

Root-reviewed configuration, binary and private state directory are mandatory.
Clients retain their independent firewall/VPN guard throughout a process reset.
This module intentionally does not enroll accounts or install a systemd unit.
Controlled ingress stops fsync the last measured StatsService counters before
signalling. Bytes after that query, abrupt crashes and unreadable counters can
leave an accounting gap; credential retirement still closes the route.
"""
import fcntl
import hashlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import sys
import time


def private_directory(path):
    path = Path(path)
    info = path.lstat()
    if (os.geteuid() != 0 or not path.is_absolute() or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError('Root-owned private runtime directory required')
    return path


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name('.' + path.name + '-' + os.urandom(8).hex())
    try:
        with temporary.open('x') as stream:
            temporary.chmod(0o600)
            json.dump(value, stream, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        temporary.unlink(missing_ok=True)


def manager_lock(directory, exclusive=True):
    descriptor = os.open(Path(directory)/'manager.lock', os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW, 0o600)
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o600:
        os.close(descriptor)
        raise ValueError('Private manager lock required')
    fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
    return os.fdopen(descriptor, 'r+')


def process_identity(pid):
    try:
        base = Path('/proc') / str(pid)
        # Fields after the command's final ')' start at proc stat field 3.
        started = base.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19]
        return {'pid': pid, 'started': started,
                'command': base.joinpath('cmdline').read_bytes().split(b'\0')[:-1]}
    except (FileNotFoundError, ProcessLookupError):
        return None


def owns_listener(identity, listen, port):
    """Prove a listening TCP inode belongs to this exact core process."""
    if process_identity(identity['pid']) != identity:
        return False
    sockets = set()
    try:
        for descriptor in Path('/proc', str(identity['pid']), 'fd').iterdir():
            try:
                target = os.readlink(descriptor)
            except FileNotFoundError:
                continue
            if target.startswith('socket:[') and target.endswith(']'):
                sockets.add(target[8:-1])
        expected = ipaddress.ip_address(listen)
        for table in ('tcp', 'tcp6'):
            for line in Path('/proc', str(identity['pid']), 'net', table).read_text().splitlines()[1:]:
                fields = line.split()
                address, bound_port = fields[1].split(':')
                if fields[3] != '0A' or int(bound_port, 16) != port or fields[9] not in sockets:
                    continue
                raw = bytes.fromhex(address)
                # procfs prints each address word in the machine byte order.
                if sys.byteorder == 'little':
                    raw = b''.join(raw[index:index+4][::-1] for index in range(0, len(raw), 4))
                actual = ipaddress.ip_address(raw)
                if isinstance(actual, ipaddress.IPv6Address) and actual.ipv4_mapped is not None:
                    actual = actual.ipv4_mapped
                # Go may serve an IPv4 wildcard through a dual-stack IPv6
                # wildcard. The caller also proves the requested TCP connect.
                same_bind = actual == expected or (expected.is_unspecified and actual.is_unspecified)
                if same_bind and process_identity(identity['pid']) == identity:
                    return True
    except (FileNotFoundError, ProcessLookupError):
        return False
    return False


def stop_owned(directory, *, drain=True):
    path = directory / 'process.json'
    if not path.exists():
        return None
    state = json.loads(path.read_text())
    current = process_identity(state['pid'])
    def accounting_gap(reason):
        try:
            atomic_json(directory/'accounting-gap.json', {'at': time.time(), 'pid': state['pid'],
                'process_start_id': state['started'], 'reason': reason,
                'route_closed': True, 'final_counter_receipt_missing': True})
        except OSError:
            # A full/unwritable disk must not preserve a revoked credential.
            logging.exception('Strict accounting gap could not be persisted; closing route')
    if current is None or (current['started'] == state['started'] and not current['command']):
        if drain and state.get('billable') is True:
            accounting_gap('process_exited_before_drain')
        path.unlink()
        return None
    expected = [entry.encode() for entry in state['command']]
    if current['started'] != state['started'] or current['command'] != expected:
        raise ValueError('Dedicated runtime PID identity changed; refusing to signal it')
    if drain and state.get('billable') is True:
        try:
            from pinned_ru_stats import drain_before_stop
            if drain_before_stop(directory, state) is None:
                accounting_gap('process_exited_before_drain')
        except Exception as error:
            # Revocation and fail-closed routing take precedence over retaining
            # an unreadable process. Never conceal its missing final receipt.
            accounting_gap(type(error).__name__)
    # StatsService may take seconds: never signal a PID that changed during it.
    remaining = process_identity(current['pid'])
    if remaining is None or remaining['started'] != state['started'] or remaining['command'] != expected:
        path.unlink()
        return time.time()
    try:
        os.kill(current['pid'], signal.SIGTERM)
    except ProcessLookupError:
        path.unlink()
        return time.time()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        remaining = process_identity(current['pid'])
        if remaining is None:
            break
        # A reaped-by-init zombie no longer has the expected command line.
        if remaining['command'] != expected:
            break
        time.sleep(.03)
    remaining = process_identity(current['pid'])
    if remaining and remaining['command'] == expected and remaining['started'] == state['started']:
        os.kill(current['pid'], signal.SIGKILL)
    path.unlink()
    return time.time()


def validate_inbounds(config):
    inbounds = config.get('inbounds', [])
    api = config.get('api', {})
    api_inbounds = 0
    if not inbounds:
        raise ValueError('Dedicated strict runtime needs reviewed inbounds')
    for inbound in inbounds:
        if inbound.get('protocol') == 'vless':
            continue
        exact_rule = {'type': 'field', 'inboundTag': [inbound.get('tag')], 'outboundTag': api.get('tag')}
        if (inbound.get('protocol') != 'dokodemo-door' or inbound.get('listen') != '127.0.0.1'
                or inbound.get('settings') != {'address': '127.0.0.1'}
                or api.get('services') != ['StatsService'] or not api.get('tag')
                or exact_rule not in config.get('routing', {}).get('rules', [])):
            raise ValueError('Only the exact loopback StatsService inbound is permitted')
        api_inbounds += 1
    if api_inbounds > 1:
        raise ValueError('Duplicate StatsService inbound')


def apply(directory, binary, binary_sha256, config, *, accounting=None):
    directory = private_directory(directory)
    binary = Path(binary)
    info = binary.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
            or hashlib.sha256(binary.read_bytes()).hexdigest() != binary_sha256):
        raise ValueError('Dedicated binary does not match its reviewed SHA256')
    version = subprocess.run([str(binary), 'version'], capture_output=True, text=True, timeout=5, check=True).stdout
    if 'teavpn-persistent-fakedns-v1' not in version:
        raise ValueError('Dedicated runtime requires the reviewed native capability')
    validate_inbounds(config)
    if accounting is None:
        from pinned_ru_stats import DESCRIPTOR, private_json
        if DESCRIPTOR.exists():
            descriptor = private_json(DESCRIPTOR)
            if descriptor.get('directory') == str(directory):
                accounting = descriptor.get('accounting')
    if accounting not in (None, 'ingress', 'infrastructure'):
        raise ValueError('Invalid strict process accounting role')
    generation = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    candidate = directory / ('config-' + generation + '.json')
    atomic_json(candidate, config)
    subprocess.run([str(binary), 'run', '-test', '-config', str(candidate)], capture_output=True, timeout=10, check=True)
    with manager_lock(directory):
        reset_at = stop_owned(directory)
        log = (directory / 'core.log').open('a')
        os.chmod(log.name, 0o600)
        command = [str(binary), 'run', '-config', str(candidate)]
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        log.close()
        # procfs may briefly expose the spawning interpreter's argv after fork
        # and before the child's exec is observable. Never freeze that argv as
        # the core identity: wait for this exact generated command first.
        identity_deadline = time.monotonic() + 2
        expected_command = [os.fsencode(value) for value in command]
        while True:
            if process.poll() is not None:
                raise RuntimeError('Dedicated core exited before readiness')
            identity = process_identity(process.pid)
            if identity is not None and identity['command'] == expected_command:
                break
            if time.monotonic() >= identity_deadline:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
                raise RuntimeError('Dedicated core executable identity was not established')
            time.sleep(.01)
        atomic_json(directory / 'process.json', {'pid': process.pid, 'started': identity['started'],
            'command': command, 'billable': accounting == 'ingress'})
        deadline = time.monotonic() + 5
        try:
            for inbound in config['inbounds']:
                listen = inbound.get('listen', '127.0.0.1')
                if listen == '0.0.0.0':
                    listen = '127.0.0.1'
                while True:
                    if process.poll() is not None:
                        raise RuntimeError('Dedicated core failed startup')
                    try:
                        with socket.create_connection((listen, inbound['port']), timeout=.1):
                            if owns_listener(identity, inbound.get('listen', '127.0.0.1'), inbound['port']):
                                break
                    except OSError:
                        pass
                    if time.monotonic() >= deadline:
                        current_identity = process_identity(process.pid)
                        raise RuntimeError('Dedicated core listener ownership readiness timeout for '
                                           +str(inbound.get('listen', '127.0.0.1'))+':'+str(inbound['port'])
                                           +'; identity_changed='+str(current_identity != identity)
                                           +'; start='+identity['started']+'/'+str(current_identity and current_identity['started'])
                                           +'; argv_lengths='+str([len(value) for value in identity['command']])
                                           +'/'+str(current_identity and [len(value) for value in current_identity['command']]))
                    time.sleep(.03)
        except BaseException:
            stop_owned(directory)
            raise
        if process.poll() is not None or process_identity(process.pid) != identity:
            stop_owned(directory)
            raise RuntimeError('Dedicated core exited before its readiness was committed')
        process_generation = hashlib.sha256((str(process.pid) + ':' + identity['started']).encode()).hexdigest()
        result = {'generation': generation, 'process_generation': process_generation,
                  'process_start_id': identity['started'], 'applied_at': time.time(),
                  'binary': str(binary), 'binary_sha256': binary_sha256,
                  'old_connections_reset_at': reset_at, 'pid': process.pid}
        atomic_json(directory / 'application.json', result)
        return result


def stop(directory, *, drain=True):
    directory = private_directory(directory)
    with manager_lock(directory):
        return stop_owned(directory, drain=drain)
