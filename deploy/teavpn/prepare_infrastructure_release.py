#!/usr/bin/env python3
"""Prepare an offline additive candidate. Never connects, installs or activates.

The distributable payload contains new infrastructure modules, operator helpers
and an isolated admin sidecar only. Existing API code is changed by reviewed
exact-anchor patches. The private local candidate preserves the supplied live
release, including its local environment files; do not publish that directory.
"""
import argparse
import ast
from dataclasses import asdict,dataclass,replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile

ROOT=Path(__file__).resolve().parents[2]
SIDECAR_PREFIX='web/admin/infrastructure/'
API_PATCHES=('api/services/router_devices.py','api/services/mobile_account.py',
             'api/services/subscriptions.py','api/routes/__init__.py','api/server.py')
OPERATORS=('infra_bindings.py','infra_node_control.py','infra_control.py','infra_verify.py','infra_monitor.py',
           'infra_awg_control.py','infra_awg_attest.py')

@dataclass(frozen=True)
class Patch:
    path:str
    function:str|None
    before:str
    after:str
    marker:str|None=None
    alternatives:tuple[tuple[str,str],...]=()

PATCHES=[
    Patch('api/services/router_devices.py','device_state',
        '    countries = await country_outbounds(db, build_config(client)) if client else {}\n',
        '    countries = await country_outbounds(db, build_config(client)) if client else {}\n'
        '    if client:\n'
        '        from services.vpn_infrastructure.resolver import country_catalog\n'
        '        countries = await country_catalog(db, client, countries, device_id=device["id"], client_type="openwrt")\n'),
    Patch('api/services/router_devices.py','device_config',
        '    if country not in countries:\n',
        '    from services.vpn_infrastructure.resolver import resolve\n'
        '    assigned = await resolve(db, client, country, device_id=device["id"], client_type="openwrt")\n'
        '    if assigned is None and country not in countries:\n'),
    Patch('api/services/router_devices.py','device_config',
        '            "outbound": copy.deepcopy(countries[country]["outbounds"][0]),\n',
        '            "outbound": copy.deepcopy(assigned.outbound if assigned else countries[country]["outbounds"][0]),\n'),
    Patch('api/services/mobile_account.py','account',
        '    countries = await router_devices.country_outbounds(db, build_config(active[0])) if active else {}\n',
        '    countries = await router_devices.country_outbounds(db, build_config(active[0])) if active else {}\n'
        '    if active:\n'
        '        from services.vpn_infrastructure.resolver import country_catalog\n'
        '        countries = await country_catalog(db, active[0], countries,\n'
        '            device_id=current["id"] if current else active[0]["id"],\n'
        '            client_type=(current or {}).get("platform", "android"))\n'),
    Patch('api/services/mobile_account.py','account',
        '    sessions = await db.mobile_sessions.find({"user_id": user_id, "status": "active", "expires_at": {"$gt": now().isoformat()}}).limit(100).to_list(100)\n',
        '    for country, item in countries.items():\n'
        '        if country not in servers:\n'
        '            servers[country] = {"id": country, "name": item["name"], "country_code": country,\n'
        '                "country_name": item["name"], "city": "", "available": True}\n'
        '    sessions = await db.mobile_sessions.find({"user_id": user_id, "status": "active", "expires_at": {"$gt": now().isoformat()}}).limit(100).to_list(100)\n'),
    Patch('api/services/mobile_account.py','vpn_config',
        '    if body.country not in countries:\n',
        '    from services.vpn_infrastructure.resolver import resolve\n'
        '    assigned = await resolve(db, client, body.country, device_id=session["id"], client_type=session.get("platform", "android"))\n'
        '    if assigned is None and body.country not in countries:\n'),
    Patch('api/services/mobile_account.py','vpn_config',
        '    outbound = copy.deepcopy(countries[body.country]["outbounds"][0])\n',
        '    outbound = copy.deepcopy(assigned.outbound if assigned else countries[body.country]["outbounds"][0])\n'),
    Patch('api/services/mobile_account.py','vpn_config',
        '    deadlines = [now() + timedelta(seconds=900), router_devices.timestamp(session["expires_at"])]\n',
        '    if assigned:\n'
        '        config["teavpn"] = {"kill_switch": True}\n'
        '    deadlines = [now() + timedelta(seconds=900), router_devices.timestamp(session["expires_at"])]\n'),
    Patch('api/services/subscriptions.py','links',
        'def links(client):\n','def links(client, config=None):\n'),
    Patch('api/services/subscriptions.py','links',
        "    for outbound in build_config(client)['outbounds']:\n",
        "    for outbound in (config if config is not None else build_config(client))['outbounds']:\n"),
    Patch('api/services/subscriptions.py','links',
        "        result.append(f\"vless://{client['uuid']}@{node['address']}:{node['port']}?{urlencode(params)}#{quote(client.get('name','VPN')+'-'+outbound['tag'],safe='')}\")\n",
        "        result.append(f\"vless://{user['id']}@{node['address']}:{node['port']}?{urlencode(params)}#{quote(client.get('name','VPN')+'-'+outbound['tag'],safe='')}\")\n"),
    Patch('api/services/subscriptions.py','subscription_response',
        "async def subscription_response(db,token,format='links'):\n",
        "async def subscription_response(db,token,format='links',country=None):\n"),
    Patch('api/services/subscriptions.py','subscription_response',
        '    info=f"upload={int(client.get(\'traffic_up_bytes\',0))}; download={int(client.get(\'traffic_down_bytes\',0))}"\n',
        '    from services.vpn_infrastructure.distribution import managed_config\n'
        "    managed = await managed_config(db, client, country=None if format=='mobile' else country, config_format='awg' if format=='awg' else 'xray')\n"
        '    info=f"upload={int(client.get(\'traffic_up_bytes\',0))}; download={int(client.get(\'traffic_down_bytes\',0))}"\n'),
    Patch('api/services/subscriptions.py','subscription_response',
        "    if format=='json':return Response(json.dumps(build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)\n"
        "    return Response(base64.b64encode('\\n'.join(links(client)).encode()).decode(),media_type='text/plain',headers=headers)\n",
        "    if format=='awg':\n"
        "        headers['content-disposition']='attachment; filename=teavpn.conf'\n"
        "        return Response(managed,media_type='text/plain',headers=headers)\n"
        "    if format=='json':return Response(json.dumps(managed if managed is not None else build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)\n"
        "    return Response(base64.b64encode('\\n'.join(links(client,managed)).encode()).decode(),media_type='text/plain',headers=headers)\n"),
    Patch('api/routes/__init__.py',None,
        'from fastapi import APIRouter\n',
        'from fastapi import APIRouter\nfrom .vpn_configuration import router as vpn_configuration_router\n'),
    Patch('api/routes/__init__.py',None,
        'from .mobile_account import router as mobile_account_router\n',
        'from .mobile_account import router as mobile_account_router\nfrom .vpn_infrastructure import router as vpn_infrastructure_router\n'),
    Patch('api/routes/__init__.py',None,
        'api_router.include_router(mobile_account_router)\n',
        'api_router.include_router(mobile_account_router)\napi_router.include_router(vpn_infrastructure_router)\napi_router.include_router(vpn_configuration_router)\n'),
    Patch('api/server.py','startup_event',
        "    await db.failover_samples.create_index('purge_at', expireAfterSeconds=0)\n",
        '    from services.vpn_infrastructure.flags import routing_enabled\n'
        '    if routing_enabled():\n'
        '        from services.vpn_infrastructure.migration import ensure_indexes as ensure_vpn_infrastructure_indexes\n'
        '        await ensure_vpn_infrastructure_indexes(db)\n'
        "    await db.failover_samples.create_index('purge_at', expireAfterSeconds=0)\n"),
]
NODE_PATCHES=[
    Patch('node_control.py','candidate','def candidate(current, clients):\n','def candidate(current, clients, bindings=None):\n'),
    Patch('node_control.py','candidate','    return config\n',
        '    # Optional additive infrastructure. Missing manifests preserve legacy output.\n'
        '    # Read only root-owned bindings; never infer authorization from email prefixes.\n'
        "    infrastructure_present = (bindings is not None or Path('/etc/teavpn/infra-bindings.json').exists()\n"
        "                              or any(str(item.get('tag','')).startswith('teavpn-infra-') for item in config.get('outbounds',[])))\n"
        '    if infrastructure_present:\n'
        '        from infra_bindings import apply_bindings, read_manifest\n'
        '        route_bindings = read_manifest() if bindings is None else bindings\n'
        "        config = apply_bindings(config, route_bindings, {c['uuid'] for c in active(clients)})\n"
        '    return config\n'),
    Patch('node_control.py','sync',
        "    sync_hysteria(clients)\n    if current == updated: return {'ready':True,'changed':False,'clients':len(active(clients))}\n",
        '    sync_hysteria(clients)\n'
        '    awg_status = {}\n'
        "    if Path('/etc/teavpn/infra-awg-peers.json').exists():\n"
        '        try:\n'
        '            from infra_awg_control import sync_entitlements\n'
        '            sync_entitlements(clients)\n'
        "            awg_status = {'awg_ready': True}\n"
        '        except Exception as error:\n'
        '            # A failed optional peer cleanup must not prevent revoking expired\n'
        '            # legacy Xray clients. Report it separately after applying Xray.\n'
        "            awg_status = {'awg_ready': False, 'awg_error': type(error).__name__}\n"
        "    infrastructure_restart = Path('/etc/teavpn/infra-restart-pending.json')\n"
        "    if current == updated and not infrastructure_restart.exists(): return {'ready':awg_status.get('awg_ready',True),'changed':False,'clients':len(active(clients)),**awg_status}\n"),
    Patch('node_control.py','sync',
        '        # Bounded configuration history; full daily backups are retained separately.\n',
        '        infrastructure_restart.unlink(missing_ok=True)\n'
        '        # Bounded configuration history; full daily backups are retained separately.\n'),
    Patch('node_control.py','sync',
        "        return {'ready':True,'changed':True,'clients':len(active(clients))}\n",
        "        return {'ready':awg_status.get('awg_ready',True),'changed':True,'clients':len(active(clients)),**awg_status}\n"),
]


