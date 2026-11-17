"""Real browser regressions for delayed issuance and a lost POST response.

Requires the web build dependencies and a local Chrome/Chromium installation.
Every API is synthetic; no customer grants or real payment calls are made.
"""
import json
import subprocess
from urllib.parse import urlsplit, parse_qs
from pathlib import Path

import pytest

playwright = pytest.importorskip('playwright.sync_api')
WEB = Path(__file__).resolve().parents[1] / 'web'


@pytest.fixture(scope='module')
def browser():
    subprocess.run(['node', 'build-admin-profiles.mjs'], cwd=WEB, capture_output=True, check=True)
    with playwright.sync_playwright() as driver:
        try:
            value = driver.chromium.launch(channel='chrome', headless=True)
        except playwright.Error:
            value = driver.chromium.launch(headless=True)
        yield value
        value.close()


def mock_page(browser, lose_response=False, lose_reads=False):
    page = browser.new_page()
    rows, posts, keys = [], [], []
    state = {'ready': False, 'reads': 0, 'created': 0, 'deletes': 0, 'details_requests': [], 'details_error': False}
    def route(r):
        path = r.request.url.removeprefix('https://profiles.test')
        if path == '/api/auth/admin/login':
            return r.fulfill(json={'token': 'synthetic', 'admin': {'role': 'sales'}})
        if path.startswith('/api/admin/xray/clients/one-profile/diagnostics?'):
            state['details_requests'].append(path)
            if state['details_error']:
                return r.fulfill(status=503,json={'detail':'Нет связи со счётчиками'})
            query=parse_qs(urlsplit(path).query);offset=int(query['domain_offset'][0])
            total=100 if query['days']==['7'] else 1536
            return r.fulfill(json={'profile':{'name':rows[0]['name'],'ready_at':'2026-11-16T10:02:00Z'},
                'traffic':{'total_bytes':1536,'up_bytes':512,'down_bytes':1024,'period':{'total_bytes':total},
                    'days':[{'date':'2026-11-16','up_bytes':512,'down_bytes':1024,'total_bytes':1536}],
                    'nodes':[{'node':'RU3','up_bytes':512,'down_bytes':1024,'total_bytes':1536}],
                    'last_seen':'2026-11-16T10:00:00Z','last_node':'RU3','sampled_at':None,'stale':True},
                'activity':{'domains':[{'domain':'page-two.example' if offset else '<img src=x onerror=alert(1)>',
                    'hits':9,'nodes':['RU3'],'last_seen':'2026-11-16 10:00:00'}],
                    'total':51,'offset':offset,'limit':50,'retention_days':90,'updated_at':None,'ambiguous':False},
                'failures':{'events':[{'at':'2026-11-16T10:00:00Z','phase':'provisioning','code':'TimeoutError'}],
                    'total_recorded':1,'installation_attempts':2,'deletion_attempts':0,'history_truncated':False},
                'routes':[{'name':'RU3-DE','status':'unknown','checked_at':None,'latency_ms':None}],
                'generated_at':'2026-11-16T10:05:00Z'})
        if path == '/api/admin/xray/clients/one-profile' and r.request.method == 'DELETE':
            state['deletes'] += 1
            rows[0]['status'] = 'deleting'
            return r.fulfill(status=202, json={'success': True, 'id': 'one-profile', 'status': 'deleting'})
        if path == '/api/admin/xray/clients':
            if r.request.method == 'POST':
                key = r.request.headers['idempotency-key']; keys.append(key); posts.append(r.request.post_data_json)
                if not rows:
                    rows.append({'id': 'one-profile', 'name': posts[-1]['name'], 'status': 'provisioning',
                        'expires_at': '2099-01-01T00:00:00Z', 'sub_token': 'c' * 64, 'request_id': key})
                    state['created'] += 1
                if lose_response and len(posts) == 1:
                    return r.abort()
                return r.fulfill(status=202, json=rows[0])
            state['reads'] += 1
            if lose_reads and posts and len(posts) == 1:
                return r.fulfill(status=503, json={})
            if state['ready'] and rows and rows[0]['status'] == 'provisioning':
                rows[0]['status'] = 'active'
            return r.fulfill(json={'clients': rows, 'total': len(rows)})
        relative = path.removeprefix('/admin/profiles/')
        file = WEB / 'admin-profiles-build' / (relative or 'index.html')
        return r.fulfill(path=str(file)) if file.is_file() else r.fulfill(status=404)
    page.route('https://profiles.test/**', route)
    page.clock.install()
    page.goto('https://profiles.test/admin/profiles/')
    page.get_by_label('Логин', exact=True).fill('synthetic@example.org')
    page.get_by_label('Пароль', exact=True).fill('synthetic-password')
    page.get_by_role('button', name='Войти', exact=True).click()
    page.get_by_text('Пока нет выпущенных профилей.').wait_for()
    return page, rows, posts, keys, state


def test_issuance_longer_than_http_limit_updates_automatically_after_reload(browser):
    page, rows, posts, keys, state = mock_page(browser)
    try:
        page.get_by_label('Имя клиента', exact=True).fill('Slow issuance')
        page.get_by_role('button', name='Создать VPN-профиль', exact=True).click()
        page.get_by_role('heading', name='Профиль настраивается', exact=True).wait_for()
        assert page.locator('#result-link').is_visible()
        assert page.locator('#subscription').input_value().endswith('/api/sub/' + 'c' * 64)
        assert 'после завершения настройки' in page.locator('#link-status').inner_text()
        assert page.get_by_label('Ссылка подписки для Slow issuance', exact=True).input_value().endswith('/api/sub/' + 'c' * 64)
        assert page.get_by_role('button', name='Скопировать ссылку', exact=True).is_visible()
        page.reload()
        page.get_by_role('heading', name='Профиль настраивается', exact=True).wait_for()
        # The application is still waiting beyond the old 60 second deadline.
        page.clock.fast_forward(65000)
        assert page.get_by_role('heading', name='Профиль настраивается', exact=True).is_visible()
        state['ready'] = True
        page.clock.run_for(5000)
        page.get_by_role('heading', name='Доступ готов', exact=True).wait_for()
        assert page.locator('#subscription').input_value().endswith('/api/sub/' + 'c' * 64)
        assert page.locator('#link-status').inner_text() == 'Подписка готова к добавлению в Happ.'
        assert len(posts) == state['created'] == 1
        assert not page.locator('#status').evaluate("element => element.classList.contains('error')")
    finally:
        page.close()


