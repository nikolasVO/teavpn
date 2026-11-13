#!/usr/bin/env python3
"""Add/revoke entitled peers on an existing isolated AmneziaWG 3.1 interface.

This helper never creates interfaces, installs packages, changes firewall rules
or replaces existing peers. Verified kernel/package/firewall prerequisites are
provided in a root-owned node attestation, and checked again before every write.
"""
from datetime import datetime, timezone
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from uuid import UUID

PEERS = Path('/etc/teavpn/infra-awg-peers.json')
NODE = Path('/etc/teavpn/infra-awg-node.json')
AWG = '/usr/bin/awg'


def _read(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077 or st.st_size > 2097152:
        raise ValueError('AWG operator state must be a root-only regular file')
    return json.loads(path.read_text())


def _key(value):
    if not isinstance(value, str) or len(value) != 44 or len(base64.b64decode(value, validate=True)) != 32:
        raise ValueError('Invalid AWG peer key')
    return value


def _fresh(value):
    moment = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return moment.tzinfo is not None and moment > datetime.now(timezone.utc)


def runtime():
    attestation = _read(NODE)
    interface = attestation['interface']
    if not re.fullmatch(r'awg-tea[A-Za-z0-9_-]{0,8}', interface):
        raise ValueError('Only a dedicated TeaVPN AWG interface is permitted')
    if (attestation.get('protocol_version') != '3.1' or attestation.get('kernel_release') != os.uname().release
            or not _fresh(attestation['firewall_verified_until']) or attestation.get('isolated') is not True):
        raise ValueError('Fresh AWG kernel and firewall attestation is required')
    version = subprocess.run([AWG,'--version'],capture_output=True,text=True,timeout=5,check=True).stdout
    if not re.search(r'\bv?3\.1\.\d+', version):
        raise ValueError('Installed AWG tools are not version 3.1')
    conf = subprocess.run([AWG,'showconf',interface],capture_output=True,text=True,timeout=5,check=True).stdout
    # These fields are read back from the running implementation, not guessed
    # from a package filename. The actual peer handshake is verified separately.
    values = {}
    for line in conf.split('[Peer]', 1)[0].splitlines():
        if '=' in line:
            key, value = line.split('=',1)
            values[key.strip()] = value.strip()
    key = _key(values.get('HeaderProtectionKey'))
    if any(int(values.get(field, 0)) < 12 for field in ('S1','S2','S3','S4')):
        raise ValueError('Running AWG interface lacks 3.1 Header Protection')
    return interface, hashlib.sha256(base64.b64decode(key)).hexdigest()


def _write(peers):
    PEERS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=PEERS.parent, prefix='.awg-peers-')
    try:
        with os.fdopen(fd,'w') as stream:
            os.fchmod(stream.fileno(),0o600)
            json.dump(peers,stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name,PEERS)
    finally:
        Path(name).unlink(missing_ok=True)


def _remove(interface, peer):
    subprocess.run([AWG,'set',interface,'peer',_key(peer),'remove'],capture_output=True,timeout=5,check=True)


def sync_entitlements(clients):
    if not PEERS.exists():
        return
    from node_control import active
    owners = {client['uuid'] for client in active(clients)}
    peers = _read(PEERS)
    # Revocation does not depend on protocol/firewall attestation still being
    # fresh. A stale node must never prevent removing expired credentials.
    interface = _read(NODE)['interface']
    if not re.fullmatch(r'awg-tea[A-Za-z0-9_-]{0,8}',interface):
        raise ValueError('Invalid dedicated AWG interface')
    retained = []
    for peer in peers:
        if peer['owner_uuid'] not in owners or not _fresh(peer['expires_at']) or peer.get('revoked'):
            _remove(interface,peer['public_key'])
        else:
            retained.append(peer)
    _write(retained)


