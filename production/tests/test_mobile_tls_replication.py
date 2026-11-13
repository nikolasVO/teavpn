"""Certificate renewal preserves mobile availability decisions and target scope."""
import base64
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
from types import SimpleNamespace

import pytest


def load(name, filename):
    source = Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn' / filename
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sender = load('mobile_tls_distribute', 'tls_distribute.py')
receiver = load('mobile_tls_receive', 'tls_receive.py')


@pytest.mark.parametrize('scope', [[], ['unknown.example'], ['teavpn.cc', 'teavpn.cc'], 'teavpn.cc', None])
def test_sender_rejects_invalid_target_subset(scope):
    with pytest.raises(ValueError):
        sender.target_domains({'domains': scope}, ['teavpn.cc', 'vpn-free.org'])


def test_target_subset_is_optional_for_existing_targets():
    domains = ['teavpn.cc', 'vpn-free.org']
    assert sender.target_domains('legacy-host', domains) == domains
    assert sender.target_domains({'address': 'legacy-host'}, domains) == domains
    assert sender.target_domains({'domains': ['teavpn.cc']}, domains) == ['teavpn.cc']


def test_sender_sends_only_target_domains_and_surfaces_manifest_warnings(tmp_path, monkeypatch, capsys):
    root = tmp_path / 'sources'
    for domain in ['teavpn.cc', 'vpn-free.org']:
        directory = root / domain
        directory.mkdir(parents=True)
        (directory / 'fullchain.pem').write_text('synthetic-' + domain)
        (directory / 'privkey.pem').write_text('synthetic-key')
    config = tmp_path / 'distribution.json'
    config.write_text(json.dumps({'domains': ['teavpn.cc', 'vpn-free.org'], 'install_local': True,
        'sources': {domain: str(root / domain) for domain in ['teavpn.cc', 'vpn-free.org']},
        'targets': ['lv-host', {'address': 'ru-host', 'identity': 'pinned-ru', 'domains': ['teavpn.cc']}]}))
    real_path = Path
    monkeypatch.setattr(sender, 'Path', lambda p: config if p == '/etc/teavpn/tls-distribution.json' else real_path(p))
    calls = []

    def run(args, **kwargs):
        calls.append((args, json.loads(kwargs['input'])))
        status = {'installed': list(calls[-1][1])}
        if args[0] != 'ssh':
            status['mobile_manifest_error'] = 'ValueError'
        return SimpleNamespace(returncode=0, stdout=json.dumps(status).encode())

    monkeypatch.setattr(sender.subprocess, 'run', run)
    sender.main()
    assert set(calls[0][1]) == set(calls[1][1]) == {'teavpn.cc', 'vpn-free.org'}
    assert set(calls[2][1]) == {'teavpn.cc'}
    assert 'HostKeyAlias=pinned-ru' in calls[2][0]
    result = json.loads(capsys.readouterr().out)
    assert not result['failed']
    assert result['warnings'] == [{'target': 'local', 'mobile_manifest_error': 'ValueError'}]


def manifest_fixture(tmp_path, monkeypatch, enabled=True, ready=True):
    manifest = tmp_path / 'mobile.json'
    value = {'schema_version': 1, 'enabled': enabled, 'entries': [
        {'name': 'RU3', 'host': '192.0.2.1', 'server_name': 'teavpn.cc',
         'enabled': enabled, 'ready': ready, 'certificate_expires_at': '2026-01-01T00:00:00Z'},
        {'name': 'other', 'server_name': 'other.example', 'enabled': False,
         'ready': False, 'certificate_expires_at': 'unchanged'}]}
    manifest.write_text(json.dumps(value))
    manifest.chmod(0o600)
    monkeypatch.setattr(receiver, 'MOBILE_MANIFEST', manifest)
    monkeypatch.setattr(receiver, 'TLS_DIR', tmp_path / 'installed')
    real_fstat = os.fstat

    def root_fstat(fd):
        info = real_fstat(fd)
        fields = {name: getattr(info, name) for name in dir(info) if name.startswith('st_')}
        return SimpleNamespace(**{**fields, 'st_uid': 0})

    monkeypatch.setattr(receiver.os, 'fstat', root_fstat)
    monkeypatch.setattr(receiver, 'command', lambda _: b'notAfter=Feb 11 12:34:56 2030 GMT\n')
    return manifest, value


