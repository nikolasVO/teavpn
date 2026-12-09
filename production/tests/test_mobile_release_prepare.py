"""Mobile rollout must preserve the deployed release's unrelated behavior."""
import ast
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
from prepare_mobile_release import prepare_server, prepare_subscriptions, MOBILE_ROUTE


LEGACY_SERVER = '''from fastapi import FastAPI, Query
app = FastAPI()

@app.on_event('startup')
async def startup_event():
    # Existing production hooks, deliberately different from the checkout.
    await db.live_only_indexes.create_index('existing-index')

@app.get("/api/sub/{token}/happ")
async def happ_config(token: str):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'json')
'''

LEGACY_SUBSCRIPTIONS = '''import base64, json
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import Response
def eligible(client):
    return client and client.get('status') == 'active'
def build_config(client):
    return {'remarks': 'deployed legacy', 'outbounds': []}
def links(client):
    return ['legacy-link-one', 'legacy-link-two']
async def subscription_response(db,token,format='links'):
    if not token or len(token)>256: raise HTTPException(404,'Invalid subscription')
    client=await db.xray_clients.find_one({'sub_token':token},{'_id':0})
    if not eligible(client): raise HTTPException(404,'Subscription unavailable')
    if client.get('user_id') and not await db.users.find_one({'id':client['user_id'],'status':'active'},{'_id':0,'id':1}):raise HTTPException(404,'Subscription unavailable')
    info='upload=0; download=0'
    headers={'cache-control':'no-store','subscription-userinfo':info,'profile-update-interval':'1','profile-title':'VPN TEA'}
    if format=='json':return Response(json.dumps(build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)
    return Response(base64.b64encode('\\n'.join(links(client)).encode()).decode(),media_type='text/plain',headers=headers)

async def unrelated_live_task():
    return 'must remain byte-for-byte'
'''


