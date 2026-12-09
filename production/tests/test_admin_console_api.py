import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import dependencies
from routes.admin_console import router
from routes.admin import router as legacy_router
from routes.xray import router as profiles_router
from services.admin_console import models, operations as ops
from admin_console_fixtures import console_db, OWNER, NOW, key, headers


@pytest.fixture
def client(console_db):
    app = FastAPI()
    app.include_router(router, prefix='/api')
    app.include_router(legacy_router, prefix='/api')
    app.include_router(profiles_router, prefix='/api')
    return TestClient(app)


@pytest.mark.parametrize('path', ['/me', '/overview', '/customers', '/subscriptions', '/finance', '/orders',
    '/events', '/tickets', '/stock', '/staff', '/catalog', '/partners', '/reports', '/routers', '/notifications', '/notification-settings'])
def test_all_console_reads_require_authentication(client, path):
    response = client.get('/api/admin/console' + path)
    assert response.status_code == 401
    assert response.headers['cache-control'] == 'no-store'


@pytest.mark.parametrize('role,path,status', [('superadmin', '/finance', 200), ('finance', '/finance', 200),
    ('support', '/finance', 403), ('sales', '/finance', 403), ('viewer', '/finance', 403),
    ('support', '/staff', 403), ('finance', '/staff', 403), ('viewer', '/subscriptions', 200),
    ('sales', '/customers', 200), ('support', '/catalog', 403)])
def test_roles_are_enforced_by_api_not_just_navigation(client, role, path, status):
    response = client.get('/api/admin/console' + path, headers=headers(role))
    assert response.status_code == status, response.text


def test_sales_sees_only_own_customers_and_grants(client):
    response = client.get('/api/admin/console/customers', headers=headers('sales'))
    assert [c['id'] for c in response.json()['items']] == ['customer']
    assert client.get('/api/admin/console/customers/other', headers=headers('sales')).status_code == 404


def test_customer_read_never_contains_passwords_or_vpn_secrets(client, console_db):
    console_db.raw.users.update_one({'id': 'customer'}, {'$set': {'password_hash': 'secret-password-hash', 'oauth_secret': 'secret-provider'}})
    response = client.get('/api/admin/console/customers/customer', headers=headers())
    assert response.status_code == 200, response.text
    assert 'secret-password' not in response.text and 'secret-provider' not in response.text


def test_validation_does_not_echo_password_or_input(client):
    response = client.post('/api/admin/console/staff', headers=headers(), json={
        'username': 'bad', 'role': 'superadmin', 'password': 'secret', 'reason': 'Создание сотрудника'})
    assert response.status_code == 422
    assert 'secret' not in response.text and 'input' not in response.text


def test_mutations_require_reason_and_request_id(client):
    response = client.post('/api/admin/console/customers', headers=headers(), json={
        'name': 'Новый клиент', 'email': 'new@example.test', 'password': 'safe-fixture-password'})
    assert response.status_code == 422
    response = client.post('/api/admin/console/customers', headers={'Authorization': headers()['Authorization']}, json={
        'name': 'Новый клиент', 'email': 'new@example.test', 'password': 'safe-fixture-password', 'reason': 'Ручная регистрация'})
    assert response.status_code == 422


def test_create_and_read_subscription_with_actual_route(client):
    response = client.post('/api/admin/console/subscriptions', headers=headers(), json={
        'user_id': 'customer', 'name': 'Тест', 'days': 30, 'devices': 2, 'basis': 'test', 'reason': 'Проверка доступа'})
    assert response.status_code == 202, response.text
    group = client.get('/api/admin/console/subscriptions/' + response.json()['id'], headers=headers())
    assert group.status_code == 200 and group.json()['devices'] == 2
    assert group.json()['status'] == 'provisioning'
    assert 'sub_token' not in group.text


def test_support_cannot_bypass_permissions_through_legacy_routes(client):
    assert client.get('/api/admin/stats', headers=headers('support')).status_code == 403
    assert client.post('/api/admin/plans', headers=headers('support'), json={}).status_code == 403
    assert client.get('/api/admin/users', headers=headers('support')).status_code == 200
    assert client.get('/api/admin/stats', headers=headers('sales')).status_code == 403


def test_role_revoke_is_immediate_and_new_login_version_is_accepted(client, console_db):
    old_headers = headers('support')
    console_db.raw.admins.update_one({'id': 'support'}, {'$set': {'session_version': 1}})
    assert client.get('/api/admin/console/me', headers=old_headers).status_code == 401
    current = dependencies.create_jwt_token('support', 'support', admin_version=1)
    assert client.get('/api/admin/console/me', headers={'Authorization': 'Bearer ' + current}).status_code == 200
    console_db.raw.admins.update_one({'id': 'support'}, {'$set': {'status': 'disabled'}})
    assert client.get('/api/admin/console/me', headers={'Authorization': 'Bearer ' + current}).status_code == 401


@pytest.mark.asyncio
async def test_staff_password_change_revokes_sessions_and_is_not_in_audit(console_db):
    result = await ops.update_staff(console_db, OWNER, 'support', models.StaffUpdate(password='safe-new-test-password', reason='Смена пароля'), key())
    assert result['sessions_revoked']
    assert console_db.raw.admins.find_one({'id': 'support'})['session_version'] == 1
    audit = str(list(console_db.raw.admin_audit.find()))
    assert 'safe-new-test-password' not in audit and 'password_hash' not in audit


@pytest.mark.asyncio
async def test_owner_cannot_disable_self(console_db):
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        await ops.update_staff(console_db, OWNER, 'owner', models.StaffUpdate(status='disabled', reason='Отключение'), key())
    assert console_db.raw.admins.find_one({'id': 'owner'})['status'] == 'active'


def test_viewer_and_sales_cannot_write_subscriptions(client):
    for role in ('viewer', 'finance', 'sales'):
        response = client.post('/api/admin/console/subscriptions/missing/change', headers=headers(role), json={'action': 'disable', 'reason': 'Проверка прав'})
        assert response.status_code == 403
