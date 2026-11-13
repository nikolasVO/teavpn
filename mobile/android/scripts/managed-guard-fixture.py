#!/usr/bin/env python3
"""Local emulator fixture only; no credentials, public listener or user traffic.

Start fresh before the opt-in ManagedVpnFailureTest. The Android emulator reaches
host loopback as 10.0.2.2. An outgoing guarded request is counted even if its
response never reaches the app, avoiding a receive-only false positive.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading


class Fixture(BaseHTTPRequestHandler):
    guarded_requests = 0
    paths = []
    lock = threading.Lock()

    def do_GET(self):
        with Fixture.lock:
            if self.path == "/baseline":
                Fixture.guarded_requests = 0
                Fixture.paths = []
            if self.path.startswith("/guarded"):
                Fixture.guarded_requests += 1
                Fixture.paths.append(self.path)
            body = ("TEAVPN_MANAGED_GUARD_FIXTURE GUARDED_REQUESTS=" + str(Fixture.guarded_requests) + " PATHS=" + str(Fixture.paths)).encode("ascii")
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 18889), Fixture).serve_forever()
