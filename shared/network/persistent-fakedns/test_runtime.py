"""Actual patched core, synthetic DNS and controlled loopback destinations only.

XRAY_PERSISTENT_TEST_BINARY must name a built TeaVPN core. No public website or
real account is contacted. Marker labels assert route selection, not geography.
"""
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import socket
import ssl
import struct
import subprocess
import threading
import time

import pytest

XRAY = os.environ.get("XRAY_PERSISTENT_TEST_BINARY")
pytestmark = pytest.mark.skipif(not XRAY, reason="patched core required")

spec = importlib.util.spec_from_file_location("persistent_init", Path(__file__).with_name("init_state.py"))
initializer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(initializer)


def port():
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        return connection.getsockname()[1]


def dns_query(listen, domain):
    question = b"".join(bytes([len(label)]) + label.encode() for label in domain.split(".")) + b"\0" + struct.pack("!HH", 1, 1)
    packet = struct.pack("!HHHHHH", 42, 0x100, 1, 0, 0, 0) + question
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
        connection.settimeout(3)
        connection.sendto(packet, ("127.0.0.1", listen))
        response = connection.recv(8192)
    answers = struct.unpack("!HHHHHH", response[:12])[3]
    return socket.inet_ntoa(response[-4:]) if answers else None


def start(stack, directory, label, config, socks):
    path = directory / (label + ".json")
    path.write_text(json.dumps(config))
    log_path = directory / (label + ".log")
    log = stack.enter_context(log_path.open("w"))
    process = subprocess.Popen([XRAY, "run", "-config", str(path)], stdout=log, stderr=log)
    def stop():
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
    stack.callback(stop)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        assert process.poll() is None, log_path.read_text()
        try:
            with socket.create_connection(("127.0.0.1", socks), timeout=.1):
                return process
        except OSError:
            time.sleep(.03)
    pytest.fail("core did not listen")


