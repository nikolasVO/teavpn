#!/usr/bin/env python3
"""Serve the built local interface on loopback only. No backend or router access."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "dist"
if not (root / "index.html").is_file():
    raise SystemExit("Run npm run build first.")
print("TEA VPN Router: http://127.0.0.1:4175 — Ctrl+C to stop", flush=True)
try:
    with ThreadingHTTPServer(("127.0.0.1", 4175), partial(SimpleHTTPRequestHandler, directory=str(root))) as server:
        server.serve_forever()
except KeyboardInterrupt:
    pass
