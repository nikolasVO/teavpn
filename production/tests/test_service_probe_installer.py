"""CAS/rollback windows for the restricted-monitor installer, in owned temp files."""
import base64
import importlib.util
import os
from pathlib import Path

import pytest


@pytest.fixture
def fixture(tmp_path,monkeypatch):
    spec=importlib.util.spec_from_file_location('probe_installer',Path(__file__).resolve().parents[2]/'deploy/teavpn/install_service_probe.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.ROOT_UID=os.getuid()
    authorized=tmp_path/'authorized_keys';authorized.write_bytes(b'ssh-ed25519 ORIGINAL operator\n')
    helper=tmp_path/'connector.py';helper.write_bytes(b'original=True\n')
    module.AUTHORIZED=authorized;module.BACKUPS=tmp_path/'backups'
    module.EGRESS={str(authorized):0o600,str(helper):0o644}
    module.baseline=lambda:{'legacy_config':'unchanged','service_mainpid':123}
    # These temporary files belong to the local test user; production checks
    # actual root ownership in trusted_directory and never uses this override.
    def directory(path,created):
        if not path.exists():path.mkdir(parents=True);created.append(path)
    module.trusted_directory=directory
    line=b'from="193.106.175.36",restrict,no-agent-forwarding,no-port-forwarding,no-pty,command="/usr/local/sbin/teavpn-service-probe-connect" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAItest teavpn-monitor-fixture\n'
    bodies={str(authorized):authorized.read_bytes()+line,str(helper):b'updated=True\n'}
    request={'role':'egress','nonce':'owned-fixture-20261114','expected':module.capture('egress'),
        'files':{path:{'data_b64':base64.b64encode(body).decode()} for path,body in bodies.items()}}
    return module,request,authorized,helper


def test_stale_capture_rejects_before_backup_or_file_change(fixture):
    module,request,authorized,helper=fixture
    helper.write_bytes(b'manual_change=True\n')
    with pytest.raises(ValueError,match='compare_and_swap'):module.apply(request)
    assert helper.read_bytes()==b'manual_change=True\n'
    assert not module.BACKUPS.exists()


def test_install_retains_every_existing_key_and_never_activates_services(fixture):
    module,request,authorized,helper=fixture
    result=module.apply(request)
    assert result['installed'] and result['legacy_unchanged'] and result['unit_started'] is False
    assert authorized.read_bytes().startswith(b'ssh-ed25519 ORIGINAL operator\n')
    assert helper.read_bytes()==b'updated=True\n'
    assert (Path(result['backup'])/'before.json').is_file()


def test_replace_then_fsync_failure_restores_current_pending_target(fixture):
    module,request,authorized,helper=fixture
    original=module.atomic_bytes;failed=False
    def replace_then_fail(path,data,mode):
        nonlocal failed
        original(path,data,mode)
        if str(path) in request['files'] and not failed:
            failed=True;raise OSError('owned injected post-replace fsync failure')
    module.atomic_bytes=replace_then_fail
    with pytest.raises(OSError):module.apply(request)
    assert helper.read_bytes()==b'original=True\n'
    assert authorized.read_bytes()==b'ssh-ed25519 ORIGINAL operator\n'


def test_rollback_refuses_to_overwrite_unexpected_concurrent_writer(fixture):
    module,request,authorized,helper=fixture
    original=module.atomic_bytes;failed=False
    def conflicting_writer(path,data,mode):
        nonlocal failed
        original(path,data,mode)
        if str(path) in request['files'] and not failed:
            failed=True;Path(path).write_bytes(b'foreign_manual_change\n');raise OSError('injected conflict')
    module.atomic_bytes=conflicting_writer
    with pytest.raises(RuntimeError,match='partial_rollback'):module.apply(request)
    assert b'foreign_manual_change\n' in (authorized.read_bytes(),helper.read_bytes())


def test_key_must_have_exact_forced_command_source_and_restrictions(fixture):
    module,request,authorized,helper=fixture
    body=base64.b64decode(request['files'][str(authorized)]['data_b64'])
    request['files'][str(authorized)]['data_b64']=base64.b64encode(body.replace(b',restrict,',b',' )).decode()
    with pytest.raises(ValueError,match='dedicated_forced'):module.apply(request)
    assert not module.BACKUPS.exists()


def test_helper_update_can_preserve_identical_already_restricted_keyfile(fixture):
    module,request,authorized,helper=fixture
    new=base64.b64decode(request['files'][str(authorized)]['data_b64'])
    module.validate_authorized_key(new,new)
    with pytest.raises(ValueError):module.validate_authorized_key(b'ssh-ed25519 unscoped key\n',b'ssh-ed25519 unscoped key\n')


def test_new_public_source_directory_has_explicit_mode_with_umask_077(tmp_path):
    spec=importlib.util.spec_from_file_location('probe_installer_modes',Path(__file__).resolve().parents[2]/'deploy/teavpn/install_service_probe.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);module.ROOT_UID=os.getuid()
    created=[];old=os.umask(0o077)
    try:module.trusted_directory(tmp_path/'public-package',created)
    finally:os.umask(old)
    assert (tmp_path/'public-package').stat().st_mode&0o777==0o755
