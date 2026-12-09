"""Happ choices preserve country boundaries and a single publication snapshot."""
from copy import deepcopy

from fastapi import HTTPException
import pytest

from services import mobile_profiles as mobile, relay_routing as relay

OWNER = '1bb39fe0-9a9f-49bc-a949-383022c1c7a6'


def profile(**changes):
    return {'uuid': OWNER, 'name': 'Private account name',
            'relay_ingress_ready': ['RU3', 'RU4'], **changes}


def manifest():
    return {'schema_version': 1, 'enabled': True, 'entries': [
        {'name': name, 'host': address, 'port': 443, 'server_name': 'teavpn.cc',
         'path': mobile.MOBILE_PATH, 'countries': ['NL', 'DE', 'PL'],
         'enabled': True, 'ready': True, 'max_reality_ready': True,
         'certificate_expires_at': '2099-01-01T00:00:00Z'}
        for name, address in mobile.INGRESSES.items()]}


def base(client=None):
    client = client or profile()
    entries = [{'name': name, 'host': address, 'public_key': 'A' * 43, 'short_id': 'abcd'}
               for name, address in mobile.INGRESSES.items()]
    template = relay.build_public_template({'inbounds': []}, entries,
                                           countries=('NL', 'DE', 'PL'))
    return relay.provisioned_template(relay.personalize(template, OWNER), client)


def routes(config):
    return [outbound for outbound in config['outbounds'] if outbound['protocol'] == 'vless']


def assert_protected(config, countries):
    vpn = routes(config)
    tags = [outbound['tag'] for outbound in vpn]
    assert {tag.rsplit('-', 1)[-1].upper() for tag in tags} == set(countries)
    assert config['outbounds'][0]['protocol'] == 'blackhole'
    assert all(outbound['protocol'] != 'freedom' for outbound in config['outbounds'])
    balancer = config['routing']['balancers'][0]
    assert balancer['selector'] == tags == config['burstObservatory']['subjectSelector']
    assert balancer['fallbackTag'] in tags
    assert config['routing']['rules'][-1]['balancerTag'] == balancer['tag']
    assert all(outbound['settings']['vnext'][0]['users'][0]['id'] ==
               relay.scoped_uuid(OWNER, outbound['tag'].rsplit('-', 1)[-1].upper())
               for outbound in vpn)


def test_happ_auto_first_and_manual_country_choices_have_human_names():
    configs = mobile.build_happ_profiles(profile(), base(), entries=manifest())
    assert [item['remarks'] for item in configs] == [
        '⚡ Автоматически', '🇳🇱 Нидерланды', '🇩🇪 Германия', '🇵🇱 Польша']
    assert len(routes(configs[0])) == 18
    assert_protected(configs[0], {'NL', 'DE', 'PL'})
    for code, config in zip(('NL', 'DE', 'PL'), configs[1:]):
        assert len(routes(config)) == 6
        assert_protected(config, {code})
    assert all('Private account name' not in item['remarks'] and 'RU' not in item['remarks']
               and OWNER not in item['remarks'] for item in configs)


@pytest.mark.parametrize('code,label', [('NL', '🇳🇱 Нидерланды'), ('DE', '🇩🇪 Германия'),
                                       ('PL', '🇵🇱 Польша')])
def test_explicit_country_returns_only_that_choice(code, label):
    configs = mobile.build_happ_profiles(profile(), base(), country=code, entries=manifest())
    assert len(configs) == 1 and configs[0]['remarks'] == label
    assert len(routes(configs[0])) == 6
    assert_protected(configs[0], {code})


def test_ack_subset_cannot_reintroduce_an_unprovisioned_entry():
    client = profile(relay_ingress_ready=['RU4'])
    configs = mobile.build_happ_profiles(client, base(client), entries=manifest())
    assert len(routes(configs[0])) == 9
    assert all('-ru4-' in row['tag'] for config in configs for row in routes(config))
    assert [len(routes(config)) for config in configs[1:]] == [3, 3, 3]


def test_removed_country_does_not_reappear_from_the_publication_receipt():
    template = base()
    template['outbounds'] = [outbound for outbound in template['outbounds']
                             if not outbound.get('tag', '').endswith('-pl')]
    configs = mobile.build_happ_profiles(profile(), template, entries=manifest())
    assert [item['remarks'] for item in configs] == [
        '⚡ Автоматически', '🇳🇱 Нидерланды', '🇩🇪 Германия']
    assert_protected(configs[0], {'NL', 'DE'})
    saved_choice = mobile.build_happ_profiles(profile(), template, entries=manifest(), country='PL')
    assert [item['remarks'] for item in saved_choice] == ['⚡ Автоматически']
    assert_protected(saved_choice[0], {'NL', 'DE'})


def test_unpublished_country_has_no_manual_mobile_choice():
    receipt = manifest()
    for entry in receipt['entries']:
        entry['countries'].remove('DE')
    configs = mobile.build_happ_profiles(profile(), base(), entries=receipt)
    assert [item['remarks'] for item in configs] == [
        '⚡ Автоматически', '🇳🇱 Нидерланды', '🇵🇱 Польша']
    assert not any(row['tag'].startswith(('mobile-', 'max-')) and row['tag'].endswith('-de')
                   for row in routes(configs[0]))


def test_every_choice_uses_one_manifest_snapshot(monkeypatch):
    reads = []
    def read_once():
        reads.append(True)
        assert len(reads) == 1, 'A publication change must not split one subscription'
        return mobile.validate_manifest(manifest())
    monkeypatch.setattr(mobile, 'read_entries', read_once)
    configs = mobile.build_happ_profiles(profile(), base())
    assert len(configs) == 4 and len(reads) == 1


def test_provided_receipt_needs_no_disk_read_and_profiles_share_no_mutable_routes(monkeypatch):
    monkeypatch.setattr(mobile, 'read_entries', lambda: pytest.fail('Unexpected manifest I/O'))
    client, template, receipt = profile(), base(), manifest()
    before = deepcopy((client, template, receipt))
    configs = mobile.build_happ_profiles(client, template, entries=receipt)
    assert (client, template, receipt) == before
    country_peer = routes(configs[1])[0]['settings']['vnext'][0]
    country_peer['address'] = 'invalid.example'
    assert all(row['settings']['vnext'][0]['address'] in mobile.INGRESSES.values()
               for row in routes(configs[0]))
    assert (client, template, receipt) == before


@pytest.mark.parametrize('client,receipt', [
    (profile(relay_ingress_ready=[]), manifest()),
    (profile(), {'schema_version': 1, 'enabled': False, 'entries': []}),
])
def test_revoked_ingress_or_publication_cannot_export_a_collection(client, receipt):
    with pytest.raises(HTTPException) as error:
        mobile.build_happ_profiles(client, base(), entries=receipt)
    assert error.value.status_code == 503


def test_unsupported_country_is_rejected_before_manifest_io(monkeypatch):
    monkeypatch.setattr(mobile, 'read_entries', lambda: pytest.fail('Unexpected manifest I/O'))
    with pytest.raises(HTTPException) as error:
        mobile.build_happ_profiles(profile(), base(), country='EE')
    assert error.value.status_code == 422


def test_single_config_api_retains_object_shape_with_readable_remarks():
    assert mobile.build_mobile_config(profile(), base(), entries=manifest())['remarks'] == '⚡ Автоматически'
    config = mobile.build_mobile_config(profile(), base(), entries=manifest(), country='DE')
    assert isinstance(config, dict) and config['remarks'] == '🇩🇪 Германия'
