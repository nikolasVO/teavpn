"""Pinned-host, opt-in hardware integration on an isolated router namespace.

Default mode is read-only discovery. Authentication happens only after the
saved verified SSH host fingerprint matches. Credentials never enter output.
The existing TeaVPN service, LAN, firewall and persistent files are not changed.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shlex
import socket
import sys
import uuid
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PIN = ROOT / 'routers/firmware/artifacts/tools/xmir-patcher-16a46e350e3de2cb3415ab2cb652df53783998dc/ssh-final-openwrt-hostkey-pin.json'
DEFAULT_ACCESS = ROOT / 'routers/firmware/artifacts/private-wifi/bee945d72d551738/ACCESS.txt'

DISCOVERY = r'''
import gzip,json,subprocess
from pathlib import Path
def run(args):
    r=subprocess.run(args,capture_output=True,text=True,timeout=15)
    return {'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr[:2000]}
result={}
commands={'board':['ubus','call','system','board'],'uname':['uname','-a'],
    'ip_version':['ip','-V'],'ip_netns_help':['ip','netns','help'],
    'netns':['ip','netns','list'],'nft_version':['nft','--version'],
    'xray_version':['xray','version'],'python_version':['python3','--version'],
    'openssl_version':['openssl','version'],'storage':['df','-k','/tmp'],
    'offload':['uci','-q','get','firewall.@defaults[0].flow_offloading'],
    'offload_hw':['uci','-q','get','firewall.@defaults[0].flow_offloading_hw']}
for key,args in commands.items():
    try:result[key]=run(args)
    except FileNotFoundError:result[key]={'missing':True}
config=Path('/proc/config.gz')
if config.exists():
    data=gzip.decompress(config.read_bytes()).decode()
    wanted=['CONFIG_NET_NS','CONFIG_VETH','CONFIG_NFT_TPROXY','CONFIG_NF_TABLES',
        'CONFIG_TUN','CONFIG_IPV6','CONFIG_BRIDGE_NETFILTER']
    result['kernel_features']={k:next((line.split('=',1)[1] for line in data.splitlines()
        if line.startswith(k+'=')),None) for k in wanted}
else:result['kernel_features']='proc_config_unavailable'
r=run(['nft','-j','list','ruleset'])
if r['returncode']==0:
    data=json.loads(r['stdout'])
    result['nft_summary']={
        'tables':[x['table'] for x in data['nftables'] if 'table' in x],
        'flowtables':[x['flowtable'] for x in data['nftables'] if 'flowtable' in x],
        'chains':[{k:v for k,v in x['chain'].items()
            if k in ['family','table','name','type','hook','prio','policy']}
            for x in data['nftables'] if 'chain' in x]}
else:result['nft_summary']=r
r=run(['ip','-j','-d','link','show'])
if r['returncode']==0:
    result['interfaces']=[{'ifname':v['ifname'],
        'kind':v.get('linkinfo',{}).get('info_kind'),'up':'UP' in v.get('flags',[])}
        for v in json.loads(r['stdout'])]
result['teavpn_files']={p:Path(p).exists() for p in ['/usr/lib/teavpn/core.py',
    '/usr/lib/teavpn/pinned_ru.py','/etc/teavpn/pinned-ru-state.json',
    '/etc/teavpn/policy-keys','/etc/init.d/teavpn','/var/run/teavpn/xray.json']}
r=run(['ubus','call','service','list','{"name":"teavpn"}'])
if r['returncode']==0:
    result['teavpn_service']={n:{i:{'running':v.get('running'),'pid':v.get('pid')}
        for i,v in s.get('instances',{}).items()} for n,s in json.loads(r['stdout']).items()}
result['modules']=[p.name for p in Path('/sys/module').iterdir()
    if any(s in p.name for s in ['tproxy','nft','veth','tun','nf_tables'])]
print(json.dumps(result,sort_keys=True))
'''

ISOLATION_PROBE = r'''
import json,subprocess,uuid
from pathlib import Path
name='tpru'+uuid.uuid4().hex[:8]
def run(args):
    return subprocess.run(args,capture_output=True,text=True,timeout=10)
before=json.loads(run(['ip','-j','link','show']).stdout)
before_links=sorted(x['ifname'] for x in before)
created=False
result={'namespace':name,'namespace_created':False,'veth_created':False}
try:
    step=run(['ip','netns','add',name])
    if step.returncode:
        result['unavailable_reason']=step.stderr.strip()
    else:
        created=True;result['namespace_created']=True
        step=run(['ip','-n',name,'link','add','test-lan','type','veth','peer','name','test-client'])
        result['veth_created']=step.returncode==0
        if step.returncode:result['unavailable_reason']=step.stderr.strip()
finally:
    if created:
        step=run(['ip','netns','delete',name])
        if step.returncode:raise RuntimeError('Owned isolation-probe namespace cleanup failed')
    after=json.loads(run(['ip','-j','link','show']).stdout)
    result['host_interfaces_unchanged']=before_links==sorted(x['ifname'] for x in after)
    result['namespace_removed']=name not in run(['ip','netns','list']).stdout
    result['memory_available_kib']=next(int(x.split()[1]) for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))
print(json.dumps(result,sort_keys=True))
'''


def connect(pin_file, access_file):
    import paramiko
    pin = json.loads(Path(pin_file).read_text())
    if pin.get('host') != '192.168.32.1' or pin.get('port') != 22:
        raise RuntimeError('The verified hardware pilot pin is required')
    label = 'Пароль панели / SSH: '
    password = next(line[len(label):].strip() for line in Path(access_file).read_text().splitlines()
                    if line.startswith(label))
    transport = paramiko.Transport(socket.create_connection((pin['host'], pin['port']), timeout=10))
    try:
        transport.start_client(timeout=15)
        fingerprint = 'SHA256:' + base64.b64encode(
            hashlib.sha256(transport.get_remote_server_key().asbytes()).digest()).decode().rstrip('=')
        if fingerprint != pin['fingerprint']:
            raise RuntimeError('SSH fingerprint differs; authentication withheld')
        transport.auth_password('root', password)
        if not transport.is_authenticated():
            raise RuntimeError('Router authentication failed')
        return transport, fingerprint
    except BaseException:
        transport.close()
        raise


def execute(transport, code, *, timeout=120, payload=None):
    channel = transport.open_session(timeout=15)
    channel.settimeout(timeout)
    channel.exec_command('python3 -c ' + shlex.quote(code))
    try:
        if payload is not None:
            channel.sendall(json.dumps(payload).encode())
            channel.shutdown_write()
        output = channel.makefile('rb').read(2 * 1024 * 1024 + 1)
        error = channel.makefile_stderr('rb').read(8192)
        status = channel.recv_exit_status()
        if status:
            raise RuntimeError('Router fixture failed: ' + error.decode(errors='replace')[:4000])
        if len(output) > 2 * 1024 * 1024:
            raise RuntimeError('Unexpected router response size')
        return json.loads(output)
    finally:
        channel.close()


def fixture_payload(args):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    sys.path.insert(0, str(ROOT / 'production/api'))
    from services.pinned_ru.policy import CAPABILITIES, MIN_CLIENT_VERSION, MIN_ROUTER_VERSION, MODE, mandatory_domains
    from services.pinned_ru.signing import sign, transport_binding
    now = datetime.now(timezone.utc)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'fixture.router.test')])
    certificate = x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()).serial_number(
        x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1)).add_extension(
        x509.SubjectAlternativeName([x509.DNSName('fixture.router.test')]), critical=False).add_extension(
        x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(key, hashes.SHA256())
    identity = str(uuid.uuid4())
    outbound = {'protocol': 'vless', 'settings': {'vnext': [{'address': '8.8.8.8', 'port': 4443,
        'users': [{'id': identity, 'encryption': 'none'}]}]}, 'streamSettings': {'network': 'tcp', 'security': 'tls',
        'tlsSettings': {'serverName': 'fixture.router.test'}}}
    policy = {'schema_version': 1, 'policy_version': 1, 'issued_at': now.isoformat(), 'mode': MODE,
        'mandatory_domains': mandatory_domains(), 'min_safe_policy_schema': 1, 'min_safe_client_version': MIN_CLIENT_VERSION,
        'min_safe_router_version': MIN_ROUTER_VERSION, 'capabilities': CAPABILITIES}
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    sources = ROOT / 'routers/firmware/package/files/usr/lib/teavpn'
    files = {name: base64.b64encode((sources / name).read_bytes()).decode()
             for name in ['core.py', 'engine.py', 'pinned_ru.py', 'pinned_ru_domains.txt']}
    files['fixture.py'] = base64.b64encode((Path(__file__).with_name('pinned_ru_router_fixture.py')).read_bytes()).decode()
    return {'files': files, 'identity': identity, 'domains': mandatory_domains(),
            'certificate': certificate.public_bytes(serialization.Encoding.PEM).decode(),
            'certificate_private_key': private.decode(),
            'policy_public_key': key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode(),
            'remote': {'version': 1, 'country': 'DE', 'outbound': outbound, 'routing_scope': 'pinned_ru_split',
                       'pinned_ru': sign(policy, transport_binding(outbound, 'DE', 'pinned_ru_split'), private, 'fixture')},
            'allow_exact_veth_module': args.allow_exact_veth_module,
            'allow_staged_openssl': args.allow_staged_openssl}


def stage_core(transport, source, expected_sha256):
    source = Path(source)
    actual = hashlib.sha256(source.read_bytes()).hexdigest()
    if actual != expected_sha256 or source.stat().st_size > 64 * 1024 * 1024:
        raise RuntimeError('Fixture Xray binary does not match the reviewed SHA256')
    code = '''import hashlib,json,os,shutil,sys,tempfile
from pathlib import Path
expected=EXPECTED
size=SIZE
base=Path('/overlay')
free=os.statvfs(base).f_bavail*os.statvfs(base).f_frsize
if free<size+8*1024*1024:raise RuntimeError('Not enough overlay space for an isolated reclaimable binary')
directory=Path(tempfile.mkdtemp(prefix='teavpn-strict-core-',dir=str(base)))
directory.chmod(0o700)
try:
 binary=directory/'xray';digest=hashlib.sha256();received=0
 with binary.open('wb') as output:
  while True:
   data=sys.stdin.buffer.read(65536)
   if not data:break
   received+=len(data)
   if received>size:raise RuntimeError('Unexpected core transfer length')
   digest.update(data);output.write(data)
 if received!=size or digest.hexdigest()!=expected:raise RuntimeError('Core transfer SHA256 mismatch')
 binary.chmod(0o700)
 print(json.dumps({'path':str(binary),'sha256':digest.hexdigest(),'size':received}))
except BaseException:
 shutil.rmtree(directory)
 raise
'''.replace('EXPECTED', repr(actual)).replace('SIZE', str(source.stat().st_size))
    channel = transport.open_session(timeout=15)
    channel.settimeout(180)
    channel.exec_command('python3 -c ' + shlex.quote(code))
    try:
        try:
            with source.open('rb') as stream:
                for data in iter(lambda: stream.read(65536), b''):
                    channel.sendall(data)
        except OSError as error:
            detail = channel.makefile_stderr('rb').read(4096).decode(errors='replace')
            raise RuntimeError('Core transfer stopped before launch: ' + detail) from error
        channel.shutdown_write()
        output = channel.makefile('rb').read(4096)
        error = channel.makefile_stderr('rb').read(4096)
        if channel.recv_exit_status():
            raise RuntimeError('Core staging failed: ' + error.decode(errors='replace'))
        return json.loads(output)
    finally:
        channel.close()


def remove_staged_core(transport, core):
    code = '''import json,re,shutil
from pathlib import Path
p=Path(PATH).parent
assert p.parent==Path('/overlay') and re.fullmatch(r'teavpn-strict-core-[a-zA-Z0-9_]+',p.name) and not p.is_symlink()
shutil.rmtree(p)
print(json.dumps({'removed':not p.exists()}))
'''.replace('PATH', repr(core['path']))
    return execute(transport, code)['removed']


def execute_fixture(transport, payload):
    # Dropbear rejects oversized exec requests. Keep the command short and
    # stream the fixture and controlled data over the authenticated channel.
    program = Path(__file__).with_name('pinned_ru_router_fixture.py').read_bytes()
    bootstrap = """import base64,json,sys
