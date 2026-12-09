"""Browser + actual console HTTP handlers, with a disposable Mongo-shaped DB.

No network server, real accounts, provider calls or VPN controllers are used.
"""
import json
import subprocess
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import bcrypt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from admin_console_fixtures import console_db, NOW
from routes.admin_console import router
from routes.auth import router as auth_router

playwright = pytest.importorskip('playwright.sync_api')
WEB = Path(__file__).resolve().parents[1] / 'web'
PASSWORD = 'synthetic-office-password'


@pytest.fixture(scope='module')
def browser():
    subprocess.run(['node', 'build-admin-office.mjs'], cwd=WEB, capture_output=True, check=True)
    with playwright.sync_playwright() as driver:
        try: value = driver.chromium.launch(channel='chrome', headless=True)
        except playwright.Error: value = driver.chromium.launch(headless=True)
        yield value
        value.close()


@pytest.fixture
def office(browser, console_db):
    db = console_db
    db.raw.admins.update_many({}, {'$set': {'password_hash': bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt()).decode()}})
    db.raw.router_fleet.insert_one({'id': 'router-one', 'asset_tag': 'RD23-001', 'model': 'Xiaomi AX3000T RD23', 'created_at': NOW.isoformat()})
    db.raw.router_fleet_agents.insert_one({'id': 'agent-one', 'kind': 'router', 'router_id': 'router-one', 'status': 'active',
        'token_expires_at': (NOW + timedelta(days=100)).isoformat(), 'last_seen_at': NOW.isoformat(),
        'capabilities': ['diagnostics', 'vpn_enable'], 'telemetry': {'vpn': {'enabled': True, 'connected': True, 'country': 'DE'}}})
    app = FastAPI(); app.include_router(router, prefix='/api'); app.include_router(auth_router, prefix='/api')
    client = TestClient(app)
    page = browser.new_page(viewport={'width': 1440, 'height': 1000})
    errors, server_errors, writes = [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    def route(r):
        parts = urlsplit(r.request.url)
        if parts.path.startswith('/api/'):
            if r.request.method != 'GET': writes.append((parts.path, r.request.post_data_json, r.request.headers))
            response = client.request(r.request.method, parts.path + ('?' + parts.query if parts.query else ''),
                headers={k: v for k, v in r.request.headers.items() if k.lower() in ('authorization', 'content-type', 'idempotency-key')},
                content=r.request.post_data)
            if response.status_code >= 500: server_errors.append((parts.path, response.text))
            return r.fulfill(status=response.status_code, body=response.content, headers={k: v for k, v in response.headers.items() if k.lower() in ('content-type', 'cache-control')})
        relative = parts.path.removeprefix('/admin/office/')
        target = WEB / 'admin-office-build' / (relative or 'index.html')
        return r.fulfill(path=str(target)) if target.is_file() else r.fulfill(status=404)
    page.route('https://office.test/**', route)
    page.goto('https://office.test/admin/office/')
    yield page, db, writes
    assert not errors, errors
    assert not server_errors, server_errors
    page.close(); client.close()


def sign_in(page, username='owner'):
    page.get_by_label('Логин', exact=True).fill(username)
    page.get_by_label('Пароль', exact=True).fill(PASSWORD)
    page.get_by_role('button', name='Войти', exact=True).click()
    page.get_by_role('heading', name='Сервис под контролем.').wait_for()


def save_dialog(page, reason='Проверка сценария в браузере'):
    page.get_by_label('Причина изменения', exact=False).fill(reason)
    page.get_by_role('button', name='Сохранить', exact=True).click()
    page.wait_for_function("!document.querySelector('dialog') || document.querySelector('dialog [role=alert]')")
    assert not page.locator('dialog [role=alert]').count(), page.locator('dialog [role=alert]').all_text_contents()


def test_owner_navigates_every_section_without_js_errors_and_mobile_overflow(office):
    page, db, _ = office
    sign_in(page)
    sections = ['Клиенты', 'Подписки', 'Финансы', 'Заказы и оплаты', 'Роутеры', 'Склад', 'Поддержка',
                'Журнал событий', 'Тарифы и промокоды', 'Партнёры', 'Отчёты', 'Обновления роутеров', 'Уведомления', 'Сотрудники', 'Настройки']
    for title in sections:
        page.get_by_role('navigation').get_by_role('link', name=title, exact=True).click()
        page.get_by_role('heading', name=title, level=1, exact=True).wait_for()
        page.wait_for_function("!document.querySelector('.content .loading')")
        assert not page.locator('.content [role=alert]').count(), title
    page.get_by_role('navigation').get_by_role('link', name='Обзор', exact=True).click()
    page.get_by_role('heading', name='Сервис под контролем.').wait_for()
    (WEB / 'verification').mkdir(exist_ok=True)
    page.screenshot(path=str(WEB / 'verification/admin-office-desktop.png'), full_page=True)
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    page.get_by_role('button', name='Меню', exact=True).click()
    page.get_by_role('navigation').get_by_role('link', name='Клиенты', exact=True).click()
    page.get_by_role('heading', name='Клиенты', level=1).wait_for()
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    page.screenshot(path=str(WEB / 'verification/admin-office-mobile.png'), full_page=True)


def test_customer_grant_link_reveal_and_extension_use_actual_api(office):
    page, db, _ = office
    sign_in(page)
    page.get_by_role('navigation').get_by_role('link', name='Клиенты', exact=True).click()
    page.get_by_role('button', name='Клиент', exact=True).click()
    page.get_by_role('button', name='Выдать подписку', exact=False).click()
    page.get_by_label('Название доступа', exact=False).fill('<img src=x onerror=alert(1)>')
    save_dialog(page)
    page.get_by_role('heading', name='<img src=x onerror=alert(1)>', exact=True).wait_for()
    assert not page.locator('.content img').count()
    assert db.raw.admin_grants.count_documents({}) == 1
    db.raw.xray_clients.update_many({}, {'$set': {'status': 'active'}})
    page.reload()
    page.get_by_role('button', name='Продлить', exact=True).click()
    page.get_by_label('Количество дней', exact=False).fill('7')
    save_dialog(page)
    client = db.raw.xray_clients.find_one()
    assert client['expires_at'] == (NOW + timedelta(days=37)).isoformat()
    page.get_by_role('button', name='Показать ссылки', exact=True).click()
    page.get_by_role('button', name='Сохранить', exact=True).click()
    page.get_by_role('heading', name='Ссылки доступа', exact=True).wait_for()
    assert page.get_by_label('Ссылка <img src=x onerror=alert(1)>', exact=True).input_value().endswith(client['sub_token'])
    assert db.raw.admin_audit.count_documents({'action': 'subscription.links_viewed'}) == 1


def test_manual_sale_cost_and_router_diagnostics_are_real_persisted_operations(office):
    page, db, writes = office
    sign_in(page)
    page.get_by_role('navigation').get_by_role('link', name='Финансы', exact=True).click()
    page.get_by_role('button', name='Внешняя продажа', exact=False).click()
    page.get_by_label('Сумма', exact=False).fill('450')
    page.get_by_label('Клиент *', exact=True).select_option('customer')
    page.get_by_label('Уникальный номер операции', exact=False).fill('browser-receipt')
    page.get_by_label('Дата операции с часовым поясом', exact=False).fill(NOW.isoformat())
    save_dialog(page)
    assert db.raw.admin_money.find_one({'reference': 'browser-receipt'})['amount_minor'] == 45000
    page.get_by_role('navigation').get_by_role('link', name='Роутеры', exact=True).click()
    page.get_by_role('button', name='RD23-001', exact=False).click()
    page.get_by_role('button', name='Отправить команду', exact=True).click()
    save_dialog(page)
    assert db.raw.router_fleet_jobs.count_documents({'action': 'diagnostics'}) == 1
    command = next(w for w in writes if w[0].endswith('/router-commands'))
    assert command[1]['job']['idempotency_key'] == command[2]['idempotency-key']


def test_support_navigation_hides_financial_and_staff_access(office):
    page, _, _ = office
    sign_in(page, 'support')
    nav = page.get_by_role('navigation')
    assert not nav.get_by_role('link', name='Финансы', exact=True).count()
    assert not nav.get_by_role('link', name='Сотрудники', exact=True).count()
    assert nav.get_by_role('link', name='Подписки', exact=True).count() == 1
    page.goto('https://office.test/admin/office/#/finance')
    page.get_by_text('У вас нет доступа к этому разделу.', exact=True).wait_for()