def test_real_core_no_reuse_restart_expiry_conflict_and_exhaustion(tmp_path):
    version = subprocess.check_output([XRAY, "version"], text=True)
    assert "teavpn-persistent-fakedns-v1" in version
    directory = tmp_path / "allocator"
    initializer.provision(directory, [("198.18.0.0/29", 2)])
    with ExitStack() as stack:
        counts = {"RU": 0, "FOREIGN": 0}
        connections = {"RU": 0, "FOREIGN": 0}
        def endpoint(label):
            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    counts[label] += 1
                    payload = label.encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                def log_message(self, *args):
                    pass
            class Server(ThreadingHTTPServer):
                def get_request(self):
                    connection, address = super().get_request()
                    connections[label] += 1
                    return connection, address
            server = Server(("127.0.0.1", 0), Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.server_close)
            stack.callback(server.shutdown)
            return server.server_port
        targets = {label: endpoint(label) for label in counts}
        socks, dns = port(), port()
        outbounds = [{"tag": "block", "protocol": "blackhole"},
                     {"tag": "dns-out", "protocol": "dns", "settings": {"nonIPQuery": "drop"}}]
        for label, listen in targets.items():
            outbounds.append({"tag": label, "protocol": "freedom", "settings": {
                "redirect": "127.0.0.1:" + str(listen), "finalRules": [
                    {"action": "allow", "ip": ["127.0.0.1/32"], "port": str(listen)}]}})
        config = {"log": {"loglevel": "warning"},
                  "env": {"TEAVPN_FAKEDNS_STATE_DIR": str(directory),
                          "TEAVPN_FAKEDNS_MANDATORY_DOMAINS": json.dumps(["ozon.ru"])},
                  "dns": {"servers": ["fakedns"], "queryStrategy": "UseIPv4"},
                  "fakedns": [{"ipPool": "198.18.0.0/29", "poolSize": 2}],
                  "inbounds": [
                      {"tag": "socks", "listen": "127.0.0.1", "port": socks, "protocol": "socks",
                       "sniffing": {"enabled": True, "metadataOnly": True, "routeOnly": False,
                                    "destOverride": ["fakedns"]}},
                      {"tag": "dns", "listen": "127.0.0.1", "port": dns, "protocol": "dokodemo-door",
                       "settings": {"address": "1.1.1.1", "port": 53, "network": "tcp,udp"}}],
                  "outbounds": outbounds, "routing": {"domainStrategy": "AsIs", "rules": [
                      {"type": "field", "inboundTag": ["dns"], "outboundTag": "dns-out"},
                      {"type": "field", "domain": ["domain:ozon.ru"], "outboundTag": "RU"},
                      {"type": "field", "domain": ["domain:foreign.example"], "outboundTag": "FOREIGN"},
                      {"type": "field", "ip": ["198.18.0.0/15"], "outboundTag": "block"},
                      {"type": "field", "network": "tcp,udp", "outboundTag": "RU"}]}}
        def request(address, host="unrelated.example"):
            return subprocess.run(["curl", "--silent", "--show-error", "--max-time", "2", "--noproxy", "",
                "--socks5", "127.0.0.1:" + str(socks), "-H", "Host: " + host, "http://" + address + "/"],
                capture_output=True, text=True, timeout=4)
        first = start(stack, tmp_path, "first", config, socks)
        old = dns_query(dns, "ozon.ru")
        assert request(old, "foreign.example").stdout == "RU"
        first.terminate()
        first.wait(timeout=5)
        second = start(stack, tmp_path, "second", config, socks)
        # No active DNS lease survives a process restart.
        assert request(old).returncode != 0
        foreign = dns_query(dns, "foreign.example")
        assert old != foreign
        assert request(foreign, "ozon.ru").returncode != 0
        assert counts["FOREIGN"] == 0
        assert request(foreign, "foreign.example").stdout == "FOREIGN"
        assert dns_query(dns, "third.example") is None
        assert request(old).returncode != 0
        assert dns_query(dns, "ozon.ru") == old
        assert request(old, "foreign.example").stdout == "RU"
        assert counts == {"RU": 2, "FOREIGN": 1}
        def client_hello(name, alpn):
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.set_alpn_protocols(alpn)
            incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
            connection = context.wrap_bio(incoming, outgoing, server_hostname=name)
            with pytest.raises(ssl.SSLWantReadError):
                connection.do_handshake()
            return outgoing.read()
        def inject_ech(payload):
            # Append an ECH extension after a valid SNI. This specifically tests
            # that the guard does not stop scanning after the SNI extension.
            data = bytearray(payload)
            position = 5 + 4 + 34
            position += 1 + data[position]
            position += 2 + struct.unpack("!H", data[position:position+2])[0]
            position += 1 + data[position]
            extensions_length = struct.unpack("!H", data[position:position+2])[0]
            assert position + 2 + extensions_length == len(data)
            data[position:position+2] = struct.pack("!H", extensions_length + 5)
            data[3:5] = struct.pack("!H", len(data) - 5 + 5)
            data[6:9] = (int.from_bytes(data[6:9], "big") + 5).to_bytes(3, "big")
            return bytes(data) + b"\xfe\x0d\x00\x01\x00"
        def send_hello(payload):
            with socket.create_connection(("127.0.0.1", socks), timeout=2) as connection:
                connection.settimeout(.3)
                connection.sendall(b"\x05\x01\x00")
                assert connection.recv(2) == b"\x05\x00"
                connection.sendall(b"\x05\x01\x00\x01" + socket.inet_aton(foreign) + struct.pack("!H", 443))
                assert connection.recv(64)[:2] == b"\x05\x00"
                connection.sendall(payload)
                try:
                    connection.recv(2048)
                except socket.timeout:
                    pass
            time.sleep(.05)
        initial_connections = connections["FOREIGN"]
        for forbidden in (client_hello("ozon.ru", ["http/1.1"]),
                          client_hello("foreign.example", ["h2", "http/1.1"]),
                          inject_ech(client_hello("foreign.example", ["http/1.1"]))):
            send_hello(forbidden)
            assert connections["FOREIGN"] == initial_connections
        # A real OpenSSL-generated matching HTTP/1.1 ClientHello reaches the
        # controlled endpoint; its label asserts routing rather than TLS success.
        send_hello(client_hello("foreign.example", ["http/1.1"]))
        assert connections["FOREIGN"] == initial_connections + 1
        second.terminate()
        second.wait(timeout=5)
        journal = next(directory.glob("*.journal"))
        with journal.open("r+b") as handle:
            handle.truncate(journal.stat().st_size - 1)
        broken_path = tmp_path / "broken.json"
        broken_path.write_text(json.dumps(config))
        result = subprocess.run([XRAY, "run", "-config", str(broken_path)], capture_output=True, text=True, timeout=5)
        assert result.returncode != 0
        assert "allocator" in result.stdout + result.stderr
