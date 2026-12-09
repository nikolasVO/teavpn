"""Mobile access retains account policy, country identities and fail-closed routing."""
import json
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from services import mobile_profiles as mobile, relay_routing as relay, subscriptions

OWNER = '005b4b35-78db-4e0d-9e57-494275b1c328'


def client(**updates):
    return {'id': 'profile-one', 'uuid': OWNER, 'user_id': 'owner-one', 'status': 'active',
            'name': 'Mobile test', 'sub_token': 'synthetic-token', 'expires_at': None,
            'traffic_used_bytes': 123, 'relay_ingress_ready': ['RU3', 'RU4'], **updates}


def manifest():
    return {'schema_version': 1, 'enabled': True, 'entries': [
        {'name': name, 'host': host, 'port': 443, 'server_name': 'teavpn.cc',
         'path': mobile.MOBILE_PATH, 'enabled': True, 'ready': True,
         'certificate_expires_at': '2099-01-01T00:00:00+00:00',
         'countries': ['NL', 'DE', 'PL']} for name, host in mobile.INGRESSES.items()]}


def base(profile=None):
    profile = profile or client()
    entries = [{'name': name, 'host': host, 'public_key': 'A' * 43, 'short_id': '1234'}
               for name, host in mobile.INGRESSES.items()]
    config = relay.build_public_template({'inbounds': [{'listen': '127.0.0.1', 'port': 10808,
        'protocol': 'socks', 'settings': {'auth': 'noauth'}}]}, entries, countries=manifest()['entries'][0]['countries'])
    return relay.provisioned_template(relay.personalize(config, OWNER), profile)


def vpn(config):
    return [row for row in config['outbounds'] if row['protocol'] == 'vless']


def test_both_transports_keep_scoped_authorization_and_never_fall_back_to_direct():
    original = base()
    result = mobile.build_mobile_config(client(), original, entries=manifest())
    assert len(vpn(result)) == 12
    assert result['outbounds'][0]['protocol'] == 'blackhole'
    assert not any(row['protocol'] == 'freedom' for row in result['outbounds'])
    assert original == base()
    for row in vpn(result):
        code = row['tag'].rsplit('-', 1)[-1].upper()
        peer = row['settings']['vnext'][0]
        assert peer['address'] in mobile.INGRESSES.values() and peer['port'] == 443
        assert peer['users'][0]['id'] == relay.scoped_uuid(OWNER, code)
        if row['tag'].startswith('mobile-'):
            assert 'flow' not in peer['users'][0]
            assert row['streamSettings']['security'] == 'tls'
            assert row['streamSettings']['tlsSettings']['serverName'] == 'teavpn.cc'
            assert row['streamSettings']['tlsSettings']['fingerprint'] == 'firefox'
            assert row['streamSettings']['xhttpSettings']['mode'] == 'packet-up'
            assert row['streamSettings']['xhttpSettings']['path'] == mobile.MOBILE_PATH
        else:
            assert peer['users'][0]['flow'] == relay.VISION
    tags = [row['tag'] for row in vpn(result)]
    balancer = result['routing']['balancers'][0]
    assert balancer['selector'] == tags == result['burstObservatory']['subjectSelector']
    assert balancer['fallbackTag'] in tags
    # Xray selectors match prefixes. Every selected prefix must name one VPN only.
    assert all(sum(row['tag'].startswith(tag) for row in result['outbounds']) == 1 for tag in tags)
    assert result['routing']['rules'][-1]['balancerTag'] == balancer['tag']
    assert all(row['outboundTag'] == 'block' for row in result['routing']['rules'] if 'ip' in row)
    assert not any('bittorrent' in row.get('protocol', []) for row in result['routing']['rules'])


def test_country_selection_never_changes_exit_country_or_authorization():
    result = mobile.build_mobile_config(client(), base(), entries=manifest(), country='DE')
    assert len(vpn(result)) == 4
    assert all(row['tag'].endswith('-de') for row in vpn(result))
    assert {row['settings']['vnext'][0]['users'][0]['id'] for row in vpn(result)} == {relay.scoped_uuid(OWNER, 'DE')}
    with pytest.raises(HTTPException) as error:
        mobile.build_mobile_config(client(), base(), entries=manifest(), country='EE')
    assert error.value.status_code == 422