def test_retry_after_lost_response_reuses_same_request_and_one_profile(browser):
    page, rows, posts, keys, state = mock_page(browser, lose_response=True, lose_reads=True)
    try:
        page.get_by_label('Имя клиента', exact=True).fill('Lost response')
        page.get_by_role('button', name='Создать VPN-профиль', exact=True).click()
        page.get_by_text('Ответ сервера не получен.', exact=False).wait_for()
        page.get_by_role('button', name='Повторить отправку', exact=True).click()
        page.get_by_role('heading', name='Профиль настраивается', exact=True).wait_for()
        assert len(posts) == 2 and keys[0] == keys[1]
        assert state['created'] == len(rows) == 1
        assert page.evaluate("sessionStorage.getItem('teavpn_profile_request')") is None
        state['ready'] = True
        page.clock.run_for(5000)
        page.get_by_role('heading', name='Доступ готов', exact=True).wait_for()
    finally:
        page.close()


@pytest.mark.parametrize('active', [False, True])
def test_delete_confirms_revokes_and_polls_until_row_disappears(browser, active):
    page, rows, posts, keys, state = mock_page(browser)
    try:
        state['ready'] = active
        page.get_by_label('Имя клиента', exact=True).fill('Delete probe')
        page.get_by_role('button', name='Создать VPN-профиль', exact=True).click()
        button = page.get_by_role('button', name='Удалить', exact=True)
        button.wait_for()
        def dismiss(dialog):
            dialog.dismiss()
        page.once('dialog', dismiss)
        button.click()
        assert state['deletes'] == 0 and len(rows) == 1
        page.once('dialog', lambda dialog: dialog.accept())
        button.click()
        page.get_by_text('Отзываем доступ…', exact=False).wait_for()
        assert state['deletes'] == 1
        assert page.locator('#result').is_hidden()
        assert page.get_by_role('button', name='Скопировать ссылку', exact=True).count() == 0
        assert button.is_disabled()
        page.reload()
        page.get_by_text('Отзываем доступ…', exact=False).wait_for()
        rows.clear()
        page.clock.run_for(5000)
        page.get_by_text('Пока нет выпущенных профилей.').wait_for()
        assert page.evaluate("sessionStorage.getItem('teavpn_profile_watch')") is None
    finally:
        page.close()


def test_inspector_shows_accounting_failures_and_pages_without_rendering_html(browser):
    page, rows, posts, keys, state=mock_page(browser)
    try:
        page.get_by_label('Имя клиента',exact=True).fill('Inspect customer')
        page.get_by_role('button',name='Создать VPN-профиль',exact=True).click()
        page.get_by_role('button',name='Смотреть',exact=True).click()
        page.get_by_role('heading',name='Профиль: Inspect customer',exact=True).wait_for()
        dialog=page.get_by_role('dialog')
        dialog.get_by_text('1,5 КиБ',exact=True).first.wait_for()
        assert dialog.get_by_text('Настройка доступа: Сервер не ответил вовремя',exact=True).is_visible()
        assert dialog.get_by_text('Доступ восстановлен:',exact=False).is_visible()
        assert dialog.get_by_text('Нет свежей проверки',exact=True).is_visible()
        assert dialog.get_by_text('Свежих показаний нет.',exact=False).is_visible()
        assert dialog.get_by_text('<img src=x onerror=alert(1)>',exact=True).is_visible()
        assert dialog.locator('img').count()==0
        dialog.get_by_role('button',name='Далее',exact=True).click()
        dialog.get_by_text('51–51 из 51',exact=True).wait_for()
        assert dialog.get_by_text('page-two.example',exact=True).is_visible()
        page.get_by_label('Период трафика',exact=True).select_option('7')
        dialog.get_by_text('100 Б',exact=True).wait_for()
        assert 'days=7&domain_offset=50' in state['details_requests'][-1]
        page.get_by_role('button',name='Закрыть просмотр',exact=True).click()
        assert not dialog.is_visible()
        page.get_by_role('button',name='Смотреть',exact=True).click()
        page.get_by_text('1–50 из 51',exact=True).wait_for()
        assert 'days=0&domain_offset=0' in state['details_requests'][-1]
    finally:page.close()


def test_inspector_request_failure_does_not_leave_previous_statistics(browser):
    page,rows,posts,keys,state=mock_page(browser)
    try:
        page.get_by_label('Имя клиента',exact=True).fill('Inspect failure')
        page.get_by_role('button',name='Создать VPN-профиль',exact=True).click()
        page.get_by_role('button',name='Смотреть',exact=True).click()
        page.get_by_text('1–50 из 51',exact=True).wait_for()
        state['details_error']=True
        page.get_by_role('button',name='Обновить данные',exact=True).click()
        page.get_by_text('Не удалось загрузить данные: Нет связи со счётчиками',exact=True).wait_for()
        assert page.locator('#inspector-content').inner_text()==''
        assert page.get_by_role('button',name='Обновить данные',exact=True).is_enabled()
    finally:page.close()
