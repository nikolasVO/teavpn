#!/usr/bin/env python3
"""Prepare the Happ country menu over reviewed mobile releases; never installs."""
import argparse
import ast
import base64
import json
import os
from pathlib import Path


ANNOUNCEMENT = 'Выберите страну вручную или нажмите «Автоматически».'
ANNOUNCE_VALUE = 'base64:' + base64.b64encode(ANNOUNCEMENT.encode()).decode()
RENDER_MENU = '''        from services.mobile_profiles import build_happ_profiles, build_mobile_config
        base = build_config(client)
        config = (build_mobile_config(client, base, country=country) if format=='json'
                  else build_happ_profiles(client, base, country=country))
        headers.update({'profile-title': 'TeaVPN', 'profile-web-page-url': 'https://teavpn.cc',
                        'announce': %r})
        return Response(json.dumps(config,ensure_ascii=False),media_type='application/json',headers=headers)
''' % ANNOUNCE_VALUE
CANONICAL_MENU_HOOK = ("    # Happ country menu: preserve the token and the selected country's boundary.\n"
    "    if managed is None and format in ('links', 'happ', 'mobile', 'json'):\n"
    + RENDER_MENU + "    if format=='happ':\n        format='json'\n")
LEGACY_MENU_HOOK = ("    # Happ country menu: preserve the token and the selected country's boundary.\n"
    "    if format in ('links', 'happ', 'mobile', 'json'):\n"
    "        from pathlib import Path\n"
    "        managed_menu = None\n"
    "        if (Path(__file__).parent / 'vpn_infrastructure' / 'distribution.py').exists():\n"
    "            from services.vpn_infrastructure.distribution import managed_config\n"
    "            managed_menu = await managed_config(db, client, country=None if format=='mobile' else country, config_format='xray')\n"
    "        if managed_menu is not None:\n"
    "            raise HTTPException(409, 'Country menu is unavailable for this routing policy')\n"
    + RENDER_MENU)

HAPP_ROUTE = '''@app.get("/api/sub/{token}/happ")
async def happ_config(token: str):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'json')
'''
HAPP_MENU_ROUTE = HAPP_ROUTE.replace("token, 'json'", "token, 'happ'")

# These are the deployed additive-mobile branch and the source checkout's guarded
# managed-policy branch. Keep this preparer self-contained for in-memory rollout.
CANONICAL_MOBILE = '''    if format=='mobile':
        # An opt-in transport must not bypass administrator-owned route assignments.
        if managed is not None:
            raise HTTPException(409, 'Mobile transports are unavailable for this routing policy')
        from services.mobile_profiles import build_mobile_config
        config = build_mobile_config(client, build_config(client), country=country)
        headers['profile-title'] = 'TeaVPN Mobile'
        return Response(json.dumps(config,ensure_ascii=False),media_type='application/json',headers=headers)
'''
LEGACY_MOBILE = '''    if format=='mobile':
        from pathlib import Path
        # Some deployed releases predate managed route assignments entirely.
        if (Path(__file__).parent / 'vpn_infrastructure' / 'distribution.py').exists():
            from services.vpn_infrastructure.distribution import managed_config
            managed = await managed_config(db, client, country=None, config_format='xray')
            if managed is not None:
                raise HTTPException(409, 'Mobile transports are unavailable for this routing policy')
        from services.mobile_profiles import build_mobile_config
        config = build_mobile_config(client, build_config(client), country=country)
        headers['profile-title'] = 'TeaVPN Mobile'
        return Response(json.dumps(config,ensure_ascii=False),media_type='application/json',headers=headers)
'''
ENTITLEMENTS = '''async def subscription_response(db,token,format='links',country=None):
    if not token or len(token)>256: raise HTTPException(404,'Invalid subscription')
    client=await db.xray_clients.find_one({'sub_token':token},{'_id':0})
    if not eligible(client): raise HTTPException(404,'Subscription unavailable')
    if client.get('user_id') and not await db.users.find_one({'id':client['user_id'],'status':'active'},{'_id':0,'id':1}):raise HTTPException(404,'Subscription unavailable')
'''
MANAGED_POLICY = '''    from services.vpn_infrastructure.distribution import managed_config
    managed = await managed_config(db, client, country=None if format=='mobile' else country, config_format='awg' if format=='awg' else 'xray')
'''
INFO_HEADERS = '''    info=f"upload={int(client.get('traffic_up_bytes',0))}; download={int(client.get('traffic_down_bytes',0))}"
    if client.get('traffic_limit_gb'): info+=f"; total={int(float(client['traffic_limit_gb'])*1073741824)}"
    if client.get('expires_at'):info+=f"; expire={int(datetime.fromisoformat(client['expires_at'].replace('Z','+00:00')).timestamp())}"
    headers={'cache-control':'no-store','subscription-userinfo':info,'profile-update-interval':'1','profile-title':'VPN TEA'}
'''
LEGACY_EXPORTS = '''    if format=='json':return Response(json.dumps(build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)
    return Response(base64.b64encode('\\n'.join(links(client)).encode()).decode(),media_type='text/plain',headers=headers)
'''
CANONICAL_EXPORTS = '''    if format=='awg':
        headers['content-disposition']='attachment; filename=teavpn.conf'
        return Response(managed,media_type='text/plain',headers=headers)
    if format=='json':return Response(json.dumps(managed if managed is not None else build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)
    return Response(base64.b64encode('\\n'.join(links(client,managed)).encode()).decode(),media_type='text/plain',headers=headers)
'''
LEGACY_FUNCTION = ENTITLEMENTS + INFO_HEADERS + LEGACY_MOBILE + LEGACY_EXPORTS
CANONICAL_FUNCTION = ENTITLEMENTS + MANAGED_POLICY + INFO_HEADERS + CANONICAL_MOBILE + CANONICAL_EXPORTS


