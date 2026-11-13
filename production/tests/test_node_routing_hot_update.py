"""Fallback rule churn must preserve live tunnels and fail closed on RPC errors."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
import node_control as node
from harden_xray import prepare_routing_api, PRIVATE_TARGETS


def configuration(domains=('full:example.com',)):
    base = {'api': {'tag': 'api', 'services': ['StatsService']},
            'inbounds': [{'tag': 'api-in', 'listen': '127.0.0.1', 'port': 10085,
                          'protocol': 'dokodemo-door', 'settings': {'address': '127.0.0.1'}},
                         {'tag': 'vpn', 'protocol': 'vless', 'settings': {'clients': [
                             {'id': '005b4b35-78db-4e0d-9e57-494275b1c328', 'email': 'owner_NL'}]}}],
            'outbounds': [{'tag': 'direct', 'protocol': 'freedom'},
                          {'tag': 'block', 'protocol': 'blackhole'},
                          {'tag': 'tea-exit-nl-0', 'protocol': 'freedom'}],
            'routing': {'domainStrategy': 'IPOnDemand',
                        'balancers': [{'tag': 'tea-country-nl', 'selector': ['tea-exit-nl-0']}],
                        'rules': [
                            {'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'},
                            {'type': 'field', 'ip': PRIVATE_TARGETS, 'outboundTag': 'block'},
                        ]}}
    if domains:
        base['routing']['rules'].append({'type': 'field', 'inboundTag': ['vpn'],
                                        'user': ['owner_NL'], 'domain': list(domains), 'outboundTag': 'direct'})
    base['routing']['rules'] += [
        {'type': 'field', 'inboundTag': ['vpn'], 'user': ['owner_NL'], 'balancerTag': 'tea-country-nl'},
        {'type': 'field', 'inboundTag': ['vpn'], 'outboundTag': 'block'}]
    return prepare_routing_api(base)


def fixture_files(tmp_path, monkeypatch):
    current = configuration()
    updated = configuration(('full:another.example', 'full:example.com'))
    config = tmp_path / 'config.json'
    config.write_text(json.dumps(current))
    monkeypatch.setattr(node, 'CONFIG', config)
    monkeypatch.setattr(node, 'ROUTING_PENDING', tmp_path / 'pending.json')
    monkeypatch.setattr(node, 'XRAY_BACKUPS', tmp_path / 'backups')
    monkeypatch.setattr(node, 'MANIFEST', tmp_path / 'clients.json')
    monkeypatch.setattr(node, 'RELAY_ROLE', tmp_path / 'role.json')
    monkeypatch.setattr(node, 'sync_hysteria', lambda _: None)
    candidate = tmp_path / 'candidate.json'
    candidate.write_text(json.dumps(updated))
    rollback = tmp_path / 'rollback.json'
    rollback.write_text(json.dumps(current))
    return current, updated, candidate, rollback


def mock_runtime(monkeypatch, current, failure=None):
    runtime = {'config': deepcopy(current), 'calls': [], 'updates': 0, 'pid': 1234}

    def run(args, **kwargs):
        runtime['calls'].append(args)
        if args[:2] == ['systemctl', 'restart']:
            runtime['pid'] += 1
            runtime['config'] = json.loads(node.CONFIG.read_text())
        if len(args) > 2 and args[1:3] == ['api', 'lsrules']:
            rules = [{'ruleTag': rule['ruleTag'], 'tag': rule.get('outboundTag', '')}
                     for rule in runtime['config']['routing']['rules']]
            return SimpleNamespace(returncode=0, stdout=json.dumps({'rules': rules}))
        if len(args) > 2 and args[1:3] == ['api', 'adrules']:
            runtime['updates'] += 1
            runtime['config'] = json.loads(Path(args[-1]).read_text())
            # Model an ambiguous timeout after Xray already mutated runtime.
            if failure == 'timeout' and runtime['updates'] == 1:
                raise subprocess.TimeoutExpired(args, 8)
            if failure == 'rollback' and runtime['updates'] <= 2:
                raise subprocess.CalledProcessError(1, args)
            if failure == 'mismatch' and runtime['updates'] == 1:
                runtime['config']['routing']['rules'].pop()
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    monkeypatch.setattr(node.subprocess, 'run', run)
    return runtime


def test_prepare_is_idempotent_preserves_identities_and_blocks_default():
    value = configuration()
    assert value['outbounds'][0] == {'tag': 'block', 'protocol': 'blackhole'}
    assert value['api']['services'] == ['StatsService', 'RoutingService']
    assert prepare_routing_api(value) == value
    assert value['inbounds'][1]['settings']['clients'][0]['email'] == 'owner_NL'
    remote = deepcopy(value)
    remote['inbounds'][0]['listen'] = '0.0.0.0'
    remote['api']['services'] = ['StatsService']
    assert 'RoutingService' not in prepare_routing_api(remote)['api']['services']


@pytest.mark.parametrize('domains', [(), ('full:new.example',), ('full:new.example', 'full:example.com')])
def test_only_fallback_domain_add_remove_replace_is_hot_eligible(domains):
    assert node.routing_hot_eligible(configuration(), configuration(domains))


@pytest.mark.parametrize('mutation', [
    lambda c: c['outbounds'].reverse(),
    lambda c: c['api']['services'].remove('RoutingService'),
    lambda c: c['routing'].__setitem__('domainStrategy', 'AsIs'),
    lambda c: c['routing']['balancers'][0].__setitem__('selector', ['direct']),
    lambda c: c['inbounds'][1]['settings']['clients'][0].__setitem__('id', 'changed'),
    lambda c: c['routing']['rules'].pop(0),
    lambda c: c['routing']['rules'].pop(1),
    lambda c: c['routing']['rules'].pop(),
    lambda c: c['routing']['rules'].insert(1, c['routing']['rules'].pop(2)),
    lambda c: c['routing']['rules'][2].__setitem__('domain', ['domain:example.com']),
    lambda c: c['routing']['rules'][2].__setitem__('user', ['someone_else']),
    lambda c: c['routing']['rules'][2].__setitem__('ruleTag', c['routing']['rules'][0]['ruleTag']),
])
def test_security_identity_and_runtime_options_cannot_use_hot_path(mutation):
    current, updated = configuration(), configuration(('full:new.example',))
    mutation(updated)
    assert not node.routing_hot_eligible(current, updated)


def test_sync_hot_update_keeps_pid_and_disk_runtime_consistent(tmp_path, monkeypatch):
    current, updated, _, _ = fixture_files(tmp_path, monkeypatch)
    runtime = mock_runtime(monkeypatch, current)
    monkeypatch.setattr(node, 'candidate', lambda old, clients: deepcopy(updated))
    result = node.sync([])
    assert result == {'ready': True, 'changed': True, 'routing_update': 'hot', 'clients': 0}
    assert runtime['pid'] == 1234
    assert json.loads(node.CONFIG.read_text()) == runtime['config'] == updated
    assert not node.ROUTING_PENDING.exists()
    assert node.CONFIG.stat().st_mode & 0o777 == 0o600
    assert not any(args[:2] == ['systemctl', 'restart'] for args in runtime['calls'])
    assert all('--append' not in args for args in runtime['calls'])


@pytest.mark.parametrize('failure', ['timeout', 'mismatch'])
def test_partial_or_ambiguous_rpc_rolls_back_without_restart(tmp_path, monkeypatch, failure):
    current, updated, candidate, rollback = fixture_files(tmp_path, monkeypatch)
    runtime = mock_runtime(monkeypatch, current, failure)
    result = node.hot_update_routing(current, updated, candidate, rollback)
    assert result['ready'] is False and result['routing_update'] == 'rolled_back'
    assert result['emergency_restart'] is False
    assert runtime['updates'] == 2 and runtime['pid'] == 1234
    assert runtime['config'] == json.loads(node.CONFIG.read_text()) == current
    assert not node.ROUTING_PENDING.exists()


def test_failed_rollback_performs_one_explicit_emergency_restart(tmp_path, monkeypatch):
    current, updated, candidate, rollback = fixture_files(tmp_path, monkeypatch)
    runtime = mock_runtime(monkeypatch, current, 'rollback')
    result = node.hot_update_routing(current, updated, candidate, rollback)
    assert result['ready'] is False and result['emergency_restart'] is True
    assert runtime['config'] == json.loads(node.CONFIG.read_text()) == current
    assert runtime['pid'] == 1235


def test_runtime_mismatch_before_mutation_does_not_restart_or_change_disk(tmp_path, monkeypatch):
    current, updated, candidate, rollback = fixture_files(tmp_path, monkeypatch)
    runtime = mock_runtime(monkeypatch, current)
    runtime['config']['routing']['rules'].pop()
    result = node.hot_update_routing(current, updated, candidate, rollback)
    assert result['routing_update'] == 'unavailable' and result['ready'] is False
    assert runtime['updates'] == 0 and runtime['pid'] == 1234
    assert json.loads(node.CONFIG.read_text()) == current
    assert not node.ROUTING_PENDING.exists()


def test_crash_journal_recovers_before_a_later_sync(tmp_path, monkeypatch):
    current, updated, _, _ = fixture_files(tmp_path, monkeypatch)
    runtime = mock_runtime(monkeypatch, updated)
    node.atomic_json(node.ROUTING_PENDING, {'previous': current})
    node.CONFIG.write_text(json.dumps(updated))
    result = node.sync([])
    assert result['ready'] is False and result['routing_update'] == 'recovered'
    assert not result['emergency_restart']
    assert runtime['config'] == json.loads(node.CONFIG.read_text()) == current
    assert not node.ROUTING_PENDING.exists()


def test_failed_disk_commit_rolls_back_runtime(tmp_path, monkeypatch):
    current, updated, candidate, rollback = fixture_files(tmp_path, monkeypatch)
    runtime = mock_runtime(monkeypatch, current)
    replace = node.os.replace

    def fail_commit(source, target):
        if str(source) == str(candidate):
            raise OSError('Synthetic interrupted commit')
        return replace(source, target)

    monkeypatch.setattr(node.os, 'replace', fail_commit)
    result = node.hot_update_routing(current, updated, candidate, rollback)
    assert result['routing_update'] == 'rolled_back'
    assert runtime['config'] == json.loads(node.CONFIG.read_text()) == current
    assert runtime['pid'] == 1234


def test_initial_enable_uses_one_restart_before_hot_updates(tmp_path, monkeypatch):
    current, updated, _, _ = fixture_files(tmp_path, monkeypatch)
    current['api']['services'] = ['StatsService']
    current['outbounds'] = list(reversed(current['outbounds']))
    node.CONFIG.write_text(json.dumps(current))
    runtime = mock_runtime(monkeypatch, current)
    monkeypatch.setattr(node, 'candidate', lambda old, clients: deepcopy(updated))
    result = node.sync([])
    assert result['ready'] and result['changed']
    assert runtime['pid'] == 1235 and runtime['updates'] == 0
    assert runtime['config'] == updated


def test_emergency_failure_cannot_create_a_restart_loop(tmp_path, monkeypatch):
    current, updated, candidate, rollback = fixture_files(tmp_path, monkeypatch)
    runtime = mock_runtime(monkeypatch, current, 'rollback')
    run = node.subprocess.run

    def broken_after_restart(args, **kwargs):
        if args[1:3] == ['api', 'lsrules'] and runtime['pid'] > 1234:
            raise subprocess.CalledProcessError(1, args)
        if args[1:3] == ['api', 'adrules'] and runtime['pid'] > 1234:
            raise subprocess.CalledProcessError(1, args)
        return run(args, **kwargs)

    monkeypatch.setattr(node.subprocess, 'run', broken_after_restart)
    with pytest.raises(subprocess.CalledProcessError):
        node.hot_update_routing(current, updated, candidate, rollback)
    assert json.loads(node.ROUTING_PENDING.read_text())['emergency_restart_attempted']
    with pytest.raises(RuntimeError, match='operator inspection'):
        node.recover_routing_update()
    assert runtime['pid'] == 1235
    assert json.loads(node.CONFIG.read_text()) == current


def test_recovered_api_clears_emergency_flag_and_unblocks_later_expiry(tmp_path, monkeypatch):
    current, _, _, _ = fixture_files(tmp_path, monkeypatch)
    runtime = mock_runtime(monkeypatch, current)
    node.atomic_json(node.ROUTING_PENDING, {'previous': current, 'emergency_restart_attempted': True})
    result = node.recover_routing_update()
    assert result['routing_update'] == 'recovered'
    assert not result['emergency_restart'] and runtime['pid'] == 1234
    assert not node.ROUTING_PENDING.exists()
