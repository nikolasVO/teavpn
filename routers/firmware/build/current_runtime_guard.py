#!/usr/bin/python3
"""Read-only verification for an already flashed AX3000T runtime.

No function installs files, starts VPN services, changes enrollment or clears
persistent state. A separate interactive session may enroll management only.
"""
from __future__ import annotations
import ast
import hashlib
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import uuid

VERSION = '0.2.1'
CORE_SHA256 = 'f4cd119a271d7d618771c053e36ee9320e590540df1722989993a2b8fe85c8ef'
BOARD = 'xiaomi,mi-router-ax3000t'
OPENWRT = '25.12.6'
MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 8 * 1024 * 1024
CONSUMED_HOOK = '/etc/uci-defaults/91-teavpn-portal'
LIB = frozenset(('pinned_ru.py','pinned_ru_domains.txt','pinned_ru_contract.json','api.py','cgi.py','core.py','devices.py',
 'engine.py','fleet_agent.py','service_console.py','fleet-controller.uc','networking.py','luci_bridge.py','worker.py','controller.uc','state.uc','read-api.uc',
 'xray-gate.uc','portal.py','portal-api.uc','firewall-hook','xray-launch'))
SUPPORT = frozenset(('/etc/init.d/teavpn','/etc/init.d/teavpnd','/etc/init.d/teavpn-xray','/etc/init.d/teavpn-fleet',
 '/etc/init.d/teavpn-ota','/etc/hotplug.d/iface/95-teavpn-dhcp-recheck','/etc/hotplug.d/iface/96-teavpn-devices',
 '/etc/hotplug.d/iface/97-teavpn-controller',CONSUMED_HOOK,'/lib/upgrade/keep.d/teavpn',
 '/www/cgi-bin/teavpn','/www/teavpn-portal/cgi-bin/teavpn-portal','/www/teavpn-portal/cgi-bin/teavpn-captive-redirect',
 '/www/teavpn-portal/index.html','/usr/libexec/teavpn-ota/updater.py','/usr/libexec/teavpn-ota/launch',
 '/usr/share/teavpn/native.json','/usr/share/teavpn/strict-core.json'))
REQUIRED = {'/usr/lib/teavpn/'+name for name in LIB} | {'/usr/share/teavpn/strict-core.json'}
EXISTING_BINARIES = frozenset(('/usr/bin/xray','/usr/sbin/teavpnd'))
TARGET_KEYS = {'format','device_id','router_id','serial','ssh_fingerprint','hosts','board_name','openwrt'}

class VerificationError(Exception):
    """Fixed public code only; never includes a credential or raw subprocess output."""


def checked_path(root, value):
    path=Path(value)
    try:relative=path.relative_to(root)
    except ValueError:raise VerificationError('UNSAFE_PATH') from None
    current=root
    for part in relative.parts:
        if part in ('.','..'):raise VerificationError('UNSAFE_PATH')
        current/=part
        if current.is_symlink():raise VerificationError('UNSAFE_PATH')
    return path


def regular(path, maximum=MAX_FILE):
    path=Path(path)
    if path.is_symlink():raise VerificationError('UNSAFE_PATH')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o022 or info.st_size>maximum:
            raise VerificationError('UNTRUSTED_FILE')
        with os.fdopen(fd,'rb',closefd=False) as stream:data=stream.read(maximum+1)
        if len(data)>maximum:raise VerificationError('FILE_TOO_LARGE')
        return data
    finally:os.close(fd)


def digest_file(path, maximum=64*1024*1024):
    path=Path(path)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o022 or not info.st_mode&stat.S_IXUSR or not 0<info.st_size<=maximum:
            raise VerificationError('UNTRUSTED_BINARY')
        value=hashlib.sha256()
        with os.fdopen(fd,'rb',closefd=False) as stream:
            for chunk in iter(lambda:stream.read(262144),b''):value.update(chunk)
        return info.st_size,value.hexdigest()
    finally:os.close(fd)


