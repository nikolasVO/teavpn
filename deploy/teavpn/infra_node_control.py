#!/usr/bin/env python3
"""Restricted local root helper: additive route install/revoke with rollback.

Invoke directly by an operator or an SSH forced command. Never grant the web API
sudo to this helper. Input goes over stdin and output contains no UUIDs/keys.
"""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from infra_bindings import MANIFEST, apply_bindings, read_manifest, validate_binding
from harden_xray import harden

CONFIG = Path('/usr/local/etc/xray/config.json')
LEGACY = Path('/etc/teavpn/clients.json')
PENDING = Path('/etc/teavpn/infra-restart-pending.json')


def metrics():
    """Local measured counters. Rates need two samples; connection count unknown."""
    memory = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        key, value = line.split(':', 1)
        memory[key] = int(value.split()[0]) * 1024
    interface_file = Path('/etc/teavpn/infra-metrics-interfaces.json')
    selected = []
    if interface_file.exists():
        import stat
        st = interface_file.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077 or st.st_size > 4096:
            raise ValueError('Metric interface selection must be a root-only regular file')
        selected = json.loads(interface_file.read_text())
        if not isinstance(selected,list) or len(selected)>32 or any(not isinstance(value,str) or not value or len(value)>15 for value in selected):
            raise ValueError('Invalid metric interface selection')
    interfaces = []
    for line in Path('/proc/net/dev').read_text().splitlines()[2:]:
        interface, counters = line.split(':', 1)
        if interface.strip() not in selected:
            continue
        values = counters.split()
        interfaces.append((int(values[0]), int(values[8])))
    cpu = [int(value) for value in Path('/proc/stat').read_text().splitlines()[0].split()[1:]]
    return {'source': 'server_operator', 'scope': 'server',
            'observed_at': __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
            'metrics': {'ram_total_bytes': memory['MemTotal'],
                        'ram_used_bytes': memory['MemTotal'] - memory.get('MemAvailable', memory.get('MemFree', 0)),
                        'rx_bytes': sum(item[0] for item in interfaces) if interfaces else None,
                        'tx_bytes': sum(item[1] for item in interfaces) if interfaces else None,
                        'cpu_percent': None, 'active_connections': None,
                        'rx_bytes_per_second': None, 'tx_bytes_per_second': None},
            'cpu_ticks': {'total': sum(cpu), 'idle': sum(cpu[3:5])},
            'generation': Path('/proc/sys/kernel/random/boot_id').read_text().strip()}


def _atomic(path, payload):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.infra-')
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(payload, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def install(request):
    from node_control import active, candidate
    action = request.get('action')
    if action not in ('install','revoke','validate') or set(request) - {'action','binding','binding_id','expected_config_sha256'}:
        raise ValueError('Unsupported infrastructure operation')
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    if CONFIG.is_symlink() or MANIFEST.is_symlink() or LEGACY.is_symlink() or PENDING.is_symlink():
        raise ValueError('Symlinked service state is prohibited')
    import hashlib
    old_config = CONFIG.read_bytes()
    if request.get('expected_config_sha256') != hashlib.sha256(old_config).hexdigest():
        raise ValueError('Configuration changed; render and validate again')
    legacy = json.loads(LEGACY.read_text())
    owners = {client['uuid'] for client in active(legacy)}
    bindings = read_manifest()
    if action in ('install','validate'):
        binding = validate_binding(request.get('binding'))
        if binding['owner_uuid'] not in owners:
            raise ValueError('Owner entitlement is inactive')
        existing = [item for item in bindings if item['id'] == binding['id']]
        if existing and existing[0] != binding:
            raise ValueError('Binding ID already exists; revoke it before adding a revision')
        if not existing:
            bindings.append(binding)
    else:
        from infra_bindings import binding_id
        identity = binding_id(request.get('binding_id'))
        bindings = [item for item in bindings if item['id'] != identity]
    updated = apply_bindings(candidate(json.loads(old_config), legacy, bindings=[]), bindings, owners)
    fd, name = tempfile.mkstemp(dir=CONFIG.parent, prefix='.infra-test-', suffix='.json')
    old_manifest = MANIFEST.read_bytes() if MANIFEST.exists() else None
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(updated, stream)
            stream.flush()
            os.fsync(stream.fileno())
        subprocess.run(['/usr/local/bin/xray','run','-test','-config',name], capture_output=True, timeout=20, check=True)
        if action == 'validate':
            return {'validated': True, 'installed': False}
        backup = Path('/var/backups/teavpn/infra')
        backup.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = str(time.time_ns())
        for suffix, data in (('config.json', old_config), ('bindings.json', old_manifest or b'[]')):
            destination = backup / (stamp + '-' + suffix)
            destination.write_bytes(data)
            destination.chmod(0o600)
        # Shared lock with entitlement writer ensures no mixed snapshots.
        _atomic(PENDING, {'expected_config_sha256': hashlib.sha256(json.dumps(updated).encode()).hexdigest()})
        _atomic(MANIFEST, bindings)
        os.replace(name, CONFIG)
        CONFIG.chmod(0o600)
        try:
            subprocess.run(['systemctl','restart','xray'], capture_output=True, timeout=30, check=True)
            subprocess.run(['systemctl','is-active','--quiet','xray'], capture_output=True, timeout=5, check=True)
            PENDING.unlink(missing_ok=True)
        except Exception:
            _atomic(CONFIG, json.loads(old_config))
            if old_manifest is not None:
                _atomic(MANIFEST, json.loads(old_manifest))
            else:
                MANIFEST.unlink(missing_ok=True)
            restored = subprocess.run(['systemctl','restart','xray'], capture_output=True, timeout=30)
            alive = subprocess.run(['systemctl','is-active','--quiet','xray'], capture_output=True, timeout=5)
            if restored.returncode == 0 and alive.returncode == 0:
                PENDING.unlink(missing_ok=True)
            raise RuntimeError('Route installation failed; previous configuration restored') from None
        for path in sorted(backup.glob('*.json'), key=lambda p: p.stat().st_mtime)[:-60]:
            path.unlink()
        return {'validated': True, 'installed': action == 'install', 'revoked': action == 'revoke'}
    finally:
        Path(name).unlink(missing_ok=True)


def main():
    os.umask(0o077)
    raw = sys.stdin.buffer.read(1048577)
    if len(raw) > 1048576:
        raise ValueError('Request too large')
    request = json.loads(raw)
    if request == {'action': 'metrics'}:
        print(json.dumps(metrics()))
        return
    with open('/run/lock/teavpn-node.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = install(request)
    print(json.dumps(result))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps({'ready': False, 'error': type(exc).__name__}))
        raise SystemExit(1)
