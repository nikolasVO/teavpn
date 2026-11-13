#!/usr/bin/env python3
"""Prepare minimal mobile subscription additions; never installs or activates."""
import argparse
import ast
import json
import os
from pathlib import Path


MOBILE_ROUTE = '''@app.get("/api/sub/{token}/mobile")
async def mobile_config_subscription(token: str, country: str = Query(None, pattern='^(NL|DE|PL)$')):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'mobile', country=country)
'''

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

LEGACY_SIGNATURE = "async def subscription_response(db,token,format='links'):\n"
CANONICAL_SIGNATURE = "async def subscription_response(db,token,format='links',country=None):\n"
JSON_ANCHORS = (
    "    if format=='json':return Response(json.dumps(build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)\n",
    "    if format=='json':return Response(json.dumps(managed if managed is not None else build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)\n",
)


def _semantic(node):
    return ast.dump(node, include_attributes=False)


def _function(tree, name):
    nodes = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
             and node.name == name]
    if len(nodes) != 1 or not isinstance(nodes[0], ast.AsyncFunctionDef):
        raise ValueError('Expected exactly one reviewed async function: ' + name)
    return nodes[0]


def _mobile_if(node):
    return (isinstance(node, ast.If) and isinstance(node.test, ast.Compare)
            and _semantic(node.test) == _semantic(ast.parse("format=='mobile'", mode='eval').body))


def prepare_server(text):
    """Append the new route while preserving every existing source byte."""
    tree = ast.parse(text)
    expected = ast.parse(MOBILE_ROUTE).body[0]
    present = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
               and (node.name == expected.name or any(
                   isinstance(decorator, ast.Call) and any(
                       isinstance(arg, ast.Constant) and arg.value == '/api/sub/{token}/mobile'
                       for arg in decorator.args) for decorator in node.decorator_list))]
    if present:
        if len(present) != 1 or _semantic(present[0]) != _semantic(expected):
            raise ValueError('Existing mobile route differs from the reviewed addition')
        return text
    happ = _function(tree, 'happ_config')
    reviewed = ast.parse('''@app.get("/api/sub/{token}/happ")
async def happ_config(token: str):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'json')
''').body[0]
    if _semantic(happ) != _semantic(reviewed):
        raise ValueError('Unknown Happ route baseline')
    if not any(isinstance(node, ast.ImportFrom) and node.module == 'fastapi'
               and any(item.name == 'Query' and item.asname is None for item in node.names)
               for node in tree.body):
        raise ValueError('The reviewed server must already import Query')
    result = text + ('' if text.endswith('\n') else '\n') + '\n\n' + MOBILE_ROUTE
    ast.parse(result)
    return result


def prepare_subscriptions(text):
    """Patch the function's mobile branch, preserving legacy export behavior."""
    tree = ast.parse(text)
    node = _function(tree, 'subscription_response')
    lines = text.splitlines(keepends=True)
    start, end = sum(map(len, lines[:node.lineno - 1])), sum(map(len, lines[:node.end_lineno]))
    region = text[start:end]
    args = node.args
    names = [arg.arg for arg in args.args]
    if (args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg
            or names not in (['db', 'token', 'format'], ['db', 'token', 'format', 'country'])):
        raise ValueError('Unknown subscription signature')
    if len(args.defaults) != len(names) - 2 or not isinstance(args.defaults[0], ast.Constant) or args.defaults[0].value != 'links':
        raise ValueError('Unknown subscription defaults')
    if len(names) == 4 and (not isinstance(args.defaults[1], ast.Constant) or args.defaults[1].value is not None):
        raise ValueError('Unknown country default')
    mobile_nodes = [item for item in node.body if _mobile_if(item)]
    if mobile_nodes:
        known = [_semantic(ast.parse('async def reviewed():\n' + block).body[0].body[0])
                 for block in (CANONICAL_MOBILE, LEGACY_MOBILE)]
        if len(mobile_nodes) != 1 or names[-1] != 'country' or _semantic(mobile_nodes[0]) not in known:
            raise ValueError('Existing mobile subscription differs from the reviewed addition')
        return text
    if any(isinstance(item, ast.Constant) and item.value == 'mobile' for item in ast.walk(node)):
        raise ValueError('Unknown partial mobile subscription hook')
    if not region.startswith((LEGACY_SIGNATURE, CANONICAL_SIGNATURE)):
        raise ValueError('Unknown subscription declaration anchor')
    anchors = [anchor for anchor in JSON_ANCHORS if region.count(anchor) == 1]
    if len(anchors) != 1:
        raise ValueError('Unknown subscription JSON export anchor')
    anchor = anchors[0]
    before = region[:region.index(anchor)]
    if ('if not eligible(client):' not in before
            or 'db.users.find_one' not in before or 'headers=' not in before):
        raise ValueError('Reviewed entitlement and headers must precede mobile export')
    has_managed = any(isinstance(item, ast.ImportFrom)
        and item.module == 'services.vpn_infrastructure.distribution'
        and any(name.name == 'managed_config' for name in item.names) for item in node.body)
    if has_managed and 'managed = await managed_config(' not in before:
        raise ValueError('Unknown managed subscription policy hook')
    block = CANONICAL_MOBILE if has_managed else LEGACY_MOBILE
    if region.startswith(LEGACY_SIGNATURE):
        region = CANONICAL_SIGNATURE + region[len(LEGACY_SIGNATURE):]
    region = region.replace(anchor, block + anchor, 1)
    result = text[:start] + region + text[end:]
    patched = ast.parse(result)
    before_others = [_semantic(item) for item in tree.body if item is not node]
    after_others = [_semantic(item) for item in patched.body if not (
        isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == node.name)]
    if before_others != after_others:
        raise ValueError('Mobile preparation changed unrelated subscription code')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', required=True, type=Path)
    parser.add_argument('--subscriptions', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    # Prepare both in memory before creating any candidate files.
    server = prepare_server(args.server.read_text())
    subscriptions = prepare_subscriptions(args.subscriptions.read_text())
    os.umask(0o077)
    args.output_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    (args.output_dir / 'server.py').write_text(server)
    (args.output_dir / 'subscriptions.py').write_text(subscriptions)
    print(json.dumps({'prepared': True, 'server_changed': server != args.server.read_text(),
                      'subscriptions_changed': subscriptions != args.subscriptions.read_text()}))


if __name__ == '__main__':
    main()