@pytest.mark.parametrize('enabled,ready', [(True, True), (False, True), (True, False), (False, False)])
def test_refresh_uses_installed_cert_and_never_changes_availability_flags(tmp_path, monkeypatch, enabled, ready):
    manifest, original = manifest_fixture(tmp_path, monkeypatch, enabled, ready)
    calls = []

    def command(args):
        calls.append(args)
        return b'notAfter=Feb 11 12:34:56 2030 GMT\n'

    monkeypatch.setattr(receiver, 'command', command)
    assert receiver.refresh_mobile_manifest({'teavpn.cc'}) == 1
    updated = json.loads(manifest.read_text())
    expected = json.loads(json.dumps(original))
    expected['entries'][0]['certificate_expires_at'] = '2030-02-11T12:34:56+00:00'
    assert updated == expected
    assert manifest.stat().st_mode & 0o777 == 0o600
    assert calls[0] == ['openssl', 'x509', '-in', str(tmp_path / 'installed/teavpn.cc/fullchain.pem'), '-noout', '-enddate']
    assert receiver.refresh_mobile_manifest({'teavpn.cc'}) == 0


def test_unrelated_certificate_scope_does_not_read_or_rewrite_manifest(tmp_path, monkeypatch):
    manifest, _ = manifest_fixture(tmp_path, monkeypatch)
    previous = manifest.read_bytes()
    assert receiver.refresh_mobile_manifest({'vpn-free.org'}) == 0
    assert manifest.read_bytes() == previous


@pytest.mark.parametrize('invalid', ['syntax', 'schema', 'mode', 'owner', 'symlink'])
def test_invalid_manifest_is_left_untouched(tmp_path, monkeypatch, invalid):
    manifest, _ = manifest_fixture(tmp_path, monkeypatch)
    if invalid == 'syntax':
        manifest.write_text('{')
    elif invalid == 'schema':
        manifest.write_text(json.dumps({'schema_version': 2, 'entries': []}))
    elif invalid == 'mode':
        manifest.chmod(0o664)
    elif invalid == 'owner':
        original = receiver.os.fstat
        def not_root(fd):
            info = original(fd)
            return SimpleNamespace(**{**vars(info), 'st_uid': 1000})
        monkeypatch.setattr(receiver.os, 'fstat', not_root)
    elif invalid == 'symlink':
        target = tmp_path / 'target.json'
        manifest.rename(target)
        manifest.symlink_to(target)
    previous = manifest.read_bytes()
    with pytest.raises((ValueError, OSError)):
        receiver.refresh_mobile_manifest({'teavpn.cc'})
    assert manifest.read_bytes() == previous


def test_concurrent_disable_is_not_overwritten(tmp_path, monkeypatch):
    manifest, original = manifest_fixture(tmp_path, monkeypatch)
    original['enabled'] = False

    def command(_):
        manifest.write_text(json.dumps(original))
        return b'notAfter=Feb 11 12:34:56 2030 GMT\n'

    monkeypatch.setattr(receiver, 'command', command)
    with pytest.raises(ValueError, match='changed during'):
        receiver.refresh_mobile_manifest({'teavpn.cc'})
    assert json.loads(manifest.read_text()) == original
    assert not list(tmp_path.glob('.mobile-cert-*'))


@pytest.mark.parametrize('mode', [0o600, 0o640, 0o644, 0o444])
def test_refresh_preserves_api_readable_manifest_mode_and_group(tmp_path, monkeypatch, mode):
    manifest, _ = manifest_fixture(tmp_path, monkeypatch)
    manifest.chmod(mode)
    group = manifest.stat().st_gid
    calls = []
    real_fchown = receiver.os.fchown

    def fchown(fd, uid, gid):
        calls.append((uid, gid))
        return real_fchown(fd, uid, gid)

    monkeypatch.setattr(receiver.os, 'fchown', fchown)
    assert receiver.refresh_mobile_manifest({'teavpn.cc'}) == 1
    assert manifest.stat().st_mode & 0o777 == mode
    assert manifest.stat().st_gid == group
    assert calls == [(-1, group)]