# Detect a partially installed/modified hook before reusing its legacy anchor.
# This intentionally rejects a semantically similar but unreviewed live hook.
PATCHES=[replace(patch,marker=marker) for patch,marker in zip(PATCHES,[
    'from services.vpn_infrastructure.resolver import country_catalog',
    'assigned = await resolve', 'assigned.outbound',
    'from services.vpn_infrastructure.resolver import country_catalog',
    'for country, item in countries.items():', 'assigned = await resolve',
    'assigned.outbound', 'config["teavpn"]', None, 'config if config is not None',
    'vless://{user[', None, 'managed = await managed_config', "    if format=='awg':\n",
    'vpn_configuration_router', 'vpn_infrastructure_router',
    'api_router.include_router(vpn_infrastructure_router)',
    'from services.vpn_infrastructure.flags import routing_enabled',
],strict=True)]
NODE_PATCHES=[replace(patch,marker=marker) for patch,marker in zip(NODE_PATCHES,[
    None,'infrastructure_present','awg_status = {}','infrastructure_restart.unlink',
    "'changed':True,'clients':len(active(clients)),**awg_status",
],strict=True)]

# The current relay hook follows the optional infrastructure binding hook.
# Audit its exact text as a second form, preserving its position and contents.
NODE_RELAY_TAIL=(
    "    if role.get('mode') in ('ingress', 'exit'):\n"
    '        from relay_routing import apply_relay\n'
    '        config = apply_relay(config, active(clients), role)\n'
    "    if role.get('mode') == 'ingress':\n"
    '        config = prepare_routing_api(config)\n'
)
NODE_PATCHES=[replace(patch, alternatives=((NODE_RELAY_TAIL+patch.before,
    patch.after.removesuffix(patch.before)+NODE_RELAY_TAIL+patch.before),))
    if patch.function=='candidate' and patch.before=='    return config\n' else patch
    for patch in NODE_PATCHES]

