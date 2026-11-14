"""Check actual filesystem publication, immutable collisions and rollback gates."""
import importlib.util
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('terminal_assets', ROOT / 'deploy/teavpn/publish_terminal_assets.py')
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)


def put(root, name, value):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)
    return path


@pytest.fixture
def host(tmp_path, monkeypatch):
    old = tmp_path / 'releases/old'
    put(old, 'index.html', '<body>prior customer SPA</body>')
    put(old, 'static/js/previous.js', 'old immutable entrypoint')
    current = tmp_path / 'current'
    current.symlink_to(old)
    build = tmp_path / 'build'
    put(build, 'index.html', '<body>new customer SPA</body>')
    put(build, 'static/js/new.js', publisher.MARKER.decode())
    manifest = {'schema': 1, 'files': {name: item['sha256'] for name, item in publisher.tree(build).items()}}
    checker = Mock(return_value=6)
    monkeypatch.setattr(publisher, 'CURRENT', current)
    monkeypatch.setattr(publisher, 'RELEASES', old.parent)
    monkeypatch.setattr(publisher, 'STATE', tmp_path / 'state')
    monkeypatch.setattr(publisher, 'checks', checker)
    return old, current, build, manifest, checker


def test_publish_keeps_old_assets_and_source_and_serves_public_modes(host):
    old, current, build, manifest, checker = host
    before = publisher.tree(old)
    result = publisher.publish(build, manifest, old)
    assert result['status'] == 'active'
    assert current.resolve() != old
    assert (current / 'index.html').read_text() == (build / 'index.html').read_text()
    assert (current / 'static/js/previous.js').read_text() == 'old immutable entrypoint'
    assert publisher.tree(old) == before
    assert (current / 'static/js/new.js').stat().st_mode & 0o777 == 0o644
    assert (current / 'static/js').stat().st_mode & 0o777 == 0o755
    checker.assert_called_once_with(current.resolve())


@pytest.mark.parametrize('attack', ['tamper', 'symlink', 'immutable_collision', 'wrong_baseline'])
def test_rejects_before_pointer_change(host, attack):
    old, current, build, manifest, checker = host
    if attack == 'tamper': (build / 'index.html').write_text('changed after review')
    elif attack == 'symlink':
        (build / 'index.html').unlink()
        (build / 'index.html').symlink_to(old / 'index.html')
    elif attack == 'immutable_collision':
        put(old, 'static/js/new.js', 'different existing immutable bytes')
    expected = build if attack == 'wrong_baseline' else old
    with pytest.raises(ValueError): publisher.publish(build, manifest, expected)
    assert current.resolve() == old
    checker.assert_not_called()


def test_failed_served_checks_restore_and_verify_prior_website(host):
    old, current, build, manifest, checker = host
    checker.side_effect = [RuntimeError('new index not served'), 6]
    with pytest.raises(RuntimeError, match='not served'): publisher.publish(build, manifest, old)
    assert current.resolve() == old
    assert checker.call_count == 2
    assert checker.call_args.args == (old,)
    receipt = next(publisher.STATE.glob('*.json')).read_text()
    assert 'rolled_back' in receipt