def allowed(target):
    if not isinstance(target,str) or str(PurePosixPath(target))!=target or not target.startswith('/') or '..' in PurePosixPath(target).parts:
        return False
    if target in SUPPORT or target.startswith('/usr/lib/teavpn/') and target.removeprefix('/usr/lib/teavpn/') in LIB:return True
    return target=='/www/teavpn/index.html' or bool(re.fullmatch(r'/www/teavpn/assets/index-[A-Za-z0-9_-]+\.(js|css)',target))


def validate_target(target):
    if not isinstance(target,dict):raise VerificationError('INVALID_TARGET')
    current_keys=(TARGET_KEYS-{'serial'})|{'identity_scheme','mac'}
    if target.get('format')==1:
        if set(target)!=TARGET_KEYS or not re.fullmatch(r'[A-Za-z0-9_./-]{1,96}',target.get('serial','')):
            raise VerificationError('INVALID_TARGET')
    elif target.get('format')==2:
        mac=target.get('mac','')
        if (set(target)!=current_keys or target.get('identity_scheme')!='paired_device_and_pinned_ssh'
            or not re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',mac)
            or int(mac[:2],16)&1 or mac=='00:00:00:00:00:00'):
            raise VerificationError('INVALID_TARGET')
    else:raise VerificationError('INVALID_TARGET')
    if target['board_name']!=BOARD or target['openwrt']!=OPENWRT or not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}',target['ssh_fingerprint']):
        raise VerificationError('INVALID_TARGET')
    for name in ('device_id','router_id'):
        if str(uuid.UUID(target[name]))!=target[name]:raise VerificationError('INVALID_TARGET')
    if not isinstance(target['hosts'],list) or not 1<=len(target['hosts'])<=4:raise VerificationError('INVALID_TARGET')
    ranges=[ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
    if any(not any(ipaddress.IPv4Address(h) in n for n in ranges) for h in target['hosts']):raise VerificationError('INVALID_TARGET')
    return target


def load_target(bundle):
    return validate_target(json.loads(regular(checked_path(bundle,bundle/'target.json'),8192)))


def load_bundle(bundle):
    bundle=Path(bundle)
    if not bundle.is_absolute():raise VerificationError('ABSOLUTE_BUNDLE_REQUIRED')
    checked_path(Path('/'),bundle)
    target=load_target(bundle)
    manifest=json.loads(regular(bundle/'manifest.json',65536))
    if (set(manifest)!={'format','kind','board','openwrt','version','core_sha256','files','existing_binaries','probe_variant'}
        or manifest['format']!=2 or manifest['kind']!='teavpn-current-runtime-verification'
        or manifest['board']!=BOARD or manifest['openwrt']!=OPENWRT or manifest['version']!=VERSION
        or manifest['core_sha256']!=CORE_SHA256 or manifest['probe_variant'] not in ('python_probe','native_teavpnd')):raise VerificationError('INVALID_CURRENT_MANIFEST')
    rows=manifest['files']
    if not isinstance(rows,list) or not 5<=len(rows)<=64:raise VerificationError('INVALID_CURRENT_MANIFEST')
    seen=set();names=set();total=0
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={'target','file','size','sha256','mode'} or not allowed(row['target'])
            or row['target'] in seen or not re.fullmatch('payload-[0-9]+',row['file']) or row['file'] in names
            or type(row['size']) is not int or not 0<row['size']<=MAX_FILE or row['mode'] not in (0o644,0o755)):
            raise VerificationError('INVALID_CURRENT_FILE')
        data=regular(checked_path(bundle,bundle/row['file']))
        if len(data)!=row['size'] or hashlib.sha256(data).hexdigest()!=row['sha256']:raise VerificationError('PAYLOAD_DIGEST_MISMATCH')
        if row['target'].endswith('.py'):compile(data,row['target'],'exec')
        seen.add(row['target']);names.add(row['file']);total+=len(data)
    if total>MAX_TOTAL or not REQUIRED<=seen:raise VerificationError('INCOMPLETE_CURRENT_RUNTIME')
    binaries=manifest['existing_binaries']
    expected_binaries=EXISTING_BINARIES if manifest['probe_variant']=='native_teavpnd' else {'/usr/bin/xray'}
    if not isinstance(binaries,list) or len(binaries)!=len(expected_binaries):raise VerificationError('INVALID_EXISTING_BINARY')
    paths=set()
    for row in binaries:
        if (set(row)!={'target','size','sha256'} or row['target'] not in EXISTING_BINARIES or row['target'] in paths
            or type(row['size']) is not int or not 0<row['size']<=64*1024*1024 or not re.fullmatch('[0-9a-f]{64}',row['sha256'])):
            raise VerificationError('INVALID_EXISTING_BINARY')
        paths.add(row['target'])
    if paths!=expected_binaries:raise VerificationError('INCOMPLETE_EXISTING_BINARIES')
    core=next((r for r in binaries if r['target']=='/usr/bin/xray'),{})
    if core.get('sha256')!=CORE_SHA256:raise VerificationError('UNREVIEWED_CORE')
    selected={row['target']:row for row in rows}
    native_metadata=selected.get('/usr/share/teavpn/native.json')
    if manifest['probe_variant']=='python_probe':
        if native_metadata:raise VerificationError('CANONICAL_PROBE_VARIANT_MISMATCH')
    else:
        if not native_metadata:raise VerificationError('NATIVE_PROBE_METADATA_REQUIRED')
        native=json.loads(regular(bundle/native_metadata['file']))
        daemon=next(row for row in binaries if row['target']=='/usr/sbin/teavpnd')
        if native.get('binary')!='teavpnd' or native.get('binarySha256')!=daemon['sha256']:
            raise VerificationError('NATIVE_PROBE_METADATA_MISMATCH')
    policy_source=regular(bundle/selected['/usr/lib/teavpn/pinned_ru.py']['file'])
    if assigned_literal(policy_source,'VERSION')!=VERSION or assigned_literal(policy_source,'CORE_SHA256')!=CORE_SHA256:
        raise VerificationError('PAYLOAD_RUNTIME_VERSION_MISMATCH')
    metadata=json.loads(regular(bundle/selected['/usr/share/teavpn/strict-core.json']['file']))
    if metadata.get('sha256')!=CORE_SHA256 or metadata.get('path')!='/usr/bin/xray' or metadata.get('size')!=core['size']:
        raise VerificationError('UNREVIEWED_CORE_METADATA')
    return target,manifest