def dispatch(request):
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    if set(request) - {'action','peer','public_key'} or request.get('action') not in ('install','revoke','expire'):
        raise ValueError('Unsupported AWG peer operation')
    peers = _read(PEERS) if PEERS.exists() else []
    if request['action'] == 'expire':
        sync_entitlements(_read(Path('/etc/teavpn/clients.json')))
        return {'expired': True}
    if request['action'] == 'revoke':
        interface = _read(NODE)['interface']
        if not re.fullmatch(r'awg-tea[A-Za-z0-9_-]{0,8}',interface):
            raise ValueError('Invalid dedicated AWG interface')
        public_key = _key(request['public_key'])
        if any(peer['public_key'] == public_key for peer in peers):
            _remove(interface,public_key)
            _write([peer for peer in peers if peer['public_key'] != public_key])
        return {'revoked': True}
    peer = request['peer']
    if set(peer) - {'server_id','protocol','route_id','peer_public_key','peer_preshared_key','allowed_ips',
                    'expires_at','owner_uuid','required_runtime','requirements','header_key_digest','config_digest','profile_id'}:
        raise ValueError('Unknown AWG peer field')
    for key in ('route_id','owner_uuid'):
        UUID(peer[key])
    if peer.get('protocol') != 'amneziawg_3_1' or not _fresh(peer['expires_at']):
        raise ValueError('Only unexpired AWG 3.1 peers are supported')
    from node_control import active
    if peer['owner_uuid'] not in {client['uuid'] for client in active(_read(Path('/etc/teavpn/clients.json')))}:
        raise ValueError('AWG peer owner is not entitled')
    interface, key_digest = runtime()
    if peer.get('header_key_digest') != key_digest:
        raise ValueError('Running AWG interface does not match prepared parameters')
    public_key, preshared = _key(peer['peer_public_key']), _key(peer['peer_preshared_key'])
    import ipaddress
    allowed = [str(ipaddress.ip_network(value, strict=True)) for value in peer['allowed_ips']]
    if not allowed or any(ipaddress.ip_network(value).prefixlen != ipaddress.ip_network(value).max_prefixlen for value in allowed):
        raise ValueError('Only explicit host peer allocations are permitted')
    if any(item['public_key'] == public_key or set(item['allowed_ips']) & set(allowed) for item in peers):
        raise ValueError('Peer or address allocation already exists')
    installed = subprocess.run([AWG,'show',interface,'peers'],capture_output=True,text=True,timeout=5,check=True).stdout.split()
    if public_key in installed:
        raise ValueError('Refusing to replace an existing unmanaged peer')
    allocations = subprocess.run([AWG,'show',interface,'allowed-ips'],capture_output=True,text=True,timeout=5,check=True).stdout
    for line in allocations.splitlines():
        parts = line.split(None,1)
        if len(parts) != 2 or parts[1].strip()=='(none)':
            continue
        for value in re.split(r'[,\s]+',parts[1].strip()):
            network = ipaddress.ip_network(value,strict=False)
            if any(network.version == ipaddress.ip_network(candidate).version and network.overlaps(ipaddress.ip_network(candidate)) for candidate in allowed):
                raise ValueError('Peer address conflicts with an existing kernel allocation')
    metadata = {'public_key':public_key,'allowed_ips':allowed,'owner_uuid':peer['owner_uuid'],
                'route_id':peer['route_id'],'profile_id':peer['profile_id'],'config_digest':peer['config_digest'],
                'expires_at':peer['expires_at']}
    # A pipe supplies the PSK without argv/environment/plaintext persistent state.
    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd,(preshared+'\n').encode())
        os.close(write_fd)
        write_fd = None
        # Track public metadata first. A process crash after kernel installation
        # must not leave a peer that the expiry timer does not know about.
        _write(peers + [metadata])
        try:
            subprocess.run([AWG,'set',interface,'peer',public_key,'preshared-key',f'/proc/self/fd/{read_fd}',
                            'allowed-ips',','.join(allowed)],pass_fds=(read_fd,),capture_output=True,timeout=5,check=True)
        except Exception:
            try:
                _remove(interface,public_key)
                _write(peers)
            except Exception:
                # Retain the tracked peer for a later revocation retry.
                pass
            raise
    finally:
        os.close(read_fd)
        if write_fd is not None:
            os.close(write_fd)
    return {'installed':True,'protocol_version':'3.1','vpn_handshake_verified':False}


if __name__ == '__main__':
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError('AWG request too large')
        with open('/run/lock/teavpn-node.lock','w') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            print(json.dumps(dispatch(json.loads(raw))))
    except Exception as exc:
        print(json.dumps({'ready':False,'error':type(exc).__name__}))
        raise SystemExit(1)