value=json.load(sys.stdin)
namespace={'__name__':'teavpn_isolated_fixture'}
exec(compile(base64.b64decode(value['program_b64']),'<isolated-router-fixture>','exec'),namespace)
namespace['main'](value['payload'])
"""
    return execute(transport, bootstrap, timeout=300,
                   payload={'program_b64': base64.b64encode(program).decode(), 'payload': payload})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pin-file', type=Path, default=DEFAULT_PIN)
    parser.add_argument('--access-file', type=Path, default=DEFAULT_ACCESS)
    parser.add_argument('--probe-isolation', action='store_true',
                        help='Create/delete one owned empty namespace and veth; never attach to existing networks')
    parser.add_argument('--run-isolated', action='store_true', help='Run actual isolated namespace/TLS VLESS/nft tests')
    parser.add_argument('--allow-exact-veth-module', action='store_true',
                        help='Temporarily load only the signed module matching the installed kernel ABI')
    parser.add_argument('--allow-staged-openssl', action='store_true',
                        help='Stage signed openssl CLI under the owned temporary directory only')
    parser.add_argument('--xray-binary', type=Path, help='Reviewed custom Linux ARM64 core, used only in the isolated fixture')
    parser.add_argument('--expected-xray-sha256', help='Required digest for the exact reviewed core')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/pinned-ru-stage1-20261113/router-discovery.json')
    args = parser.parse_args()
    if args.probe_isolation and args.run_isolated:
        parser.error('Choose discovery, isolation probe, or isolated tests')
    if args.run_isolated and (not args.xray_binary or not args.expected_xray_sha256):
        parser.error('Isolated tests require the reviewed core path and SHA256')
    transport, fingerprint = connect(args.pin_file, args.access_file)
    staged = None
    try:
        if args.run_isolated:
            staged = stage_core(transport, args.xray_binary, args.expected_xray_sha256)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.with_suffix('.staging.json').write_text(json.dumps(staged, indent=2))
            payload = fixture_payload(args)
            payload['custom_xray'] = staged
            result = execute_fixture(transport, payload)
            result['reviewed_core_sha256'] = staged['sha256']
            result['staged_core_removed'] = remove_staged_core(transport, staged)
            staged = None
        else:
            result = execute(transport, ISOLATION_PROBE if args.probe_isolation else DISCOVERY)
        result['verified_host_fingerprint'] = fingerprint
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2))
        if args.probe_isolation or args.run_isolated:
            print(json.dumps(result))
            if args.run_isolated and ('error' in result or not all(result.get(k) for k in [
                    'owned_namespaces_removed', 'host_network_and_config_unchanged', 'apk_world_unchanged', 'fixture_directory_removed'])):
                return 1
        else:
            print(json.dumps({'read_only': True, 'report': str(args.output),
                              'kernel_features': result['kernel_features'],
                              'ip_version': result['ip_version'], 'xray_version': result['xray_version'],
                              'flowtables': result['nft_summary'].get('flowtables', [])}))
    finally:
        if staged is not None:
            if transport.is_active():
                remove_staged_core(transport, staged)
            else:
                cleanup_transport, _ = connect(args.pin_file, args.access_file)
                try:
                    remove_staged_core(cleanup_transport, staged)
                finally:
                    cleanup_transport.close()
        transport.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
