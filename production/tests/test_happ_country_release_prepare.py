"""Reviewable country-menu rollout preserves live startup and managed policies."""
import ast
import base64
import json
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
import prepare_country_menu_release as preparation


SERVER = '''from fastapi import FastAPI, Query
app = FastAPI()

@app.on_event('startup')
async def startup_event():
    # This live-only startup must not become the checkout's startup.
    await db.live_only_indexes.create_index('existing-index')

@app.get("/api/sub/{token}/full-config")
async def full_config_subscription(token: str):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'json')

@app.get("/api/sub/{token}/happ")
async def happ_config(token: str):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'json')

@app.get("/api/sub/{token}/mobile")
async def mobile_config_subscription(token: str, country: str = Query(None, pattern='^(NL|DE|PL)$')):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'mobile', country=country)
'''

# The live release has no managed-routing module. These imports/helpers are
# deliberately different from the checkout and must survive the rollout exactly.
PREFIX = '''import base64, json
from datetime import datetime, timezone
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import Response
from services.subscriptions import eligible

def build_config(client):
    return {'remarks': 'live legacy', 'outbounds': [], 'owner': client['uuid']}

def links(client, config=None):
    return ['managed-link' if config is not None else 'legacy-link']

'''
SUFFIX = '''
async def live_only_task():
    return 'Existing production behavior must remain byte-for-byte.'
'''


def source(canonical=False):
    # Independently capture the deployed response contract, not the checkout's
    # optional infrastructure code or its unrelated source-level changes.
    function = '''async def subscription_response(db,token,format='links',country=None):
    if not token or len(token)>256: raise HTTPException(404,'Invalid subscription')
    client=await db.xray_clients.find_one({'sub_token':token},{'_id':0})
    if not eligible(client): raise HTTPException(404,'Subscription unavailable')
    if client.get('user_id') and not await db.users.find_one({'id':client['user_id'],'status':'active'},{'_id':0,'id':1}):raise HTTPException(404,'Subscription unavailable')
'''
    if canonical:
        function += '''    from services.vpn_infrastructure.distribution import managed_config
    managed = await managed_config(db, client, country=None if format=='mobile' else country, config_format='awg' if format=='awg' else 'xray')
'''
    function += '''    info=f"upload={int(client.get('traffic_up_bytes',0))}; download={int(client.get('traffic_down_bytes',0))}"
    if client.get('traffic_limit_gb'): info+=f"; total={int(float(client['traffic_limit_gb'])*1073741824)}"
    if client.get('expires_at'):info+=f"; expire={int(datetime.fromisoformat(client['expires_at'].replace('Z','+00:00')).timestamp())}"
    headers={'cache-control':'no-store','subscription-userinfo':info,'profile-update-interval':'1','profile-title':'VPN TEA'}
    if format=='mobile':
'''
    if canonical:
        function += '''        # An opt-in transport must not bypass administrator-owned route assignments.
        if managed is not None:
            raise HTTPException(409, 'Mobile transports are unavailable for this routing policy')
'''
    else:
        function += '''        from pathlib import Path
        # Some deployed releases predate managed route assignments entirely.
        if (Path(__file__).parent / 'vpn_infrastructure' / 'distribution.py').exists():
            from services.vpn_infrastructure.distribution import managed_config
            managed = await managed_config(db, client, country=None, config_format='xray')
            if managed is not None:
                raise HTTPException(409, 'Mobile transports are unavailable for this routing policy')
'''
    function += '''        from services.mobile_profiles import build_mobile_config
        config = build_mobile_config(client, build_config(client), country=country)
        headers['profile-title'] = 'TeaVPN Mobile'
        return Response(json.dumps(config,ensure_ascii=False),media_type='application/json',headers=headers)
'''
    if canonical:
        function += '''    if format=='awg':
        headers['content-disposition']='attachment; filename=teavpn.conf'
        return Response(managed,media_type='text/plain',headers=headers)
    if format=='json':return Response(json.dumps(managed if managed is not None else build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)
    return Response(base64.b64encode('\\n'.join(links(client,managed)).encode()).decode(),media_type='text/plain',headers=headers)
'''
    else:
        function += '''    if format=='json':return Response(json.dumps(build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)
    return Response(base64.b64encode('\\n'.join(links(client)).encode()).decode(),media_type='text/plain',headers=headers)
'''
    return PREFIX + function + SUFFIX