def test_alternative_reality_is_published_only_after_its_per_ingress_receipt():
    receipt = manifest()
    for entry in receipt['entries']:
        entry['max_reality_ready'] = True
    original = base()
    result = mobile.build_mobile_config(client(), original, entries=receipt)
    assert len(vpn(result)) == 18
    tags = [row['tag'] for row in vpn(result)]
    assert tags == result['burstObservatory']['subjectSelector']
    assert tags == result['routing']['balancers'][0]['selector']
    assert not any(row['protocol'] == 'freedom' for row in result['outbounds'])
    assert result['outbounds'][0]['protocol'] == 'blackhole'
    alternatives = [row for row in vpn(result) if row['tag'].startswith('max-')]
    assert len(alternatives) == 6
    for row in alternatives:
        canonical = next(item for item in vpn(original)
                         if item['tag'] == row['tag'].replace('max-', 'proxy-', 1))
        assert row['settings'] == canonical['settings']
        assert row['settings']['vnext'][0]['users'][0]['flow'] == relay.VISION
        reality = row['streamSettings']['realitySettings']
        source = canonical['streamSettings']['realitySettings']
        assert reality['serverName'] == 'max.ru' and reality['fingerprint'] == 'firefox'
        assert reality['publicKey'] == source['publicKey'] and reality['shortId'] == source['shortId']
    assert all('flow' not in row['settings']['vnext'][0]['users'][0]
               for row in vpn(result) if row['tag'].startswith('mobile-'))
    assert original == base()
    receipt['entries'][0]['max_reality_ready'] = False
    partial = mobile.build_mobile_config(client(), base(), entries=receipt)
    assert len(vpn(partial)) == 15
    assert not any(row['tag'].startswith('max-ru3-') for row in vpn(partial))
    scoped = mobile.build_mobile_config(client(relay_ingress_ready=['RU4']), base(), entries=receipt, country='NL')
    assert len(vpn(scoped)) == 3
    assert all('-ru4-nl' in row['tag'] for row in vpn(scoped))


@pytest.mark.parametrize('flag', [1, 0, None, 'true', [], {}])
def test_alternative_reality_receipt_requires_a_boolean(flag):
    receipt = manifest()
    receipt['entries'][0]['max_reality_ready'] = flag
    with pytest.raises(HTTPException) as error:
        mobile.build_mobile_config(client(), base(), entries=receipt)
    assert error.value.status_code == 503


def test_profile_ack_is_required_for_each_physical_ingress():
    profile = client(relay_ingress_ready=['RU4'])
    result = mobile.build_mobile_config(profile, base(profile), entries=manifest())
    assert len(vpn(result)) == 6 and all('-ru4-' in row['tag'] for row in vpn(result))
    for ready in ([], None, 'RU3'):
        with pytest.raises(HTTPException) as error:
            mobile.build_mobile_config(client(relay_ingress_ready=ready), base(), entries=manifest())
        assert error.value.status_code == 503


def test_disabled_transport_is_not_exported_even_when_legacy_ingress_is_ready():
    receipt = manifest()
    receipt['entries'][0] = {'name': 'RU3', 'enabled': False}
    result = mobile.build_mobile_config(client(), base(), entries=receipt)
    assert len(vpn(result)) == 9
    assert not any(row['tag'].startswith('mobile-ru3-') for row in vpn(result))


@pytest.mark.parametrize('change', [
    {'ready': False}, {'host': '31.130.128.100'}, {'port': 8443},
    {'server_name': 'example.com'}, {'path': '/unprovisioned/'},
    {'certificate_expires_at': '2020-01-01T00:00:00Z'},
    {'certificate_expires_at': '2099-01-01T00:00:00'},
    {'countries': ['NL', 'EE']}, {'countries': []}, {'countries': ['NL', 'NL']},
])
def test_unattested_or_unexpected_mobile_endpoints_fail_closed(change):
    receipt = manifest()
    receipt['entries'][0].update(change)
    with pytest.raises(HTTPException) as error:
        mobile.build_mobile_config(client(), base(), entries=receipt)
    assert error.value.status_code == 503