# Strict readiness is additive: an older helper receives an empty default,
# without enabling a gateway. Preserve every exact legacy AWG hook, recognize
# its reviewed strict postimage, and upgrade only these exact return statements.
NODE_STRICT_RETURNS=(
    ("    if current == updated and not infrastructure_restart.exists(): return {'ready':awg_status.get('awg_ready',True),'changed':False,'clients':len(active(clients)),**awg_status}\n",
     "    if current == updated and not infrastructure_restart.exists(): return {'ready':awg_status.get('awg_ready',True),'changed':False,'clients':len(active(clients)),**awg_status,**strict_status}\n"),
    ("        return {'ready':awg_status.get('awg_ready',True),'changed':True,'clients':len(active(clients)),**awg_status}\n",
     "        return {'ready':awg_status.get('awg_ready',True),'changed':True,'clients':len(active(clients)),**awg_status,**strict_status}\n"),
)
NODE_PATCHES=[replace(patch,alternatives=patch.alternatives+tuple(
    (patch.before,patch.after.replace(before,after))
    for before,after in NODE_STRICT_RETURNS if before in patch.after))
    for patch in NODE_PATCHES]
NODE_PATCHES.insert(0,Patch('node_control.py','sync','def sync(clients):\n',
    'def sync(clients):\n    strict_status = {}\n',marker='\n    strict_status ='))
