"""Opt-in real Xray loopback chain; no production hosts or geographic claims."""
import base64
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading
import time
from uuid import uuid4

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, x25519
from cryptography.x509.oid import NameOID

from services.vpn_infrastructure.protocols import compile_outbound

OPS = Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'
sys.path.insert(0, str(OPS))
from node_control import candidate

XRAY = os.environ.get('XRAY_TEST_BINARY')
pytestmark = pytest.mark.skipif(not XRAY, reason='Set XRAY_TEST_BINARY for an isolated real-core check')


def free_port():
    with socket.socket() as stream:
        stream.bind(('127.0.0.1', 0))
        return stream.getsockname()[1]


def start_core(stack, directory, name, config, port):
    if os.environ.get('XRAY_TEST_DEBUG'):
        config['log'] = {'loglevel':'debug','error':str(directory/(name+'.log'))}
    path = directory / (name + '.json')
    path.write_text(json.dumps(config))
    path.chmod(0o600)
    checked = subprocess.run([XRAY,'run','-test','-config',str(path)],capture_output=True,timeout=10)
    assert checked.returncode == 0, checked.stderr.decode()
    process = subprocess.Popen([XRAY,'run','-config',str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def finish():
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
    stack.callback(finish)
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        assert process.poll() is None, name + ' failed to start'
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                return process
        except OSError:
            time.sleep(0.05)
    pytest.fail(name + ' did not listen')


def echo_server(stack, text, context=None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = text.encode()
            self.send_response(200)
            self.send_header('Content-Length',str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    if context:
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    stack.callback(server.server_close)
    stack.callback(server.shutdown)
    return server.server_port


def tls_pair(port, cert_path, key_path):
    server = {'id': str(uuid4()), 'protocols': ['vless_xhttp_tls'], 'endpoints': [
        {'protocol':'vless_xhttp_tls','host':'127.0.0.1','port':port,'server_name':'example.com',
         'path':'/exchange/','alpn':['h2']}]}
    inbound = {'tag':'xhttp-in','listen':'127.0.0.1','port':port,'protocol':'vless',
               'settings': {'decryption':'none','clients':[]}, 'streamSettings': {
        'network':'xhttp','security':'tls','xhttpSettings':{'path':'/exchange/'},
        'tlsSettings': {'alpn':['h2'],'certificates':[{'certificateFile':str(cert_path),'keyFile':str(key_path)}]}}}
    return server, inbound


def test_real_encrypted_fixed_relay_never_uses_available_legacy_balancer(tmp_path, monkeypatch):
    with ExitStack() as stack:
        rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'example.com')])
        now = datetime.now(timezone.utc)
        certificate = x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(rsa_key.public_key()).serial_number(
            x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1)).add_extension(
                x509.SubjectAlternativeName([x509.DNSName('example.com')]), critical=False).add_extension(
                    x509.BasicConstraints(ca=True,path_length=None),critical=True).sign(rsa_key, hashes.SHA256())
        cert_path, key_path = tmp_path/'cert.pem', tmp_path/'key.pem'
        cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(rsa_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        key_path.chmod(0o600)
        monkeypatch.setenv('SSL_CERT_FILE',str(cert_path))
        backend_a, backend_b = echo_server(stack, 'fixed-exit-A'), echo_server(stack, 'legacy-exit-B')
        port_a, port_b, entry_port, client_port, legacy_port = [free_port() for _ in range(5)]
        node_a, inbound_a = tls_pair(port_a, cert_path, key_path)
        node_b, inbound_b = tls_pair(port_b, cert_path, key_path)
        owner, client, transit, route = [str(uuid4()) for _ in range(4)]
        entitlement = {'uuid': owner, 'status': 'active'}
        expires = (now + timedelta(hours=1)).isoformat()
        def binding(identity, credential, inbound, protocol, outbound):
            return {'id':identity,'route_id':route,'profile_id':'test-profile','owner_uuid':owner,
                    'client_uuid':credential,'inbound_tag':inbound,'protocol':protocol,
                    'outbound':outbound,'config_digest':'a'*64,'expires_at':expires}
        core_a = candidate({'log':{'loglevel':'none'}, 'inbounds':[inbound_a],
                            'outbounds':[{'tag':'direct','protocol':'freedom'}]}, [entitlement], bindings=[
            binding(str(uuid4()),transit,'xhttp-in','vless_xhttp_tls',{'protocol':'freedom','settings':{}})])
        # A controlled loopback backend stands in for the public Internet only in
        # this test fixture. Input destination remains public through private ACLs.
        core_a['outbounds'][-1]['settings']['redirect'] = f'127.0.0.1:{backend_a}'
        core_a['outbounds'][-1]['settings']['finalRules'] = [{'action':'allow','ip':['127.0.0.1/32'],'port':str(backend_a)}]
        inbound_b['settings']['clients'] = [{'id':transit,'email':transit}]
        core_b = {'log':{'loglevel':'none'},'inbounds':[inbound_b],
                  'outbounds':[{'protocol':'freedom','settings':{'redirect':f'127.0.0.1:{backend_b}',
                    'finalRules':[{'action':'allow','ip':['127.0.0.1/32'],'port':str(backend_b)}]}}]}
        exit_a = start_core(stack,tmp_path,'exit-a',core_a,port_a)
        start_core(stack,tmp_path,'exit-b',core_b,port_b)
        def transit_outbound(node):
            outbound = compile_outbound(node,'vless_xhttp_tls',transit)
            outbound['streamSettings']['tlsSettings']['certificates'] = [{'certificateFile':str(cert_path),'usage':'verify'}]
            return outbound
        alternate = transit_outbound(node_b)
        alternate['tag'] = 'legacy-B'
        entry = candidate({'log':{'loglevel':'none'},'inbounds':[
            {'tag':'xhttp-in','listen':'127.0.0.1','port':entry_port,'protocol':'vless',
             'settings':{'decryption':'none','clients':[]},'streamSettings':{'network':'xhttp','security':'none','xhttpSettings':{'path':'/exchange/'}}}],
            'outbounds':[alternate], 'routing':{'rules':[{'type':'field','network':'tcp,udp','balancerTag':'legacy'}],
                                                'balancers':[{'tag':'legacy','selector':['legacy-B']}]}},
            [entitlement], bindings=[binding(str(uuid4()),client,'xhttp-in','vless_xhttp_tls',transit_outbound(node_a))])
        start_core(stack,tmp_path,'entry',entry,entry_port)
        def client_core(credential, port):
            return {'log':{'loglevel':'none'},'inbounds':[{'listen':'127.0.0.1','port':port,'protocol':'socks','settings':{'auth':'noauth'}}],
                    'outbounds':[{'protocol':'vless','settings':{'vnext':[{'address':'127.0.0.1','port':entry_port,
                        'users':[{'id':credential,'encryption':'none'}]}]},'streamSettings':{'network':'xhttp','security':'none','xhttpSettings':{'path':'/exchange/','mode':'auto'}}}]}
        start_core(stack,tmp_path,'client',client_core(client,client_port),client_port)
        start_core(stack,tmp_path,'legacy-client',client_core(owner,legacy_port),legacy_port)
        def request(port):
            return subprocess.run(['/usr/bin/curl','--silent','--show-error','--noproxy','','--max-time','4',
                                   '--socks5-hostname',f'127.0.0.1:{port}','http://8.8.8.8/'],capture_output=True,text=True,timeout=6)
        assert request(client_port).stdout == 'fixed-exit-A'
        assert request(legacy_port).stdout == 'legacy-exit-B'
        exit_a.terminate()
        exit_a.wait(timeout=5)
        failed = request(client_port)
        assert failed.returncode != 0 and 'legacy-exit-B' not in failed.stdout
        assert request(legacy_port).stdout == 'legacy-exit-B'
