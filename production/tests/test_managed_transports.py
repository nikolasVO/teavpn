from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from services import managed_transports as managed, mobile_profiles as mobile
from test_mobile_profiles import base, client, manifest


def legacy(config, country='DE'):
    return [row for row in config['outbounds'] if row['tag'].endswith('-'+country.lower())]


@pytest.mark.asyncio
async def test_native_pool_adds_all_attested_transports_without_changing_identity_or_country(monkeypatch):
    receipt = manifest()
    for row in receipt['entries']: row['max_reality_ready'] = True
    monkeypatch.setattr(mobile, 'read_entries', lambda: mobile.validate_manifest(receipt))
    config = base(); before = deepcopy(config)
    rows = await managed.managed_routes(SimpleNamespace(), client(), config, 'DE', legacy(config))
    assert len(rows) == 6
    assert {row['streamSettings']['network'] for row in rows} == {'tcp', 'xhttp'}
    assert all(row['tag'].endswith('-de') for row in rows)
    assert config == before
    expected = legacy(config)[0]['settings']['vnext'][0]['users'][0]['id']
    assert {row['settings']['vnext'][0]['users'][0]['id'] for row in rows} == {expected}
    assert all(row['protocol'] == 'vless' for row in rows)
    for row in rows:
        if row['streamSettings']['network'] == 'xhttp':
            xmux = row['streamSettings']['xhttpSettings']['extra']['xmux']
            assert xmux['hMaxReusableSecs'] == '300-600'
            assert xmux['cMaxReuseTimes'] == '64-128'
            assert xmux['hKeepAlivePeriod'] == 30


@pytest.mark.asyncio
async def test_missing_disabled_expired_publication_preserves_existing_pool(monkeypatch):
    def unavailable(): raise HTTPException(503, 'Not published')
    monkeypatch.setattr(mobile, 'read_entries', unavailable)
    config = base(); old = legacy(config)
    rows = await managed.managed_routes(SimpleNamespace(), client(), config, 'DE', old)
    assert rows == old and rows is not old


@pytest.mark.asyncio
async def test_strict_policy_never_gets_optional_transports(monkeypatch):
    def forbidden(*args, **kwargs): raise AssertionError('Strict profile was expanded')
    monkeypatch.setattr(managed, 'build_mobile_config', forbidden)
    config = base()
    assert await managed.managed_routes(SimpleNamespace(), client(pinned_ru_enrolled=True), config, 'DE', legacy(config)) == legacy(config)


@pytest.mark.asyncio
async def test_uninstalled_ingress_cannot_become_a_native_candidate(monkeypatch):
    monkeypatch.setattr(mobile, 'read_entries', lambda: mobile.validate_manifest(manifest()))
    profile = client(relay_ingress_ready=['RU3']); config = base(profile)
    rows = await managed.managed_routes(SimpleNamespace(), profile, config, 'DE', legacy(config))
    assert len(rows) == 2
    assert all('ru3' in row['tag'] for row in rows)


@pytest.mark.asyncio
async def test_retired_country_never_silently_imports_another_country_pool(monkeypatch):
    monkeypatch.setattr(mobile, 'read_entries', lambda: mobile.validate_manifest(manifest()))
    config = base(); old = legacy(config)
    assert await managed.managed_routes(SimpleNamespace(), client(), config, 'GB', old) == old


@pytest.mark.asyncio
async def test_recent_authenticated_canary_excludes_a_failed_transport(monkeypatch):
    monkeypatch.setattr(mobile, 'read_entries', lambda: mobile.validate_manifest(manifest()))
    class Checks:
        async def find_one(self, *args):
            return {'checked_at': datetime.now(timezone.utc).isoformat(),
                    'channels': {'mobile-ru3-de': {'up': False}, 'mobile-ru4-de': {'up': True}}}
    config = base()
    rows = await managed.managed_routes(SimpleNamespace(release_checks=Checks()), client(), config, 'DE', legacy(config))
    assert rows[0]['tag'] == 'mobile-ru4-de'
    assert not any(row['tag'] == 'mobile-ru3-de' for row in rows)