@pytest.mark.parametrize('mutation', [
    lambda config: config['outbounds'][0]['settings']['vnext'][0].__setitem__('address', '45.129.242.244'),
    lambda config: config['outbounds'][0]['settings']['vnext'][0]['users'][0].__setitem__('id', OWNER),
])
def test_fallback_must_be_a_canonical_russian_country_route(mutation):
    config = base()
    mutation(config)
    with pytest.raises(HTTPException) as error:
        mobile.build_mobile_config(client(), config, entries=manifest())
    assert error.value.status_code == 503


def test_public_manifest_must_be_regular_root_owned_and_not_writable(tmp_path, monkeypatch):
    path = tmp_path / 'mobile.json'
    path.write_text(json.dumps(manifest()))
    path.chmod(0o644)
    fstat = mobile.os.fstat
    def owned(fd, uid=0):
        value = fstat(fd)
        return SimpleNamespace(st_mode=value.st_mode, st_uid=uid, st_size=value.st_size)
    monkeypatch.setattr(mobile.os, 'fstat', owned)
    assert len(mobile.read_entries(path)) == 2
    path.chmod(0o664)
    with pytest.raises(HTTPException):
        mobile.read_entries(path)
    path.chmod(0o644)
    monkeypatch.setattr(mobile.os, 'fstat', lambda fd: owned(fd, 1234))
    with pytest.raises(HTTPException):
        mobile.read_entries(path)
    monkeypatch.setattr(mobile.os, 'fstat', owned)
    link = tmp_path / 'alias.json'
    link.symlink_to(path)
    with pytest.raises(HTTPException):
        mobile.read_entries(link)
    path.write_text(' ' * 65537)
    with pytest.raises(HTTPException):
        mobile.read_entries(path)


@pytest.mark.parametrize('receipt', [None, {}, {'schema_version': 1, 'enabled': False, 'entries': []}])
def test_missing_or_disabled_manifest_never_falls_back_to_unpublished_mobile(tmp_path, receipt):
    path = tmp_path / 'mobile.json'
    if receipt is not None:
        path.write_text(json.dumps(receipt))
    with pytest.raises(HTTPException) as error:
        mobile.read_entries(path)
    assert error.value.status_code == 503


def database(profile, user_status='active'):
    async def find_client(query, fields):
        return profile if query.get('sub_token') == 'synthetic-token' else None
    async def find_user(query, fields):
        return {'id': 'owner-one', 'status': 'active'} if user_status == 'active' else None
    return SimpleNamespace(xray_clients=SimpleNamespace(find_one=find_client), users=SimpleNamespace(find_one=find_user))


@pytest.fixture
def subscription_setup(monkeypatch):
    from services.vpn_infrastructure import distribution
    async def unmanaged(*args, **kwargs):
        return None
    monkeypatch.setattr(distribution, 'managed_config', unmanaged)
    monkeypatch.setattr(subscriptions, 'build_config', lambda profile: base(profile))
    monkeypatch.setattr(mobile, 'read_entries', lambda: mobile.validate_manifest(manifest()))
    return distribution


@pytest.mark.asyncio
async def test_old_subscription_urls_and_mobile_share_country_choices_and_unlimited_headers(subscription_setup):
    profile = client()
    db = database(profile)
    response = await subscriptions.subscription_response(db, 'synthetic-token', 'mobile')
    choices = json.loads(response.body)
    assert [row['remarks'] for row in choices] == [
        '⚡ Автоматически', '🇳🇱 Нидерланды', '🇩🇪 Германия', '🇵🇱 Польша']
    assert [len(vpn(row)) for row in choices] == [12, 4, 4, 4]
    assert response.media_type == 'application/json'
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['profile-title'] == 'TeaVPN'
    assert response.headers['profile-web-page-url'] == 'https://teavpn.cc'
    assert 'total=' not in response.headers['subscription-userinfo']
    assert 'expire=' not in response.headers['subscription-userinfo']
    legacy = await subscriptions.subscription_response(db, 'synthetic-token', 'json')
    assert json.loads(legacy.body) == choices[0]
    links = await subscriptions.subscription_response(db, 'synthetic-token')
    assert json.loads(links.body) == choices
    happ = await subscriptions.subscription_response(db, 'synthetic-token', 'happ')
    assert json.loads(happ.body) == choices
    scoped = await subscriptions.subscription_response(db, 'synthetic-token', 'mobile', country='NL')
    selected = json.loads(scoped.body)
    assert len(selected) == 1 and selected[0]['remarks'] == '🇳🇱 Нидерланды'
    assert len(vpn(selected[0])) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize('changes', [{'status': 'disabled'}, {'expires_at': '2020-01-01T00:00:00Z'},
                                  {'traffic_limit_gb': 1, 'traffic_used_bytes': 1073741824}])
