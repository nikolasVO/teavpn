"""Regression: provider reboot must not erase replica-set member identities."""
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location('persist_hosts',
    Path(__file__).resolve().parents[2] / 'deploy/teavpn/persist_hosts.py')
hosts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hosts)
RECORDS = {'mongo-ru.teavpn.internal': '10.76.0.2',
           'mongo-ru-ingress.teavpn.internal': '127.0.0.6',
           'mongo-gb.teavpn.internal': '10.79.0.13'}


@pytest.fixture
def machine(tmp_path):
    for name, text in {
        'etc/hosts': '127.0.0.1 localhost\n::1 localhost ip6-localhost\n',
        'etc/cloud/templates/hosts.debian.tmpl':
            '## template:jinja\n127.0.1.1 {{fqdn}} {{hostname}}\n127.0.0.1 localhost\n',
        'etc/cloud/cloud.cfg.d/provider.cfg': 'manage_etc_hosts: true\n',
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


def test_cloud_init_regeneration_preserves_member_names_and_loopback_proxy(machine):
    result = hosts.reconcile(RECORDS, machine)
    assert result['ready']
    # Reproduce cloud-init rendering the provider's template on a later boot,
    # even if provider user-data overrides manage_etc_hosts back to true.
    template = (machine / 'etc/cloud/templates/hosts.debian.tmpl').read_text()
    regenerated = template.replace('{{fqdn}}', 'vm.example').replace('{{hostname}}', 'vm')
    target = machine / 'etc/hosts'
    target.write_text(regenerated)
    assert hosts.reconcile(RECORDS, machine, check=True)['ready']
    assert '127.0.0.6 mongo-ru-ingress.teavpn.internal' in regenerated
    assert 'vm.example vm' in regenerated
    assert (machine / 'etc/cloud/cloud.cfg.d/99-teavpn-hosts.cfg').read_text() == hosts.CLOUD_CONFIG


def test_preserves_unmanaged_aliases_and_removes_conflicting_duplicates():
    before = ('127.0.0.1 localhost mongo-ru.teavpn.internal # shared line\n'
              '10.0.0.99 mongo-ru.teavpn.internal\n'
              '# operator comment\n::1 localhost ip6-localhost\n')
    after = hosts.render(before, RECORDS)
    assert '127.0.0.1 localhost # shared line' in after
    assert '# operator comment' in after
    assert '::1 localhost ip6-localhost' in after
    assert '10.0.0.99' not in after
    assert after.count('mongo-ru.teavpn.internal') == 1
    assert hosts.render(after, RECORDS) == after


def test_check_is_read_only_and_repeated_apply_has_no_new_backup(machine):
    before = (machine / 'etc/hosts').read_bytes()
    assert not hosts.reconcile(RECORDS, machine, check=True)['ready']
    assert (machine / 'etc/hosts').read_bytes() == before
    result = hosts.reconcile(RECORDS, machine)
    assert Path(result['backup']).is_dir()
    assert hosts.reconcile(RECORDS, machine) == {'ready': True, 'changed_files': []}


def test_partial_write_failure_restores_every_original(machine, monkeypatch):
    before = {p: p.read_bytes() for p in (machine / 'etc').rglob('*') if p.is_file()}
    writer = hosts.atomic_write
    calls = 0

    def fail_second(path, data, info=None):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError('synthetic disk failure')
        return writer(path, data, info)

    monkeypatch.setattr(hosts, 'atomic_write', fail_second)
    with pytest.raises(OSError, match='synthetic'):
        hosts.reconcile(RECORDS, machine)
    assert {p: p.read_bytes() for p in (machine / 'etc').rglob('*') if p.is_file()} == before


def test_rejects_symlink_before_changing_any_file(machine):
    template = machine / 'etc/cloud/templates/hosts.debian.tmpl'
    template.unlink()
    template.symlink_to(machine / 'etc/hosts')
    before = (machine / 'etc/hosts').read_bytes()
    with pytest.raises(ValueError, match='regular file'):
        hosts.reconcile(RECORDS, machine)
    assert (machine / 'etc/hosts').read_bytes() == before


@pytest.mark.parametrize('name,address', [
    ('localhost', '127.0.0.1'), ('mongo-ru.teavpn.internal\nmalicious', '10.0.0.1'),
    ('mongo-ru.teavpn.internal', '8.8.8.8'),
    ('mongo-ru.teavpn.internal', '169.254.169.254'),
    ('mongo-ru.teavpn.internal', '10.0.0.1\n'),
])
def test_rejects_non_internal_or_invalid_records(name, address):
    with pytest.raises(ValueError):
        hosts.validate_records({'schema_version': 1, 'records': {name: address}})


@pytest.mark.parametrize('text', [hosts.BEGIN, hosts.END, hosts.BEGIN + '\n' + hosts.BEGIN])
def test_rejects_damaged_managed_blocks(text):
    with pytest.raises(ValueError):
        hosts.render(text, RECORDS)