NODE_PATCHES.extend(Patch('node_control.py','sync',before,after,
    marker=after.strip()) for before,after in NODE_STRICT_RETURNS)

# The strict credential boundary retains full dedicated entitlements and feeds
# only the legacy projection to HY2/AWG. Recognize this exact reviewed form;
# modified/partial hooks must continue to fail rather than being guessed.
NODE_STRICT_PREFIX=(
    'def sync(clients):\n'
    '    clients = strict_markers(clients, persist=True)\n'
    "    legacy = [row for row in clients if row.get('pinned_ru_enrolled') is not True]\n")
NODE_PATCHES=[replace(patch,alternatives=patch.alternatives+(
    (NODE_STRICT_PREFIX,NODE_STRICT_PREFIX+'    strict_status = {}\n'),))
    if patch.function=='sync' and patch.after=='def sync(clients):\n    strict_status = {}\n' else patch
    for patch in NODE_PATCHES]
NODE_PATCHES=[replace(patch,alternatives=patch.alternatives+tuple(
    (before.replace('sync_hysteria(clients)','sync_hysteria(legacy)'),
     after.replace('sync_hysteria(clients)','sync_hysteria(legacy)').replace('sync_entitlements(clients)','sync_entitlements(legacy)'))
    for before,after in ((patch.before,patch.after),)+patch.alternatives
    if '    awg_status = {}\n' in after)) for patch in NODE_PATCHES]


def patch_forms(patch):
    return ((patch.before,patch.after),)+patch.alternatives


def sha(value):
    return hashlib.sha256(value).hexdigest()


