"""DNS failover must preserve a live target and reject unsuccessful updates."""
import copy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy/teavpn'))
import dns_failover as dns


@pytest.mark.parametrize('status,body,accepted', [
    (200, b'', True),
    (200, b'Invalid key', False),
    (503, b'', False),
])
def test_ddns_requires_documented_quiet_success(monkeypatch, status, body, accepted):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, limit): return body[:limit]
    response = Response()
    response.status = status
    seen = []
    def request(url, timeout):
        seen.append(url)
        return response
    monkeypatch.setattr(dns, 'build_opener', lambda *args: SimpleNamespace(open=request))
    if accepted:
        dns.update({'teavpn.cc': 'test-only-key'}, '193.106.175.36')
    else:
        with pytest.raises(RuntimeError):
            dns.update({'teavpn.cc': 'test-only-key'}, '193.106.175.36')
    assert 'a=193.106.175.36' in seen[0] and 'auto' not in seen[0]


@pytest.fixture
def watcher(tmp_path, monkeypatch):
    config = {'enabled': True, 'records': {'teavpn.cc': 'test-only-key'},
              'primary_probe_ip': '10.76.0.2', 'primary_ip': '193.106.175.36',
              'standby_ip': '62.192.174.21'}
    state = {}
    health = {'ru-primary': True, 'lv-standby': True}
    updates = []
    clock = [10000]
    monkeypatch.setattr(dns.os, 'geteuid', lambda: 0)
    monkeypatch.setattr(dns.os, 'umask', lambda value: 0)
    monkeypatch.setattr(dns, 'open', lambda *args: (tmp_path / 'lock').open('a'), raising=False)
    monkeypatch.setattr(dns, 'private_json', lambda path, default=None:
                        copy.deepcopy(config if path == dns.CONFIG else state))
    def save(path, document):
        assert path == dns.STATE
        state.clear()
        state.update(copy.deepcopy(document))
    monkeypatch.setattr(dns, 'save', save)
    monkeypatch.setattr(dns, 'ready', lambda address, node: health[node])
    monkeypatch.setattr(dns, 'update', lambda records, address: updates.append(address))
    monkeypatch.setattr(dns.time, 'time', lambda: clock[0])
    return config, state, health, updates, clock


def test_failover_requires_three_failures_and_healthy_database_on_standby(watcher):
    config, state, health, updates, clock = watcher
    health.update({'ru-primary': False, 'lv-standby': False})
    for _ in range(3): dns.main()
    assert updates == []
    health['lv-standby'] = True
    dns.main()
    assert updates == ['62.192.174.21']
    assert state['target'] == 'standby'

    # A healthy active standby is retained during the cooldown.
    health['ru-primary'] = True
    for _ in range(3): dns.main()
    assert updates == ['62.192.174.21']
    # A failing active standby must not block recovery to a healthy primary.
    health['lv-standby'] = False
    dns.main()
    assert updates == ['62.192.174.21', '193.106.175.36']


def test_no_dns_mutations_without_explicit_enable_and_keys(watcher):
    config, state, health, updates, clock = watcher
    health['ru-primary'] = False
    config['enabled'] = False
    for _ in range(3): dns.main()
    assert updates == []
    config.update(enabled=True, records={})
    dns.main()
    assert updates == []