def functions(text):
    return {node.name: ast.dump(node, include_attributes=False) for node in ast.parse(text).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_legacy_server_only_appends_route_and_preserves_live_startup_exactly():
    result = prepare_server(LEGACY_SERVER)
    assert result.startswith(LEGACY_SERVER)
    assert result.endswith(MOBILE_ROUTE)
    before, after = functions(LEGACY_SERVER), functions(result)
    assert set(after) - set(before) == {'mobile_config_subscription'}
    assert all(after[name] == body for name, body in before.items())
    assert prepare_server(result) == result


def test_legacy_subscription_changes_only_response_and_keeps_normal_lines():
    result = prepare_subscriptions(LEGACY_SUBSCRIPTIONS)
    before, after = functions(LEGACY_SUBSCRIPTIONS), functions(result)
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {'subscription_response'}
    assert 'def links(client):\n' in result
    assert "    return Response(base64.b64encode('\\n'.join(links(client)).encode()).decode(),media_type='text/plain',headers=headers)\n" in result
    assert "    if format=='json':return Response(json.dumps(build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)\n" in result
    assert result[result.index('async def unrelated_live_task'): ] == LEGACY_SUBSCRIPTIONS[LEGACY_SUBSCRIPTIONS.index('async def unrelated_live_task'):]
    assert prepare_subscriptions(result) == result


def test_current_server_is_newer_than_legacy_mobile_migration():
    api = Path(__file__).resolve().parents[1] / 'api'
    server = (api / 'server.py').read_text()
    subscriptions = (api / 'services/subscriptions.py').read_text()
    # The current route accepts additional countries. This historical patcher
    # must refuse that unreviewed baseline instead of replacing its live hooks.
    with pytest.raises(ValueError, match='Existing mobile route differs'):
        prepare_server(server)
    assert prepare_subscriptions(subscriptions) == subscriptions


@pytest.mark.parametrize('mutation', [
    lambda text: text.replace("format='links')", "format='unknown')"),
    lambda text: text.replace("if format=='json':return", "if format=='other':return"),
    lambda text: text.replace('if not eligible(client):', 'if not permitted(client):'),
])
def test_unknown_subscription_shape_is_rejected(mutation):
    with pytest.raises(ValueError):
        prepare_subscriptions(mutation(LEGACY_SUBSCRIPTIONS))


def test_unknown_or_partial_existing_mobile_hooks_are_rejected():
    patched = prepare_subscriptions(LEGACY_SUBSCRIPTIONS)
    with pytest.raises(ValueError):
        prepare_subscriptions(patched.replace("headers['profile-title'] = 'TeaVPN Mobile'", "headers['profile-title'] = 'unexpected'"))
    with pytest.raises(ValueError):
        prepare_server(prepare_server(LEGACY_SERVER).replace("return await subscription_response(db, token, 'mobile', country=country)", "return None"))
    with pytest.raises(ValueError):
        prepare_server(LEGACY_SERVER.replace("return await subscription_response(db, token, 'json')", 'return None'))


def namespace(text, path):
    values = {'__file__': str(path)}
    exec(compile(text, str(path), 'exec'), values)
    return values


def database(status='active'):
    async def find_profile(*args):
        return {'uuid': 'synthetic', 'user_id': 'owner', 'status': status}
    async def find_user(*args):
        return {'id': 'owner'}
    return SimpleNamespace(xray_clients=SimpleNamespace(find_one=find_profile),
                           users=SimpleNamespace(find_one=find_user))


@pytest.mark.asyncio
async def test_legacy_normal_exports_remain_identical_and_mobile_reuses_entitlements(tmp_path, monkeypatch):
    from services import mobile_profiles
    original = namespace(LEGACY_SUBSCRIPTIONS, tmp_path / 'subscriptions.py')
    prepared = namespace(prepare_subscriptions(LEGACY_SUBSCRIPTIONS), tmp_path / 'subscriptions.py')
    calls = []
    def mobile(profile, base, country=None):
        calls.append(country)
        return {'remarks': 'mobile', 'country': country}
    monkeypatch.setattr(mobile_profiles, 'build_mobile_config', mobile)
    for format in ('links', 'json'):
        before = await original['subscription_response'](database(), 'token', format)
        after = await prepared['subscription_response'](database(), 'token', format)
        assert before.body == after.body and before.headers == after.headers
    response = await prepared['subscription_response'](database(), 'token', 'mobile', country='NL')
    assert json.loads(response.body)['country'] == 'NL' and calls == ['NL']
    with pytest.raises(HTTPException) as error:
        await prepared['subscription_response'](database('disabled'), 'token', 'mobile')
    assert error.value.status_code == 404 and calls == ['NL']


@pytest.mark.asyncio
async def test_legacy_optional_managed_policy_is_guarded_and_cannot_be_bypassed(tmp_path, monkeypatch):
    from services.vpn_infrastructure import distribution
    from services import mobile_profiles
    (tmp_path / 'vpn_infrastructure').mkdir()
    (tmp_path / 'vpn_infrastructure/distribution.py').write_text('# Optional installed hook\n')
    calls = []
    async def managed(*args, **kwargs):
        calls.append(kwargs)
        return {'outbounds': []}
    monkeypatch.setattr(distribution, 'managed_config', managed)
    monkeypatch.setattr(mobile_profiles, 'build_mobile_config', lambda *args, **kwargs: pytest.fail('Policy bypass'))
    prepared = namespace(prepare_subscriptions(LEGACY_SUBSCRIPTIONS), tmp_path / 'subscriptions.py')
    with pytest.raises(HTTPException) as error:
        await prepared['subscription_response'](database(), 'token', 'mobile', country='NL')
    assert error.value.status_code == 409
    assert calls == [{'country': None, 'config_format': 'xray'}]


def test_cli_only_prepares_new_candidate_files_and_preserves_inputs(tmp_path):
    server, subscriptions = tmp_path / 'server.py', tmp_path / 'subscriptions.py'
    server.write_text(LEGACY_SERVER)
    subscriptions.write_text(LEGACY_SUBSCRIPTIONS)
    output = tmp_path / 'candidate'
    helper = Path(__file__).resolve().parents[2] / 'deploy/teavpn/prepare_mobile_release.py'
    result = subprocess.run([sys.executable, str(helper), '--server', str(server),
        '--subscriptions', str(subscriptions), '--output-dir', str(output)], capture_output=True, text=True)
    assert result.returncode == 0
    assert json.loads(result.stdout)['prepared'] is True
    assert server.read_text() == LEGACY_SERVER and subscriptions.read_text() == LEGACY_SUBSCRIPTIONS
    assert (output / 'server.py').read_text() == prepare_server(LEGACY_SERVER)
    assert (output / 'subscriptions.py').read_text() == prepare_subscriptions(LEGACY_SUBSCRIPTIONS)