def receiver_main_fixture(tmp_path, monkeypatch, reload_fails=False, manifest_invalid=False):
    monkeypatch.setattr(receiver, 'TLS_DIR', tmp_path / 'tls')
    lock = tmp_path / 'tls.lock'
    real_open, real_fstat = receiver.os.open, receiver.os.fstat

    def redirected_open(path, *args, **kwargs):
        return real_open(lock if str(path) == '/run/lock/teavpn-tls.lock' else path, *args, **kwargs)

    def root_fstat(fd):
        info = real_fstat(fd)
        fields = {name: getattr(info, name) for name in dir(info) if name.startswith('st_')}
        return SimpleNamespace(**{**fields, 'st_uid': 0})

    monkeypatch.setattr(receiver.os, 'open', redirected_open)
    monkeypatch.setattr(receiver.os, 'fstat', root_fstat)
    monkeypatch.setattr(receiver.os, 'umask', lambda _: None)
    monkeypatch.setattr(receiver.sys, 'argv', ['receiver', 'teavpn.cc', '--no-relay'])
    bundle = {'teavpn.cc': {name: base64.b64encode(content).decode() for name, content in [
        ('fullchain', b'synthetic-cert'), ('privkey', b'synthetic-key')]}}
    monkeypatch.setattr(receiver.sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(json.dumps(bundle).encode())))
    calls, refreshes = [], []

    def command(args):
        calls.append(args)
        if '-checkhost' in args:
            return ('Hostname ' + args[-1] + ' does match certificate').encode()
        if args[:2] == ['nginx', '-t'] and reload_fails and sum(a[:2] == ['nginx', '-t'] for a in calls) == 1:
            raise subprocess.CalledProcessError(1, args)
        return b'synthetic-public-key'

    def refresh(domains):
        refreshes.append(domains)
        if manifest_invalid:
            raise ValueError('Synthetic invalid manifest')
        return 2

    monkeypatch.setattr(receiver, 'command', command)
    monkeypatch.setattr(receiver, 'refresh_mobile_manifest', refresh)
    return calls, refreshes


def test_receiver_refreshes_only_after_validated_install_and_successful_nginx_reload(tmp_path, monkeypatch, capsys):
    calls, refreshes = receiver_main_fixture(tmp_path, monkeypatch)
    receiver.main()
    assert refreshes == [{'teavpn.cc'}]
    assert ['nginx', '-t'] in calls and ['systemctl', 'reload', 'nginx'] in calls
    status = json.loads(capsys.readouterr().out)
    assert status == {'installed': ['teavpn.cc'], 'mobile_manifest_updated': 2}
    assert (tmp_path / 'tls/teavpn.cc/privkey.pem').stat().st_mode & 0o777 == 0o600


def test_certificate_rollback_does_not_advance_mobile_manifest(tmp_path, monkeypatch):
    _, refreshes = receiver_main_fixture(tmp_path, monkeypatch, reload_fails=True)
    with pytest.raises(subprocess.CalledProcessError):
        receiver.main()
    assert refreshes == []
    assert not (tmp_path / 'tls/teavpn.cc/fullchain.pem').exists()


def test_invalid_manifest_does_not_undo_successful_certificate_delivery(tmp_path, monkeypatch, capsys):
    _, refreshes = receiver_main_fixture(tmp_path, monkeypatch, manifest_invalid=True)
    receiver.main()
    assert refreshes == [{'teavpn.cc'}]
    assert (tmp_path / 'tls/teavpn.cc/fullchain.pem').read_bytes() == b'synthetic-cert'
    status = json.loads(capsys.readouterr().out)
    assert status == {'installed': ['teavpn.cc'], 'mobile_manifest_error': 'ValueError'}
