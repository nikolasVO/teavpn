import asyncio
import datetime
import importlib.util
import json
import socket
import struct
from types import SimpleNamespace
from pathlib import Path

import pytest


def load_module(name, filename):
    path = Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn' / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


transport = load_module('wg_tcp_transport', 'wg_tcp_transport.py')
retirement = load_module('retire_cached_gateway', 'retire_cached_gateway.py')


@pytest.mark.parametrize('size', [0, transport.MAX_PACKET + 1])
def test_tcp_frame_rejects_invalid_size_without_waiting_for_body(size):
    async def check():
        reader = asyncio.StreamReader()
        reader.feed_data(struct.pack('!H', size))
        with pytest.raises(ValueError, match='Invalid packet size'):
            await asyncio.wait_for(transport.read_packet(reader), 1)
    asyncio.run(check())


class Writer:
    def __init__(self):
        self.data = []
        self.written = asyncio.Event()
        self.closed = False

    def write(self, data):
        self.data.append(data)
        self.written.set()

    async def drain(self):
        pass

    def close(self):
        self.closed = True

    async def wait_closed(self):
        pass


@pytest.mark.parametrize('oversized', [False, True])
def test_udp_packet_is_framed_or_rejected_without_silent_truncation(oversized, capsys):
    async def check():
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setblocking(False)
        udp.bind(('127.0.0.1', 0))
        reader, writer = asyncio.StreamReader(), Writer()
        task = asyncio.create_task(transport.bridge(reader, writer, udp))
        payload = b'x' * (transport.MAX_PACKET + 32 if oversized else 1420)
        try:
            sender.sendto(payload, udp.getsockname())
            if not oversized:
                await asyncio.wait_for(writer.written.wait(), 1)
                reader.feed_eof()
            await asyncio.wait_for(task, 1)
            assert writer.closed
            assert writer.data == ([] if oversized else [struct.pack('!H', len(payload)) + payload])
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            sender.close()
            udp.close()
    asyncio.run(check())
    if oversized:
        assert 'Oversized WireGuard packet' in capsys.readouterr().out


def test_cached_gateway_cleanup_preserves_other_peers_and_interface_mtu():
    config = ('[Interface]\nPrivateKey = placeholder\nMTU = 1420\n\n'
              '[Peer]\nPublicKey = old-gateway\nAllowedIPs = 10.76.0.8/32\n\n'
              '[Peer]\nPublicKey = active-hub\nAllowedIPs = 10.76.0.2/32, 10.76.0.8/32, 10.76.0.6/32\n'
              'Endpoint = 127.0.0.1:51880\n')
    changed, updates = retirement.cleaned_config(config, 'old-gateway')
    assert '10.76.0.8/32' not in changed
    assert 'MTU = 1420' in changed
    assert 'Endpoint = 127.0.0.1:51880' in changed
    assert updates == {'old-gateway': None, 'active-hub': ['10.76.0.2/32', '10.76.0.6/32']}
    assert retirement.cleaned_config(changed, 'old-gateway') == (changed, {})


def test_gateway_cleanup_refuses_key_that_also_owns_an_active_address():
    config = '[Peer]\nPublicKey = old-gateway\nAllowedIPs = 10.76.0.8/32, 10.76.0.2/32\n'
    with pytest.raises(ValueError, match='unexpected address'):
        retirement.cleaned_config(config, 'old-gateway')


def test_gateway_retirement_waits_for_exact_utc_deadline():
    config = {'not_before': '2026-11-13T12:45:00+00:00'}
    before = datetime.datetime(2026, 11, 13, 12, 44, 59, tzinfo=datetime.timezone.utc)
    assert not retirement.deadline_reached(config, before)
    assert retirement.deadline_reached(config, before + datetime.timedelta(seconds=1))


def test_gateway_expiry_reconciles_interrupted_runtime_and_transport_allowlist(tmp_path, monkeypatch):
    def path(value):
        return tmp_path / str(value).lstrip('/')

    files = {
        '/etc/teavpn/cached-gateway-retirement.json': json.dumps({
            'public_key': 'old-gateway', 'not_before': '1970-01-01T00:00:00+00:00',
            'transport_server': True,
        }),
        # The persisted config was cleaned by a prior interrupted run.
        '/etc/wireguard/teavpn-mgmt.conf': (
            '[Interface]\nMTU = 1420\n[Peer]\nPublicKey = active-hub\n'
            'AllowedIPs = 10.76.0.2/32, 10.76.0.6/32\n'),
        '/etc/hosts': '127.0.0.1 localhost\n10.76.0.8 old-gateway\n10.76.0.2 mongo-ru\n',
        '/etc/systemd/system/teavpn-overlay-transport.service': (
            '[Service]\nExecStart=/usr/bin/python3 /usr/local/lib/teavpn/wg_tcp_transport.py '
            'server --allowed-peer 193.106.175.36 --allowed-peer 201.24.50.167\n'),
    }
    for filename, text in files.items():
        target = path(filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    path('/var/lib').mkdir(parents=True)
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        output = (b'old-gateway\t10.76.0.8/32\n'
                  b'active-hub\t10.76.0.2/32 10.76.0.8/32 10.76.0.6/32\n'
                  if args[:4] == ['wg', 'show', 'teavpn-mgmt', 'allowed-ips'] else b'')
        return SimpleNamespace(returncode=0, stdout=output, stderr=b'')

    monkeypatch.setattr(retirement, 'Path', path)
    monkeypatch.setattr(retirement.os, 'geteuid', lambda: 0)
    monkeypatch.setattr(retirement.os, 'umask', lambda _: None)
    monkeypatch.setattr(retirement.subprocess, 'run', run)
    retirement.main()
    assert ['wg', 'set', 'teavpn-mgmt', 'peer', 'old-gateway', 'remove'] in calls
    assert ['wg', 'set', 'teavpn-mgmt', 'peer', 'active-hub', 'allowed-ips',
            '10.76.0.2/32,10.76.0.6/32'] in calls
    assert ['systemctl', 'restart', 'teavpn-overlay-transport'] in calls
    assert '201.24.50.167' not in path('/etc/systemd/system/teavpn-overlay-transport.service').read_text()
    assert '193.106.175.36' in path('/etc/systemd/system/teavpn-overlay-transport.service').read_text()
    assert '10.76.0.8' not in path('/etc/hosts').read_text()
    assert '10.76.0.2 mongo-ru' in path('/etc/hosts').read_text()
    assert json.loads(path('/var/lib/teavpn/cached-gateway-retired.json').read_text())['retired']