def assigned_literal(source,name):
    values=[ast.literal_eval(node.value) for node in ast.parse(source).body if isinstance(node,ast.Assign)
            and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id==name]
    if len(values)!=1:raise VerificationError('RUNTIME_VERSION_NOT_SUPPORTED')
    return values[0]


def verify(bundle,root=Path('/'),runner=subprocess.run):
    """Only reads public runtime/private identity; output has no identifiers."""
    root=Path(root);bundle=Path(bundle);target,manifest=load_bundle(bundle)
    if (root/'etc/teavpn/pinned-ru-state.json').exists() or (root/'etc/teavpn/pinned-ru-state.json').is_symlink():
        raise VerificationError('STRICT_ENROLLMENT_REQUIRES_SEPARATE_FLOW')
    if manifest['probe_variant']=='python_probe':
        for name in ('usr/sbin/teavpnd','usr/share/teavpn/native.json'):
            path=checked_path(root,root/name)
            if path.exists() or path.is_symlink():raise VerificationError('UNEXPECTED_NATIVE_PROBE')
    process=runner(['ubus','call','system','board'],capture_output=True,check=True,timeout=10)
    board=json.loads(process.stdout)
    if board.get('board_name')!=BOARD or board.get('rootfs_type')!='squashfs' or board.get('release',{}).get('version')!=OPENWRT:
        raise VerificationError('UNSUPPORTED_BOARD_OR_OPENWRT')
    device=json.loads(regular(checked_path(root,root/'etc/teavpn/device.json'),65536))
    if device.get('id')!=target['device_id'] or not device.get('access_token'):raise VerificationError('DEVICE_ID_MISMATCH_OR_UNPAIRED')
    installed=regular(checked_path(root,root/'usr/lib/teavpn/pinned_ru.py'))
    if assigned_literal(installed,'VERSION')!=VERSION or assigned_literal(installed,'CORE_SHA256')!=CORE_SHA256:
        raise VerificationError('RUNTIME_VERSION_NOT_SUPPORTED')
    rom=0
    for row in manifest['files']:
        path=checked_path(root,root/row['target'].lstrip('/'))
        if row['target']==CONSUMED_HOOK and not path.exists():
            path=checked_path(root,root/'rom'/row['target'].lstrip('/'));rom+=1
        data=regular(path)
        if len(data)!=row['size'] or hashlib.sha256(data).hexdigest()!=row['sha256']:
            raise VerificationError('INSTALLED_RUNTIME_MISMATCH_USE_REVIEWED_FIRMWARE')
        if stat.S_IMODE(path.stat().st_mode)!=row['mode']:raise VerificationError('INSTALLED_MODE_MISMATCH')
    metadata=json.loads(regular(checked_path(root,root/'usr/share/teavpn/strict-core.json')))
    if metadata.get('sha256')!=CORE_SHA256 or metadata.get('path')!='/usr/bin/xray':raise VerificationError('UNREVIEWED_CORE_METADATA')
    for row in manifest['existing_binaries']:
        size,digest=digest_file(checked_path(root,root/row['target'].lstrip('/')))
        if (size,digest)!=(row['size'],row['sha256']):raise VerificationError('INSTALLED_BINARY_MISMATCH')
    # The installed current engine performs fresh Xray marker and nft/offload
    # checks. No legacy migration code is imported or executed.
    keys=metadata.get('policy_keys')
    if not isinstance(keys,dict) or not 1<=len(keys)<=8:raise VerificationError('INVALID_POLICY_KEY_METADATA')
    for name,digest in keys.items():
        if not re.fullmatch(r'etc/teavpn/policy-keys/[A-Za-z0-9_-]+\.pem',name) or not re.fullmatch('[0-9a-f]{64}',digest):
            raise VerificationError('INVALID_POLICY_KEY_METADATA')
        if hashlib.sha256(regular(checked_path(root,root/name),65536)).hexdigest()!=digest:raise VerificationError('INSTALLED_POLICY_KEY_MISMATCH')
    code="import json,sys;sys.dont_write_bytecode=True;sys.path.insert(0,'/usr/lib/teavpn');from engine import strict_preflight;strict_preflight();from fleet_agent import identity;value=identity();print(json.dumps({k:value.get(k) for k in ('serial','mac','firmware_version')}))"
    observed=runner(['/usr/bin/python3','-B','-c',code],capture_output=True,check=True,timeout=15)
    actual=json.loads(observed.stdout);serial_verified=False;mac_verified=False
    if actual.get('firmware_version')!=VERSION:raise VerificationError('INSTALLED_STATUS_VERSION_MISMATCH')
    if target['format']==1:
        if not actual.get('serial') or actual['serial']!=target['serial']:raise VerificationError('DEVICE_SERIAL_MISMATCH_OR_MISSING')
        serial_verified=True
    else:
        if not actual.get('mac') or actual['mac']!=target['mac']:raise VerificationError('DEVICE_MAC_MISMATCH_OR_MISSING')
        mac_verified=True
    return {'verified':True,'runtime_version':VERSION,'core_sha256':CORE_SHA256,'probe_variant':manifest['probe_variant'],'runtime_files_verified':len(manifest['files']),
        'existing_binaries_verified':len(manifest['existing_binaries']),'policy_keys_verified':len(keys),'serial_verified':serial_verified,'mac_verified':mac_verified,'identity_scheme':target.get('identity_scheme','paired_device_and_serial'),'consumed_hook_verified_in_rom':rom,
        'runtime_files_written':0,'native_binaries_written':0,'persistent_state_modified':False,'management_registration_applied':False}
