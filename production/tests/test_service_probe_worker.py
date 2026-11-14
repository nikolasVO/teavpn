"""Security/result boundaries that affect real public-service diagnostic decisions."""
import importlib.util
from pathlib import Path
import socket
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'deploy/teavpn'))
from service_probe.guard import Rejected, approved_url, resolve_public
from service_probe.profiles import load_profiles
from service_probe.renderer import classification,dependency_observation


@pytest.mark.parametrize('url',[
    'http://ozon.ru/','https://ozon.ru:8443/','https://user:secret@ozon.ru/',
    'https://ozon.ru.example.com/','https://notozon.ru/','https://127.0.0.1/',
    'https://169.254.169.254/latest/meta-data/','https://[::1]/',
    'https://[::ffff:127.0.0.1]/','file:///etc/passwd','data:text/html,private',
])
def test_unapproved_schemes_ports_names_and_addresses_fail_closed(url):
    with pytest.raises(Rejected):approved_url(url,['ozon.ru'])


def answer(ip):
    return (socket.AF_INET6 if ':' in ip else socket.AF_INET,socket.SOCK_STREAM,6,'',(ip,443))


def test_all_dns_answers_validated_and_rebinding_checked_on_each_connect():
    resolver=lambda *a,**k:[answer('8.8.8.8'),answer('10.0.0.1')]
    with pytest.raises(Rejected):resolve_public('www.ozon.ru',resolver=resolver)
    assert resolve_public('www.ozon.ru',resolver=lambda *a,**k:[answer('8.8.8.8')])==['8.8.8.8']
    for value in ('127.0.0.1','169.254.169.254','100.64.0.1','::1','fd00::1','::ffff:10.0.0.1'):
        with pytest.raises(Rejected):resolve_public('www.ozon.ru',resolver=lambda *a,**k:[answer(value)])


def result(**changes):
    row={'status_code':200,'heading':'Электроника','blocking_text':'','scenario_completed':False,'profile_verified':True}
    return classification(**{**row,**changes})


def test_http_200_visible_vpn_stub_is_denial_and_footer_is_not():
    assert result(heading='Access denied',blocking_text='Your VPN is blocked')['status']=='EXPLICIT_VPN_RESTRICTION'
    assert result(scenario_completed=True,blocking_text='FAQ: отключите VPN если возникли проблемы')['status']=='AVAILABLE'
    assert result()['status']=='INCONCLUSIVE'


@pytest.mark.parametrize(('changes','status'),[
    ({'status_code':403},'ACCESS_DENIED_UNCLASSIFIED'),
    ({'heading':'Подтвердите, что вы человек'},'CAPTCHA_OR_BOT_CHALLENGE'),
    ({'status_code':429},'RATE_LIMITED'),
    ({'status_code':401},'AUTH_REQUIRED'),
    ({'scenario_completed':True,'essential_failures':1},'PARTIAL_FAILURE'),
    ({'scenario_completed':True,'security_failures':1},'PARTIAL_FAILURE'),
    ({'scenario_completed':True,'profile_verified':False},'INCONCLUSIVE'),
])
def test_classification_keeps_unproven_causes_distinct(changes,status):
    assert result(**changes)['status']==status


def test_registry_contains_all_seed_services_and_no_fabricated_verification():
    profiles=load_profiles()
    assert len(profiles)==50
    assert {key for key,row in profiles.items() if row['enabled']}=={'ozon-ru','wildberries-ru'}
    assert all(row['profile_status']=='UNVERIFIED' and not row['verification_evidence_sha256'] for row in profiles.values())


def test_dependency_metadata_has_no_paths_and_never_classifies_private_addresses():
    row=dependency_observation('CDN.Example.com.','ozon-ru')
    assert set(row)=={'domain','kind','evidence_sha256'}
    assert row['domain']=='cdn.example.com' and row['kind']=='blocked_subresource'
    assert len(row['evidence_sha256'])==64
    for host in ('127.0.0.1','169.254.169.254','8.8.8.8','metadata.internal','localhost','fixture.test'):
        assert dependency_observation(host,'ozon-ru') is None


def test_pure_backend_import_skips_api_services_umbrella():
    from service_probe.daemon import backend_module
    before={name for name in sys.modules if name=='fastapi' or name.startswith('fastapi.')}
    module=backend_module(Path(__file__).resolve().parents[1]/'api')
    assert callable(module.claim_job) and callable(module.complete_job) and callable(module.heartbeat_job)
    assert {name for name in sys.modules if name=='fastapi' or name.startswith('fastapi.')}==before
