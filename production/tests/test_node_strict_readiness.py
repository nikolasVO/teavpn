"""An optional strict failure remains visible while legacy revocations continue."""
from copy import deepcopy
from pathlib import Path
from types import ModuleType
import sys

import pytest

from test_node_routing_hot_update import fixture_files, mock_runtime, node


@pytest.mark.parametrize('path', ['unchanged', 'hot', 'restart'])
@pytest.mark.parametrize('strict_ready', [False, True, None])
def test_optional_strict_readiness_survives_every_legacy_result(
        tmp_path, monkeypatch, path, strict_ready):
    current, updated, _, _ = fixture_files(tmp_path, monkeypatch)
    descriptor = tmp_path/'strict-runtime.json'
    if strict_ready is not None:
        descriptor.write_text('{}')
    monkeypatch.setattr(node, 'Path', lambda value: descriptor
        if value == '/etc/teavpn/pinned-ru-runtime.json' else Path(value))
    strict = ModuleType('pinned_ru_gateway')
    calls = []
    def sync(clients):
        # The central revocation is durable before strict reconciliation.
        assert node.MANIFEST.read_text().strip() == '[]'
        calls.append(deepcopy(clients))
        if not strict_ready:
            raise RuntimeError('Dedicated process failed shut')
        return {'ready': True}
    strict.sync = sync
    monkeypatch.setitem(sys.modules, 'pinned_ru_gateway', strict)
    if path == 'unchanged':
        updated = current
    elif path == 'restart':
        updated['outbounds'].append({'tag': 'new-block', 'protocol': 'blackhole'})
    monkeypatch.setattr(node, 'candidate', lambda old, clients: deepcopy(updated))
    runtime = mock_runtime(monkeypatch, current)

    result = node.sync([])

    # Ordinary provisioning still uses the legacy readiness/quorum. Strict
    # enrollment consumes its separate explicit receipt and cannot reuse it.
    assert result['ready'] is True
    assert result['changed'] is (path != 'unchanged')
    assert calls == ([[]] if strict_ready is not None else [])
    if strict_ready is None:
        assert 'strict_ready' not in result and 'strict_error' not in result
    else:
        assert result['strict_ready'] is strict_ready
        assert result.get('strict_error') == ('RuntimeError' if not strict_ready else None)
    restarts = [call for call in runtime['calls'] if call[:2] == ['systemctl', 'restart']]
    assert len(restarts) == (1 if path == 'restart' else 0)
