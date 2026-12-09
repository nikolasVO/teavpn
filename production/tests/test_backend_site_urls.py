"""Runtime links use the configured public site; retired nodes stay unreachable."""
from types import SimpleNamespace
from urllib.parse import urlsplit

from fastapi import HTTPException
import pytest
from starlette.requests import Request

from routes import certificates, gifts, payments, orders, admin
from routes.google_auth import browser
from services import router_devices
import telegram_bot
import vpn_provisioner
from test_mobile_account import database, profile, login


@pytest.mark.asyncio
@pytest.mark.parametrize('configured,expected', [(None, 'https://teavpn.cc'), ('https://club.example.test/', 'https://club.example.test')])
async def test_customer_links_and_bot_subscriptions_share_valid_configured_site(database, monkeypatch, configured, expected):
    if configured is None:
        monkeypatch.delenv('WEBAPP_URL', raising=False)
    else:
        monkeypatch.setenv('WEBAPP_URL', configured)
    account = await profile(database)
    access = await certificates.user_vpn_access({'sub': 'owner-a'})
    assert access[0]['subscription_url'] == expected + '/api/sub/' + account['sub_token']
    assert access[0]['config_url'] == access[0]['subscription_url'] + '/full-config'
    response = await payments.payment_callback(order='order-a')
    assert response.headers['location'] == expected + '/success/order-a'
    database.gift_certificates = SimpleNamespace(find_one=lambda *args: None)
    async def gift(*args):
        return {'status': 'paid', 'code': 'test-code', 'gift_message': 'Synthetic gift'}
    database.gift_certificates.find_one = gift
    assert (await gifts.get_gift_message('gift-a', {'sub':'owner-a'}))['claim_url'] == expected + '/gift/test-code'
    sent=[]
    async def capture(chat_id, text, **kwargs):
        sent.append(text)
    monkeypatch.setattr(telegram_bot, 'send_message', capture)
    await telegram_bot.handle_xray_new(123, '123', 'Synthetic', database)
    assert sent == ['Подписка VPN TEA: ' + expected + '/api/sub/' + account['sub_token']]


def test_retired_google_origin_is_not_trusted_by_default(monkeypatch):
    monkeypatch.delenv('GOOGLE_AUTH_ORIGINS', raising=False)
    monkeypatch.delenv('WEBAPP_URL', raising=False)
    def request(origin):
        return Request({'type':'http','headers':[(b'origin',origin.encode())],'client':('192.0.2.5',1)})
    assert browser(request('https://teavpn.cc')) == '192.0.2.5'
    assert browser(request('https://vpn-free.org')) == '192.0.2.5'
    with pytest.raises(HTTPException) as error:
        browser(request('https://vpntea.store'))
    assert error.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize('action,args', [
    (admin.admin_regenerate_cert_configs,()),
    (admin.admin_generate_certs_for_new_server,('retired-server',)),
    (admin.admin_upgrade_certs_with_fallback,()),
])
async def test_retired_admin_provisioning_fails_before_database_or_network(monkeypatch, action, args):
    monkeypatch.setattr(admin,'get_db',lambda:pytest.fail('Retired provisioning accessed the database'))
    with pytest.raises(HTTPException) as error:
        await action(*args, admin={'sub':'test-admin'})
    assert error.value.status_code == 409


def test_legacy_provisioner_has_no_contactable_servers(monkeypatch):
    monkeypatch.setattr(vpn_provisioner,'run_ssh_command',lambda *args,**kwargs:pytest.fail('Retired node contacted'))
    assert vpn_provisioner.VPN_SERVERS == {}
    assert vpn_provisioner.generate_client_certificate('KZ-1','test-client') == (False,None)
    assert vpn_provisioner.check_server_connection('DE-1')[0] is False


@pytest.mark.asyncio
async def test_new_order_rejects_active_legacy_protocol_before_payment_quote(database):
    database.plans = SimpleNamespace(find_one=None)
    async def plan(*args):
        return {'duration_days':30,'price':1,'extra_device_price':0}
    database.plans.find_one = plan
    database.servers.documents.append({'id':'retired-protocol','status':'active','protocol':'UDP'})
    with pytest.raises(HTTPException) as error:
        await orders.create_order(orders.OrderCreate(plan_id='plan-a',server_id='retired-protocol'), {'sub':'owner-a'})
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_current_mobile_config_uses_scoped_new_ingress_and_rejects_retired_country(database, monkeypatch):
    from pathlib import Path
    from services import subscriptions, mobile_account
    from services.relay_routing import scoped_uuid
    monkeypatch.setattr(subscriptions, 'TEMPLATE', Path(__file__).parents[1] / 'api/services/client_template.json')
    own = await profile(database)
    database.servers.documents = [{'id':'tea-'+country.lower(),'status':'active','country_code':country,'country':country}
                                  for country in ('KG','DE','PL')]
    _, payload = await login(database)
    for country in ('KG','DE','PL'):
        response = await mobile_account.vpn_config(database, payload, {'country':country,'profile_id':own['id']})
        target = response['config']['outbounds'][0]['settings']['vnext'][0]
        assert target['address'] in {'193.106.175.39','193.106.175.37'}
        assert target['users'][0]['id'] == scoped_uuid(own['uuid'],country)
    with pytest.raises(HTTPException) as error:
        await mobile_account.vpn_config(database,payload,{'country':'NL','profile_id':own['id']})
    assert error.value.status_code == 422
    with pytest.raises(HTTPException) as error:
        await mobile_account.vpn_config(database,payload,{'country':'EE','profile_id':own['id']})
    assert error.value.status_code == 422
