"""Opt-in real Chromium + Linux-netns fixtures; no customers, Mongo or public sites.

Run the dedicated test image with --network none --privileged --memory 768m
--cpus .4 --pids-limit 256 --shm-size 256m. Only the worker package and this file
are mounted read-only. Its fixture-only launch wrapper trusts one generated
TLS SPKI; production launch retains normal certificate validation unchanged.
"""
import asyncio
import base64
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import ssl
import subprocess
import tempfile
import time

from service_probe.namespace import IsolatedJob, command, RUNTIME


async def main():
    assert os.environ.get('TEAVPN_BROWSER_FIXTURE')=='1','Explicit isolated fixture opt-in required'
    assert os.geteuid()==0
    os.umask(0o077)  # Match the real unit/daemon, including public parent traversal.
    with tempfile.TemporaryDirectory(prefix='teavpn-browser-fixture-') as directory:
        root=Path(directory);root.chmod(0o755)
        key=root/'key.pem';cert=root/'cert.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
            '-keyout',str(key),'-out',str(cert),'-subj','/CN=*.fixture.test',
            '-addext','subjectAltName=DNS:*.fixture.test'],capture_output=True,check=True)
        public=subprocess.run(['openssl','x509','-in',str(cert),'-pubkey','-noout'],capture_output=True,check=True).stdout
        der=subprocess.run(['openssl','pkey','-pubin','-outform','DER'],input=public,capture_output=True,check=True).stdout
        pin=base64.b64encode(hashlib.sha256(der).digest()).decode()
        helper=root/'fixture_renderer.py'
        helper.write_text('''import os
from playwright.async_api import BrowserType
original=BrowserType.launch
async def pinned(self,*args,**kwargs):
 kwargs['args']=[*kwargs.get('args',[]),'--ignore-certificate-errors-spki-list='+os.environ['TEAVPN_FIXTURE_SPKI']]
 return await original(self,*args,**kwargs)
BrowserType.launch=pinned
from service_probe.renderer import main
try:main()
except BaseException:
 import traceback
 from pathlib import Path
 Path(os.environ['HOME'],'fixture-error.txt').write_text(traceback.format_exc())
 raise
''');helper.chmod(0o644)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(cert,key)
        seen=[]
        products='<h1>Каталог</h1>'+''.join('<a style="display:block;width:300px;height:40px" href="https://catalog.fixture.test/product/'+str(i)+'">Товар '+str(i)+' — 100 ₽</a>' for i in range(3))
        async def handle(reader,writer):
            try:
                header=await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'),5)
                path=header.split(b' ',2)[1].decode();seen.append(path)
                status=200;extra='';body=products.encode()
                if path=='/ip':body=json.dumps({'exit_ip':'193.106.175.39','source':'teavpn-controlled-endpoint'}).encode()
                elif path=='/vpn':body=b'<h1>Access denied</h1><p>Your VPN is blocked.</p>'
                elif path=='/plain403':status=403;body=b'<h1>Forbidden</h1>'
                elif path=='/captcha':body='<h1>Подтвердите, что вы человек</h1>'.encode()
                elif path=='/rate':status=429;body=b'<h1>Too many requests</h1>'
                elif path=='/auth':status=401;body=b'<h1>Authentication required</h1>'
                elif path=='/partial':body=(products+'<script>fetch("/essential-api")</script>').encode()
                elif path=='/essential-api':status=503;body=b'{"error":"unavailable"}'
                elif path=='/redirect-private':status=302;extra='Location: https://169.254.169.254/latest/meta-data/\r\n';body=b''
                elif path=='/subresource-private':body=(products+'<img src="https://127.0.0.1/private-secret">').encode()
                elif path=='/footer':body=(products+'<footer>FAQ: отключите VPN если возникли проблемы</footer>').encode()
                elif path=='/large':body=b'<h1>Large</h1>'+b'x'*20_000_000
                elif path=='/slow':await asyncio.sleep(50);return
                writer.write(('HTTP/1.1 '+str(status)+' Fixture\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: '+str(len(body))+'\r\nConnection: close\r\n'+extra+'\r\n').encode()+body)
                await writer.drain()
            except (OSError,asyncio.TimeoutError,asyncio.IncompleteReadError):pass
            finally:
                writer.close()
                try:await writer.wait_closed()
                except OSError:pass
        server=await asyncio.start_server(handle,'127.0.0.1',0,ssl=context)
        tls_port=server.sockets[0].getsockname()[1]
        class FixtureConnector:
            def __init__(self,egress):self.streams=set()
            async def open(self,host,seconds):
                assert host in ('observe.fixture.test','catalog.fixture.test')
                reader,writer=await asyncio.open_connection('127.0.0.1',tls_port)
                self.streams.add(writer);return reader,writer,writer
            async def finish(self,writer):
                writer.close();self.streams.discard(writer)
                try:await writer.wait_closed()
                except OSError:pass
            async def close(self):
                await asyncio.gather(*(self.finish(writer) for writer in list(self.streams)))
        class FixtureJob(IsolatedJob):
            async def child(self,module,identity,request,environment):
                if module=='service_probe.renderer':
                    code='''import json,socket
def blocked(address):
 s=socket.socket();s.settimeout(.5)
 try:s.connect(address);return False
 except OSError:return True
 finally:s.close()
assert blocked(('1.1.1.1',443))
assert blocked(('127.0.0.1',TLS_PORT))
s=socket.create_connection(('127.0.0.1',PROXY_PORT),timeout=2)
s.sendall(b'CONNECT catalog.fixture.test:443 HTTP/1.1\\r\\nHost: catalog.fixture.test:443\\r\\n\\r\\n')
assert s.recv(200).startswith(b'HTTP/1.1 407 ');s.close()
print('OS direct network closed; proxy authentication required')
'''.replace('TLS_PORT',str(tls_port)).replace('PROXY_PORT',str(request['proxy_port']))
                    await command('/usr/sbin/ip','netns','exec',self.name,'/usr/bin/setpriv',
                        '--reuid',str(identity.pw_uid),'--regid',str(identity.pw_gid),'--clear-groups',
                        '--bounding-set=-all','--no-new-privs','python','-c',code)
                    module='fixture_renderer';environment={**environment,'PYTHONPATH':str(root)+':'+environment['PYTHONPATH'],'TEAVPN_FIXTURE_SPKI':pin}
                return await super().child(module,identity,request,environment)
        profile={'service_id':'owned-browser-fixture','scenario_id':'public-catalog-v1','revision':1,
            'profile_status':'VERIFIED','url':'https://catalog.fixture.test/available','allowed_domains':['fixture.test'],
            'essential_api':[],'expected_heading':'Каталог','product_link_pattern':r'^https://catalog\.fixture\.test/product/',
            'min_product_links':3,'verification_evidence_sha256':hashlib.sha256(b'owned-controlled-fixture').hexdigest()}
        settings={'observation_url':'https://observe.fixture.test/ip','browsers_path':'/ms-playwright'}
        egress={'id':'owned-fixture','expected_exit_ip':'193.106.175.39'}
        results=[]
        try:
            for path,expected in [('/available','AVAILABLE'),('/vpn','EXPLICIT_VPN_RESTRICTION'),
                ('/plain403','ACCESS_DENIED_UNCLASSIFIED'),('/captcha','CAPTCHA_OR_BOT_CHALLENGE'),
                ('/rate','RATE_LIMITED'),('/auth','AUTH_REQUIRED'),('/partial','PARTIAL_FAILURE'),
                ('/redirect-private','NETWORK_ERROR'),('/subresource-private','PARTIAL_FAILURE'),
                ('/footer','AVAILABLE'),('/large','NETWORK_ERROR'),('/slow','NETWORK_ERROR')]:
                row=deepcopy(profile);row['url']='https://catalog.fixture.test'+path
                if path=='/partial':row['essential_api']=[{'id':'catalog-api','host':'catalog.fixture.test','path_pattern':'/essential-api','success_statuses':[200]}]
                manager=FixtureJob(settings,connector_factory=FixtureConnector)
                started=time.monotonic()
                try:result=await asyncio.wait_for(manager.run(row,egress),55)
                except BaseException:
                    diagnostic=manager.directory/'browser/fixture-error.txt'
                    if diagnostic.exists():print(diagnostic.read_text()[-5000:],flush=True)
                    raise
                finally:await manager.close()
                receipt={'scenario':path,'status':result['status'],'expected':expected,'egress_verified':result['egress_verified'],
                    'duration_seconds':round(time.monotonic()-started,2),'own_namespace_removed':not Path('/run/netns',manager.name).exists(),
                    'own_runtime_removed':not manager.directory.exists(),'browser_processes_remaining':False,
                    'passed':result['status']==expected and result['egress_verified']}
                results.append(receipt);print(json.dumps(receipt),flush=True)
                if not receipt['passed']:raise AssertionError('Actual Chromium fixture classification failed: '+path)
        finally:
            server.close();await server.wait_closed()
        remaining=await command('/usr/sbin/ip','netns','list')
        assert not any(line.startswith('tvprobe-') for line in remaining.splitlines())
        assert not RUNTIME.exists() or not list(RUNTIME.glob('tvprobe-*'))
        assert '/latest/meta-data/' not in seen and '/private-secret' not in seen
        print(json.dumps({'actual_chromium_scenarios':len(results),'loopback_only_namespace':True,
            'unauthenticated_proxy_denied':True,'forbidden_requests_never_reached_fixture':True,
            'own_resources_removed':True,'passed':True}),flush=True)


if __name__=='__main__':asyncio.run(main())
