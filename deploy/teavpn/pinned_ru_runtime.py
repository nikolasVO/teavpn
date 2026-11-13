#!/usr/bin/env python3
"""Dedicated strict Xray process manager; never controls the legacy unit.

Root-reviewed configuration, binary and private state directory are mandatory.
Clients retain their independent firewall/VPN guard throughout a process reset.
This module intentionally does not enroll accounts or install a systemd unit.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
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


def process_identity(pid):
    try:
        base = Path('/proc') / str(pid)
        # Fields after the command's final ')' start at proc stat field 3.
        started = base.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19]
        return {'pid': pid, 'started': started,
                'command': base.joinpath('cmdline').read_bytes().split(b'\0')[:-1]}
    except (FileNotFoundError, ProcessLookupError):
        return None


def stop_owned(directory):
    path = directory / 'process.json'
    if not path.exists():
        return None
    state = json.loads(path.read_text())
    current = process_identity(state['pid'])
    if current is None:
        path.unlink()
        return None
    expected = [entry.encode() for entry in state['command']]
    if current['started'] != state['started'] or current['command'] != expected:
        raise ValueError('Dedicated runtime PID identity changed; refusing to signal it')
    os.kill(current['pid'], signal.SIGTERM)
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


def apply(directory, binary, binary_sha256, config):
    directory = private_directory(directory)
    binary = Path(binary)
    info = binary.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
            or hashlib.sha256(binary.read_bytes()).hexdigest() != binary_sha256):
        raise ValueError('Dedicated binary does not match its reviewed SHA256')
    version = subprocess.run([str(binary), 'version'], capture_output=True, text=True, timeout=5, check=True).stdout
    if 'teavpn-persistent-fakedns-v1' not in version:
        raise ValueError('Dedicated runtime requires the reviewed native capability')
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
    generation = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    candidate = directory / ('config-' + generation + '.json')
    atomic_json(candidate, config)
    subprocess.run([str(binary), 'run', '-test', '-config', str(candidate)], capture_output=True, timeout=10, check=True)
    with (directory / 'manager.lock').open('a') as lock:
        os.chmod(lock.name, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        reset_at = stop_owned(directory)
        log = (directory / 'core.log').open('a')
        os.chmod(log.name, 0o600)
        command = [str(binary), 'run', '-config', str(candidate)]
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        log.close()
        identity = process_identity(process.pid)
        if identity is None:
            raise RuntimeError('Dedicated core exited before readiness')
        atomic_json(directory / 'process.json', {'pid': process.pid, 'started': identity['started'], 'command': command})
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
                            break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise RuntimeError('Dedicated core readiness timeout')
                        time.sleep(.03)
        except BaseException:
            stop_owned(directory)
            raise
        process_generation = hashlib.sha256((str(process.pid) + ':' + identity['started']).encode()).hexdigest()
        result = {'generation': generation, 'process_generation': process_generation,
                  'process_start_id': identity['started'], 'applied_at': time.time(),
                  'old_connections_reset_at': reset_at, 'pid': process.pid}
        atomic_json(directory / 'application.json', result)
        return result


def stop(directory):
    directory = private_directory(directory)
    with (directory / 'manager.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return stop_owned(directory)