async def test_mobile_subscription_does_not_bypass_expiry_status_or_quota(subscription_setup, changes):
    with pytest.raises(HTTPException) as error:
        await subscriptions.subscription_response(database(client(**changes)), 'synthetic-token', 'mobile')
    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_mobile_subscription_rechecks_account_and_admin_route_policy(subscription_setup, monkeypatch):
    with pytest.raises(HTTPException) as error:
        await subscriptions.subscription_response(database(client(), 'disabled'), 'synthetic-token', 'mobile')
    assert error.value.status_code == 404
    async def managed(*args, **kwargs):
        return {'outbounds': []}
    monkeypatch.setattr(subscription_setup, 'managed_config', managed)
    with pytest.raises(HTTPException) as error:
        await subscriptions.subscription_response(database(client()), 'synthetic-token', 'mobile')
    assert error.value.status_code == 409


@pytest.mark.parametrize('country,label', [('LV', '🇱🇻 Латвия'), ('GB', '🇬🇧 Великобритания · Лондон'),
                                         ('FI', '🇫🇮 Финляндия · Хельсинки'), ('SG', '🇸🇬 Сингапур')])
def test_replacement_countries_keep_distinct_identities_and_happ_names(country, label):
    entries = [{'name': name, 'host': host, 'public_key': 'A'*43, 'short_id': '1234'}
               for name, host in mobile.INGRESSES.items()]
    countries = ('DE', 'LV', 'GB', 'FI', 'SG')
    template = relay.personalize(relay.build_public_template({}, entries, countries=countries), OWNER)
    receipt = manifest()
    for row in receipt['entries']:
        row['countries'] = list(countries)
        row['max_reality_ready'] = True
    result = mobile.build_happ_profiles(client(), template, entries=receipt)
    assert [row['remarks'] for row in result] == ['⚡ Автоматически', '🇩🇪 Германия', '🇱🇻 Латвия',
                                                '🇬🇧 Великобритания · Лондон', '🇫🇮 Финляндия · Хельсинки', '🇸🇬 Сингапур']
    scoped = mobile.build_mobile_config(client(), template, entries=receipt, country=country)
    assert scoped['remarks'] == label and len(vpn(scoped)) == 6
    assert {row['settings']['vnext'][0]['users'][0]['id'] for row in vpn(scoped)} == {relay.scoped_uuid(OWNER, country)}
    assert not any(row['tag'].endswith(('-nl', '-pl')) for config in result for row in vpn(config))


def test_saved_withdrawn_country_url_returns_real_replacement_routes():
    entries = [{'name': name, 'host': host, 'public_key': 'A'*43, 'short_id': '1234'}
               for name, host in mobile.INGRESSES.items()]
    template = relay.personalize(relay.build_public_template({}, entries, countries=('DE','LV','GB')), OWNER)
    receipt = manifest()
    for row in receipt['entries']:
        row['countries'] = ['DE', 'LV', 'GB']
    for country in ('NL', 'PL'):
        result = mobile.build_happ_profiles(client(), template, entries=receipt, country=country)
        assert len(result) == 1 and result[0]['remarks'] == '⚡ Автоматически'
        assert {row['tag'].rsplit('-',1)[-1] for row in vpn(result[0])} == {'de','lv','gb'}
        assert not any(row['protocol'] == 'freedom' for row in result[0]['outbounds'])