def safe_tree(root):
    """Reject symlinks and special files without following either."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError('Input must be a real directory')
    result={}
    for directory,dirs,files in os.walk(root,followlinks=False):
        for name in dirs+files:
            path=Path(directory)/name
            mode=path.lstat().st_mode
            if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError('Symlinks and special files are forbidden')
            if stat.S_ISREG(mode):
                result[path.relative_to(root).as_posix()]=path
    return result


def patch_text(text,patch):
    tree=ast.parse(text)
    start,end=0,len(text)
    if patch.function:
        functions=[node for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name==patch.function]
        if len(functions)!=1:
            raise ValueError('Expected one audited function: '+patch.function)
        lines=text.splitlines(keepends=True);node=functions[0]
        start=sum(map(len,lines[:node.lineno-1]));end=sum(map(len,lines[:node.end_lineno]))
    segment=text[start:end]
    # The old anchor can be a substring of the new block; check full new first.
    forms=patch_forms(patch)
    if any(segment.count(after)==1 for before,after in forms):
        return text,'already_present'
    if patch.marker and patch.marker in segment:
        raise ValueError('Unknown partially installed hook: '+patch.path+':'+str(patch.function))
    matches=[(before,after) for before,after in forms if segment.count(before)==1]
    if not matches or any(after in segment for before,after in forms):
        raise ValueError('Unknown or ambiguous audited hook: '+patch.path+':'+str(patch.function))
    # A reviewed longer form includes surrounding live hooks that must retain
    # their order. Prefer it when the shorter anchor is also a substring.
    before,after=max(matches,key=lambda form:len(form[0]))
    segment=segment.replace(before,after,1)
    result=text[:start]+segment+text[end:]
    ast.parse(result)
    return result,'added'


def patch_file(text,patches):
    states=[]
    for patch in patches:
        text,state=patch_text(text,patch);states.append(state)
    return text,states


def private_path(relative):
    path=Path(relative)
    return (any(part.startswith('.') or part in {'private','secrets','artifacts'} for part in path.parts)
            or path.suffix.lower() in {'.pem','.key','.p12','.pfx','.ovpn','.conf'}
            or 'ACCESS' in path.name.upper())


def collect_payload(repository,sidecar,sidecar_manifest):
    package=repository/'production/api/services/vpn_infrastructure'
    selected={}
    # The namespace contains code only; caches/private/unexpected files never ship.
    for path in package.iterdir():
        if path.is_symlink():
            raise ValueError('Infrastructure source symlinks are forbidden')
        if path.is_file() and path.suffix=='.py' and not private_path(path.name):
            selected['api/services/vpn_infrastructure/'+path.name]=path
    if 'api/services/vpn_infrastructure/resolver.py' not in selected:
        raise ValueError('Incomplete infrastructure namespace')
    flags=(package/'flags.py').read_text()
    if 'os.environ.get("TEAVPN_ROUTING_POLICIES", "false")' not in flags:
        raise ValueError('Infrastructure issuance must default to disabled')
    for name in ('vpn_infrastructure.py','vpn_configuration.py'):
        path=repository/'production/api/routes'/name
        if path.is_symlink() or not path.is_file():
            raise ValueError('Missing or unsafe new route module')
        selected['api/routes/'+name]=path
    for name in OPERATORS:
        path=repository/'deploy/teavpn'/name
        if path.exists():
            if path.is_symlink() or not path.is_file():
                raise ValueError('Unsafe operator helper')
            selected['operator/lib/teavpn/'+name]=path
    for name in ('infra_monitor.service','infra_monitor.timer'):
        path=repository/'deploy/teavpn'/name
        if path.exists():
            if path.is_symlink() or not path.is_file():
                raise ValueError('Unsafe operator unit')
            selected['operator/systemd/'+name]=path
    protocol_doc=repository/'docs/TEAVPN_INFRASTRUCTURE_PROTOCOLS.md'
    if protocol_doc.exists():
        if protocol_doc.is_symlink() or not protocol_doc.is_file():
            raise ValueError('Unsafe operator documentation')
        selected['operator/docs/TEAVPN_INFRASTRUCTURE_PROTOCOLS.md']=protocol_doc
    files=safe_tree(sidecar)
    if sidecar_manifest.is_symlink() or not sidecar_manifest.is_file():
        raise ValueError('Sidecar manifest must be a regular file')
    manifest=json.loads(sidecar_manifest.read_text())
    if manifest.get('deployment')!='isolated-sidecar' or manifest.get('route')!='/admin/infrastructure/':
        raise ValueError('Expected isolated infrastructure sidecar manifest')
    expected={key.removeprefix('payload/'):value['sha256'] for key,value in manifest.get('files',{}).items()}
    if set(files)!=set(expected):
        raise ValueError('Sidecar contains unreviewed or missing files')
    for relative,path in files.items():
        if (not relative.startswith(SIDECAR_PREFIX) or private_path(relative) or
                path.suffix not in {'.html','.js','.css','.svg','.png','.woff','.woff2'} or sha(path.read_bytes())!=expected[relative]):
            raise ValueError('Sidecar asset is unsafe or differs from its manifest')
        selected[relative]=path
    return {name:path.read_bytes() for name,path in sorted(selected.items())}


def prepare(current,output,repository=ROOT,sidecar=None,sidecar_manifest=None,current_node_control=None):
    current=Path(current).absolute();output=Path(output).absolute();repository=Path(repository).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('Output path must not already exist')
    if not output.parent.is_dir() or output.parent.is_symlink():
        raise ValueError('Output parent must be an existing real directory')
    if current.is_symlink():
        raise ValueError('Current release root cannot be a symlink')
    current=current.resolve(strict=True)
    output=output.parent.resolve(strict=True)/output.name
    if current==output or current in output.parents or output in current.parents:
        raise ValueError('Candidate output must be separate from current release')
    current_files=safe_tree(current)
    if 'api/services/client_template.json' not in current_files:
        raise ValueError('Current release lacks its existing legacy subscription template')
    sidecar=Path(sidecar) if sidecar else repository/'production/web/build-infrastructure/payload'
    sidecar_manifest=Path(sidecar_manifest) if sidecar_manifest else repository/'production/web/build-infrastructure/build-manifest.json'
    payload=collect_payload(repository,sidecar,sidecar_manifest)
    patched={};operations=[]
    for relative in API_PATCHES:
        if relative not in current_files:
            raise ValueError('Current release is missing an audited API module')
        original=current_files[relative].read_bytes()
        text,states=patch_file(original.decode(),[p for p in PATCHES if p.path==relative])
        patched[relative]=text.encode()
        operations.append({'path':relative,'baseline_sha256':sha(original),'candidate_sha256':sha(patched[relative]),
                           'states':states,'patches':[asdict(p) for p in PATCHES if p.path==relative]})
    # New modules cannot overwrite divergent code in a supplied current release.
    for relative,content in payload.items():
        if relative.startswith('operator/'):
            continue
        existing=current_files.get(relative)
        if existing and existing.read_bytes()!=content:
            raise ValueError('New namespace collides with existing current code: '+relative)
    node=None
    if current_node_control:
        path=Path(current_node_control)
        if path.is_symlink() or not path.is_file():
            raise ValueError('Operator current file must be a regular file')
        original=path.read_bytes();changed,states=patch_file(original.decode(),NODE_PATCHES)
        node=changed.encode()
        operations.append({'path':'operator/node_control.py','baseline_sha256':sha(original),
                           'candidate_sha256':sha(node),'states':states,'patches':[asdict(p) for p in NODE_PATCHES]})
    # Take a baseline before writing; verify source did not change during copy.
    baseline={name:sha(path.read_bytes()) for name,path in current_files.items()}
    temporary=Path(tempfile.mkdtemp(prefix='.'+output.name+'-',dir=output.parent))
    temporary.chmod(0o700)
    try:
        candidate=temporary/'candidate'
        shutil.copytree(current,candidate,copy_function=shutil.copy2)
        candidate.chmod(0o700)
        for relative,content in payload.items():
            path=temporary/'payload'/relative
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content);path.chmod(0o644)
            if not relative.startswith('operator/'):
                target=candidate/relative;target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(content);target.chmod(0o644)
        for relative,content in patched.items():
            (candidate/relative).write_bytes(content)
        if node is not None:
            path=temporary/'operator-candidate/node_control.py';path.parent.mkdir(parents=True);path.write_bytes(node);path.chmod(0o600)
        for name,path in current_files.items():
            if sha(path.read_bytes())!=baseline[name]:
                raise ValueError('Current release changed during preparation')
            if name not in patched and name not in payload and (candidate/name).read_bytes()!=path.read_bytes():
                raise ValueError('Unrelated current file changed in candidate')
        for relative,path in safe_tree(candidate).items():
            if path.suffix=='.py':
                ast.parse(path.read_text(),filename=relative)
        payload_manifest={name:sha(content) for name,content in payload.items()}
        # No live file text, environment values, private paths or file hashes are
        # included in the public manifest. Baselines cover reviewed code only.
        manifest={'schema':1,'kind':'offline_infrastructure_candidate','activation_performed':False,
                  'network_operations':False,'payload':payload_manifest,
                  'patches_sha256':None,'required_environment':{'TEAVPN_ROUTING_POLICIES':'false','TEAVPN_BACKGROUND_JOBS':'false'},
                  'preserved_current_files':len(baseline),'unchanged_legacy_template':True,
                  'operator_candidate_prepared':node is not None,'private_candidate_do_not_publish':True}
        patch_bytes=(json.dumps({'schema':1,'operations':operations,'operator_patch_recipe':[asdict(p) for p in NODE_PATCHES]},indent=2)+'\n').encode()
        (temporary/'patches.json').write_bytes(patch_bytes)
        manifest['patches_sha256']=sha(patch_bytes)
        (temporary/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        (temporary/'candidate-test.env').write_text('TEAVPN_ROUTING_POLICIES=false\nTEAVPN_BACKGROUND_JOBS=false\n')
        # Rename only after every validation succeeds; never reuse an output path.
        if output.exists() or output.is_symlink():
            raise ValueError('Output path appeared during preparation')
        temporary.rename(output)
    except BaseException:
        shutil.rmtree(temporary,ignore_errors=True)
        raise
    return {'prepared':True,'activation_performed':False,'payload_files':len(payload),
            'patched_api_files':len(patched),'private_candidate_do_not_publish':True,
            'required_routing_flag':'false'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current',required=True,help='Private exported current release tree')
    parser.add_argument('--output',required=True,help='A new path for private candidate and distributable payload')
    parser.add_argument('--repository-root',default=str(ROOT))
    parser.add_argument('--sidecar')
    parser.add_argument('--sidecar-manifest')
    parser.add_argument('--current-node-control',help='Optional exported live node_control.py for exact-anchor candidate')
    args=parser.parse_args()
    try:
        result=prepare(args.current,args.output,args.repository_root,args.sidecar,args.sidecar_manifest,args.current_node_control)
    except (ValueError,OSError,SyntaxError,UnicodeError,KeyError,json.JSONDecodeError):
        raise SystemExit('Preparation rejected: source precondition or safe-path validation failed; no activation performed') from None
    print(json.dumps(result))

if __name__=='__main__':
    main()