def _semantic(node):
    return ast.dump(node, include_attributes=False)


def _function(tree, name):
    nodes = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
             and node.name == name]
    if len(nodes) != 1 or not isinstance(nodes[0], ast.AsyncFunctionDef):
        raise ValueError('Expected exactly one reviewed async function: ' + name)
    return nodes[0]


def _slice(text, node):
    lines = text.splitlines(keepends=True)
    return sum(map(len, lines[:node.lineno - 1])), sum(map(len, lines[:node.end_lineno]))


def prepare_server(text):
    """Change only the existing Happ route's export selector, preserving all else."""
    tree = ast.parse(text)
    node = _function(tree, 'happ_config')
    routes = [item for item in tree.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
              and any(isinstance(decorator, ast.Call) and any(
                  isinstance(arg, ast.Constant) and arg.value == '/api/sub/{token}/happ'
                  for arg in decorator.args) for decorator in item.decorator_list)]
    if routes != [node]:
        raise ValueError('Expected exactly one reviewed Happ endpoint')
    if _semantic(node) == _semantic(ast.parse(HAPP_MENU_ROUTE).body[0]):
        return text
    if _semantic(node) != _semantic(ast.parse(HAPP_ROUTE).body[0]):
        raise ValueError('Unknown Happ route baseline')
    start, end = _slice(text, node)
    region = text[start:end]
    # The AST guard above ensures that this one literal belongs to the reviewed call.
    if region.count("token, 'json'") != 1:
        raise ValueError('Unknown Happ route source anchor')
    result = text[:start] + region.replace("token, 'json'", "token, 'happ'", 1) + text[end:]
    if _semantic(_function(ast.parse(result), 'happ_config')) != _semantic(ast.parse(HAPP_MENU_ROUTE).body[0]):
        raise ValueError('Happ route preparation produced an unexpected function')
    return result


def _validate_baseline(node):
    """Accept only the two already-reviewed mobile subscription function shapes."""
    strict_guard = ast.parse('''
if client.get('pinned_ru_enrolled') is True:
    raise HTTPException(426, {'code': 'pinned_ru_managed_client_required',
                            'message': 'Для строгого режима используйте обновлённый официальный клиент TeaVPN'},
                        headers={'Cache-Control': 'no-store'})
''').body[0]
    # Recognize exactly the mandatory enrollment guard while retaining the
    # original AST/source. Country-menu preparation may never remove it.
    original_body = node.body
    comparable = [item for index, item in enumerate(node.body)
                  if not (index == 3 and _semantic(item) == _semantic(strict_guard))]
    node.body = comparable
    for canonical, source in ((False, LEGACY_FUNCTION), (True, CANONICAL_FUNCTION)):
        if _semantic(node) == _semantic(ast.parse(source).body[0]):
            node.body = original_body
            header = next(item for item in node.body if isinstance(item, ast.Assign)
                          and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name)
                          and item.targets[0].id == 'headers')
            return canonical, header
    node.body = original_body
    raise ValueError('Unknown mobile subscription function baseline')


def prepare_subscriptions(text):
    """Insert one reviewed export hook and preserve every existing source byte."""
    tree = ast.parse(text)
    node = _function(tree, 'subscription_response')
    start, end = _slice(text, node)
    region = text[start:end]
    present = [hook for hook in (CANONICAL_MENU_HOOK, LEGACY_MENU_HOOK) if hook in region]
    if present:
        if len(present) != 1 or region.count(present[0]) != 1:
            raise ValueError('Ambiguous Happ country menu hook')
        original = text[:start] + region.replace(present[0], '', 1) + text[end:]
        original_tree = ast.parse(original)
        canonical, _ = _validate_baseline(_function(original_tree, node.name))
        if present[0] != (CANONICAL_MENU_HOOK if canonical else LEGACY_MENU_HOOK):
            raise ValueError('Country menu hook does not match the underlying release')
        return text
    if any(isinstance(item, ast.Name) and item.id in ('build_happ_profiles', 'managed_menu') for item in ast.walk(node)):
        raise ValueError('Unknown partial Happ country menu hook')
    canonical, header = _validate_baseline(node)
    _, insertion = _slice(text, header)
    hook = CANONICAL_MENU_HOOK if canonical else LEGACY_MENU_HOOK
    result = text[:insertion] + hook + text[insertion:]
    ast.parse(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', required=True, type=Path)
    parser.add_argument('--subscriptions', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    source_server, source_subscriptions = args.server.read_text(), args.subscriptions.read_text()
    server = prepare_server(source_server)
    subscriptions = prepare_subscriptions(source_subscriptions)
    os.umask(0o077)
    args.output_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    (args.output_dir / 'server.py').write_text(server)
    (args.output_dir / 'subscriptions.py').write_text(subscriptions)
    print(json.dumps({'prepared': True, 'server_changed': server != source_server,
                      'subscriptions_changed': subscriptions != source_subscriptions}))


if __name__ == '__main__':
    main()