def functions(text):
    return {node.name: ast.dump(node, include_attributes=False) for node in ast.parse(text).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def namespace(text, path):
    result = {'__file__': str(path)}
    exec(compile(text, str(path), 'exec'), result)
    return result


def database(client=None, owner=True):
    if client is None:
        client = {'uuid': 'synthetic-owner', 'user_id': 'owner', 'status': 'active',
                  'traffic_up_bytes': 10, 'traffic_down_bytes': 20}
    async def find_profile(*args):
        return client
    async def find_user(*args):
        return {'id': 'owner'} if owner else None
    return SimpleNamespace(xray_clients=SimpleNamespace(find_one=find_profile),
                           users=SimpleNamespace(find_one=find_user))


@pytest.fixture
def renderers(monkeypatch):
    from services import mobile_profiles
    calls = []
    def single(client, base, country=None):
        calls.append(('single', country, client['uuid']))
        return {'remarks': country or 'Автоматически', 'routes': 6 if country else 18}
    def menu(client, base, country=None):
        calls.append(('menu', country, client['uuid']))
        return [{'remarks': title} for title in ('⚡ Автоматически', '🇳🇱 Нидерланды', '🇩🇪 Германия', '🇵🇱 Польша')]
    monkeypatch.setattr(mobile_profiles, 'build_mobile_config', single)
    monkeypatch.setattr(mobile_profiles, 'build_happ_profiles', menu)
    return calls


def test_server_changes_only_happ_call_keeps_startup_and_single_config_exactly():
    result = preparation.prepare_server(SERVER)
    assert result == SERVER.replace("return await subscription_response(db, token, 'json')\n\n@app.get(\"/api/sub/{token}/mobile\")",
                                    "return await subscription_response(db, token, 'happ')\n\n@app.get(\"/api/sub/{token}/mobile\")")
    before, after = functions(SERVER), functions(result)
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {'happ_config'}
    assert preparation.prepare_server(result) == result


@pytest.mark.parametrize('canonical', [False, True])
def test_subscription_is_exact_addition_preserving_all_original_bytes(canonical):
    original = source(canonical)
    result = preparation.prepare_subscriptions(original)
    hook = preparation.CANONICAL_MENU_HOOK if canonical else preparation.LEGACY_MENU_HOOK
    assert result.count(hook) == 1
    assert result.replace(hook, '', 1) == original
    before, after = functions(original), functions(result)
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {'subscription_response'}
    assert preparation.prepare_subscriptions(result) == result


@pytest.mark.parametrize('canonical', [False, True])
@pytest.mark.asyncio
async def test_existing_links_happ_mobile_become_same_menu_and_json_stays_single(tmp_path, monkeypatch, renderers, canonical):
    if canonical:
        from services.vpn_infrastructure import distribution
        async def unmanaged(*args, **kwargs): return None
        monkeypatch.setattr(distribution, 'managed_config', unmanaged)
    prepared = namespace(preparation.prepare_subscriptions(source(canonical)), tmp_path / 'subscriptions.py')
    responses = [await prepared['subscription_response'](database(), 'token', format)
                 for format in ('links', 'happ', 'mobile')]
    assert all(json.loads(response.body) == json.loads(responses[0].body) for response in responses)
    assert [row['remarks'] for row in json.loads(responses[0].body)] == ['⚡ Автоматически', '🇳🇱 Нидерланды', '🇩🇪 Германия', '🇵🇱 Польша']
    for response in responses:
        assert response.headers['content-type'] == 'application/json'
        assert response.headers['cache-control'] == 'no-store'
        assert response.headers['subscription-userinfo'] == 'upload=10; download=20'
        assert response.headers['profile-title'] == 'TeaVPN'
        assert response.headers['profile-web-page-url'] == 'https://teavpn.cc'
        assert base64.b64decode(response.headers['announce'].removeprefix('base64:')).decode() == preparation.ANNOUNCEMENT
        assert 'providerid' not in response.headers
    single = await prepared['subscription_response'](database(), 'token', 'json', country='PL')
    assert json.loads(single.body) == {'remarks': 'PL', 'routes': 6}
    assert renderers == [('menu', None, 'synthetic-owner')] * 3 + [('single', 'PL', 'synthetic-owner')]


@pytest.mark.parametrize('client,owner,token', [
    ({'uuid': 'owner', 'status': 'disabled'}, True, 'token'),
    ({'uuid': 'owner', 'status': 'active', 'expires_at': '2000-01-01T00:00:00+00:00'}, True, 'token'),
    ({'uuid': 'owner', 'status': 'active', 'traffic_limit_gb': 1, 'traffic_used_bytes': 1073741824}, True, 'token'),
    ({'uuid': 'owner', 'user_id': 'owner', 'status': 'active'}, False, 'token'),
    ({'uuid': 'owner', 'status': 'active'}, True, ''),
    ({'uuid': 'owner', 'status': 'active'}, True, 'x' * 257),
])
@pytest.mark.asyncio
async def test_all_exports_retain_entitlement_checks_before_rendering(tmp_path, renderers, client, owner, token):
    prepared = namespace(preparation.prepare_subscriptions(source()), tmp_path / 'subscriptions.py')
    for format in ('links', 'happ', 'mobile', 'json'):
        with pytest.raises(HTTPException) as error:
            await prepared['subscription_response'](database(client, owner), token, format)
        assert error.value.status_code == 404
    assert renderers == []


@pytest.mark.asyncio
async def test_optional_legacy_managed_policy_refuses_menu_instead_of_ignoring_assignment(tmp_path, monkeypatch, renderers):
    from services.vpn_infrastructure import distribution
    module = tmp_path / 'vpn_infrastructure' / 'distribution.py'
    module.parent.mkdir()
    module.write_text('# Installed policy hook\n')
    calls = []
    async def managed(*args, **kwargs):
        calls.append(kwargs)
        return {'outbounds': [{'tag': 'assigned-route'}]}
    monkeypatch.setattr(distribution, 'managed_config', managed)
    prepared = namespace(preparation.prepare_subscriptions(source()), tmp_path / 'subscriptions.py')
    for format in ('links', 'happ', 'mobile', 'json'):
        with pytest.raises(HTTPException) as error:
            await prepared['subscription_response'](database(), 'token', format, country='PL')
        assert error.value.status_code == 409
    assert renderers == []
    assert calls == [{'country': None if format == 'mobile' else 'PL', 'config_format': 'xray'}
                     for format in ('links', 'happ', 'mobile', 'json')]


@pytest.mark.asyncio
async def test_canonical_managed_json_links_awg_stay_scoped_and_happ_returns_managed_json(tmp_path, monkeypatch, renderers):
    from services.vpn_infrastructure import distribution
    calls = []
    config = {'remarks': 'assigned-country', 'outbounds': [{'tag': 'assigned-only'}]}
    async def managed(*args, **kwargs):
        calls.append(kwargs)
        return 'managed-awg' if kwargs['config_format'] == 'awg' else config
    monkeypatch.setattr(distribution, 'managed_config', managed)
    original = namespace(source(True), tmp_path / 'subscriptions.py')
    prepared = namespace(preparation.prepare_subscriptions(source(True)), tmp_path / 'subscriptions.py')
    for format in ('json', 'links', 'awg'):
        before = await original['subscription_response'](database(), 'token', format, country='DE')
        after = await prepared['subscription_response'](database(), 'token', format, country='DE')
        assert before.body == after.body and before.headers == after.headers
    happ = await prepared['subscription_response'](database(), 'token', 'happ', country='DE')
    assert json.loads(happ.body) == config
    with pytest.raises(HTTPException) as error:
        await prepared['subscription_response'](database(), 'token', 'mobile', country='DE')
    assert error.value.status_code == 409
    assert calls[-2:] == [{'country': 'DE', 'config_format': 'xray'}, {'country': None, 'config_format': 'xray'}]
    assert renderers == []


@pytest.mark.parametrize('mutation', [
    lambda text: text.replace("format='links'", "format='other'"),
    lambda text: text.replace('if not eligible(client):', 'if not permitted(client):'),
    lambda text: text.replace("'cache-control':'no-store'", "'cache-control':'public'"),
    lambda text: text.replace("headers['profile-title'] = 'TeaVPN Mobile'", "headers['profile-title'] = 'Unknown'"),
    lambda text: text.replace("if format=='json':return", "if format=='other':return"),
    lambda text: text.replace("client=await db.xray_clients.find_one", "client=await db.old_clients.find_one"),
    lambda text: text.replace("    info=f", "    if format=='links': return None\n    info=f"),
])
def test_unknown_subscription_baselines_are_refused(mutation):
    with pytest.raises(ValueError):
        preparation.prepare_subscriptions(mutation(source()))


def test_unknown_or_tampered_partial_hooks_and_routes_are_refused():
    with pytest.raises(ValueError):
        preparation.prepare_server(SERVER.replace("return await subscription_response(db, token, 'json')", 'return None'))
    with pytest.raises(ValueError):
        preparation.prepare_server(SERVER + '''
@app.get('/api/sub/{token}/happ')
async def conflicting_endpoint(token: str):
    return None
''')
    prepared = preparation.prepare_subscriptions(source())
    for modified in (prepared.replace("'profile-title': 'TeaVPN'", "'profile-title': 'Unknown'"),
                     prepared.replace(preparation.LEGACY_MENU_HOOK, preparation.LEGACY_MENU_HOOK * 2),
                     prepared.replace(preparation.LEGACY_MENU_HOOK, preparation.CANONICAL_MENU_HOOK)):
        with pytest.raises(ValueError):
            preparation.prepare_subscriptions(modified)


def test_current_subscription_is_newer_than_legacy_country_menu_migration():
    api = Path(__file__).resolve().parents[1] / 'api'
    server = (api / 'server.py').read_text()
    assert preparation.prepare_server(server) == server
    # The canonical subscription now has retail/resilience policy hooks. The
    # historical migration deliberately recognizes only its reviewed baseline.
    with pytest.raises(ValueError, match='Unknown mobile subscription function baseline'):
        preparation.prepare_subscriptions((api / 'services/subscriptions.py').read_text())


def test_cli_prepares_private_candidates_and_never_changes_live_inputs(tmp_path):
    server, subscriptions = tmp_path / 'server.py', tmp_path / 'subscriptions.py'
    server.write_text(SERVER)
    subscriptions.write_text(source())
    output = tmp_path / 'candidate'
    command = [sys.executable, preparation.__file__, '--server', str(server),
               '--subscriptions', str(subscriptions), '--output-dir', str(output)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0 and json.loads(result.stdout)['prepared'] is True
    assert server.read_text() == SERVER and subscriptions.read_text() == source()
    assert (output / 'server.py').read_text() == preparation.prepare_server(SERVER)
    assert (output / 'subscriptions.py').read_text() == preparation.prepare_subscriptions(source())
    assert stat.S_IMODE(output.stat().st_mode) == 0o700
    assert stat.S_IMODE((output / 'subscriptions.py').stat().st_mode) == 0o600
    assert subprocess.run(command, capture_output=True).returncode != 0


def test_cli_refuses_unknown_source_before_creating_candidates(tmp_path):
    server, subscriptions = tmp_path / 'server.py', tmp_path / 'subscriptions.py'
    server.write_text(SERVER)
    subscriptions.write_text(source().replace('if not eligible(client):', 'if not allowed(client):'))
    output = tmp_path / 'candidate'
    result = subprocess.run([sys.executable, preparation.__file__, '--server', str(server),
        '--subscriptions', str(subscriptions), '--output-dir', str(output)], capture_output=True)
    assert result.returncode != 0 and not output.exists()
