#!/usr/bin/env python3
"""Dedicated KG free-pool agent (Linux, root, Xray, nftables).

No credentials are installed into paid/global inbounds. Every lease has its own
port, UUID, process, shared upload/download quota and expiring kernel gate. An
agent crash cannot leave a permanent working VPN credential behind.
"""
import argparse
import fcntl
from datetime import datetime, timezone
import json
import math
import os
import pwd
from pathlib import Path
import re
import signal
import socketserver
import sqlite3
import subprocess
import threading
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit

LEASE = re.compile(r"^bvl_[A-Za-z0-9_-]{24}$")


def command(args, *, script=None):
    result = subprocess.run(args, input=script, capture_output=True, text=True, timeout=5)
    if result.returncode:
        raise RuntimeError("Node command failed: " + args[0])
    return result.stdout


def table_name(identity):
    import hashlib
    if not LEASE.fullmatch(identity):
        raise ValueError("Invalid lease")
    return "tea_brew_" + hashlib.sha256(identity.encode()).hexdigest()[:16]


def firewall(identity, port, speed_mbps, byte_budget, ttl):
    table = table_name(identity)
    if not 1024 <= port <= 65535 or not 1 <= speed_mbps <= 20 or not 0 < byte_budget <= 5 * 1024**3 or not 0 < ttl <= 30:
        raise ValueError("Unsafe grant")
    rate = speed_mbps * 1000000 // 8
    # One named quota counts both directions. Gate expiry is in the kernel,
    # including established TCP sockets, independently of this Python process.
    return f'''table inet {table} {{
 set live {{ type inet_service; flags timeout; elements = {{ {port} timeout {ttl}s }}; }}
 quota budget {{ until {byte_budget} bytes; }}
 counter traffic {{ }}
 chain input {{ type filter hook input priority -200; policy accept;
  tcp dport {port} tcp dport @live limit rate over {rate} bytes/second burst 65536 bytes drop
  tcp dport {port} tcp dport @live quota name "budget" counter name traffic accept
  tcp dport {port} drop
 }}
 chain output {{ type filter hook output priority -200; policy accept;
  tcp sport {port} tcp sport @live limit rate over {rate} bytes/second burst 65536 bytes drop
  tcp sport {port} tcp sport @live quota name "budget" counter name traffic accept
  tcp sport {port} drop
 }}
}}'''


def xray_config(grant, config, api_port):
    return {"log": {"access": "none", "error": "none", "loglevel": "none"},
        "api": {"tag": "api", "services": ["StatsService"]}, "stats": {},
        "policy": {"levels": {"0": {"statsUserUplink": True, "statsUserDownlink": True, "statsUserOnline": True}}},
        "inbounds": [{"listen": "0.0.0.0", "port": grant["port"], "tag": "brew", "protocol": "vless",
            "settings": {"clients": [{"id": grant["uuid"], "email": grant["_id"], "level": 0}], "decryption": "none"},
            "streamSettings": {"network": "tcp", "security": "tls", "tlsSettings": {"certificates": [{
                "certificateFile": config["certificate_file"], "keyFile": config["key_file"]}]}}},
            {"listen": "127.0.0.1", "port": api_port, "tag": "api", "protocol": "dokodemo-door", "settings": {"address": "127.0.0.1"}}],
        "dns": {"servers": ["https://1.1.1.1/dns-query"]},
        "outbounds": [{"tag": "direct", "protocol": "freedom", "settings": {"finalRules": [
            {"action": "allow", "network": "tcp", "ip": ["127.0.0.1/32"], "port": "9444"}]},
            "streamSettings": {"sockopt": {"domainStrategy": "UseIP"}}}, {"tag": "block", "protocol": "blackhole"}],
        "routing": {"domainStrategy": "IPOnDemand", "rules": [{"type": "field", "inboundTag": ["api"], "outboundTag": "api"},
            {"type": "field", "ip": ["127.0.0.1/32"], "port": "9444", "outboundTag": "direct"},
            {"type": "field", "ip": ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "0.0.0.0/8", "224.0.0.0/4", "240.0.0.0/4", "169.254.0.0/16", "100.64.0.0/10", "127.0.0.0/8", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8"], "outboundTag": "block"}]}}


def egress_firewall(uid):
    if not isinstance(uid,int) or uid<=0:
        raise ValueError("A dedicated unprivileged Xray account is required")
    return f'''table inet tea_brew_egress {{
 chain output {{ type filter hook output priority -210; policy accept;
  meta skuid {uid} ip daddr 127.0.0.1 tcp dport 9444 accept
  meta skuid {uid} ct state new ip daddr {{ 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/4, 240.0.0.0/4 }} drop
  meta skuid {uid} ct state new ip6 daddr {{ ::/128, ::1/128, fc00::/7, fe80::/10, ff00::/8 }} drop
 }}
}}'''


class SentinelHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(10)
        try:
            while True:
                line=self.rfile.readline(80)
                if not re.fullmatch(rb"PING [A-Fa-f0-9]{32}\n",line):
                    return
                self.wfile.write(b"PONG "+line[5:])
                self.wfile.flush()
        except (OSError,ValueError):
            return


class SentinelServer(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True


class Agent:
    def __init__(self, config):
        self.config = config
        # A heartbeat must never advertise readiness on a kernel missing quota
        # or timed-set support. --check validates without installing a rule.
        probe = "bvl_" + "0" * 24
        command(["nft", "--check", "-f", "-"], script=firewall(probe, config["port_start"], 20, 1048576, 1))
        self.worker_user = pwd.getpwnam(config.get("xray_user", "teavpn-brew"))
        self.root = Path(config["state_dir"])
        self.root.mkdir(parents=True, exist_ok=True, mode=0o750)
        os.chown(self.root, 0, self.worker_user.pw_gid)
        os.chmod(self.root, 0o750)
        self.lock=(self.root/"agent.lock").open("a")
        fcntl.flock(self.lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        guard=egress_firewall(self.worker_user.pw_uid)
        command(["nft","--check","-f","-"],script=guard)
        # Only this dedicated UID is affected; existing paid VPN rules/processes
        # are outside the table. Reject private egress even under DNS rebinding.
        try:
            command(["nft","delete","table","inet","tea_brew_egress"])
        except RuntimeError:
            pass
        command(["nft","-f","-"],script=guard)
        self.db = sqlite3.connect(self.root / "state.sqlite3")
        self.db.execute("pragma journal_mode=WAL")
        self.db.execute("pragma synchronous=FULL")
        self.db.execute("create table if not exists leases (id text primary key, state text not null)")
        self.rows = {i: json.loads(s) for i, s in self.db.execute("select id,state from leases")}
        self.processes = {}
        self.last_tick = time.monotonic()
        for identity, row in self.rows.items():
            # Never reactivate an interrupted lease using saved credentials.
            self.kill(identity)
            row["state"] = "failed"
            row["sequence"] += 1
            self.save(identity)

    def save(self, identity):
        with self.db:
            self.db.execute("insert or replace into leases values (?,?)", (identity, json.dumps(self.rows[identity])))

    def kill(self, identity):
        process = self.processes.pop(identity, None)
        if process:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        elif self.rows.get(identity,{}).get("pid"):
            # Recover a child left by a standalone-agent crash. Never signal a
            # reused PID unless its exact executable/config still belong to us.
            pid=int(self.rows[identity]["pid"])
            path=self.root/(identity+".json")
            try:
                argv=Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
                expected=[str(self.config["xray"]).encode(),b"run",b"-config",str(path).encode(),b""]
                if argv==expected:
                    os.kill(pid,signal.SIGTERM)
                    for _ in range(20):
                        if not Path(f"/proc/{pid}").exists():break
                        time.sleep(0.05)
                    if Path(f"/proc/{pid}").exists():os.kill(pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            except FileNotFoundError:
                pass
        # Flushing a gate closes sockets before the next receipt is produced.
        try:
            command(["nft", "flush", "set", "inet", table_name(identity), "live"])
        except RuntimeError:
            pass

    def start(self, grant, ttl):
        identity = grant["_id"]
        port = grant["port"]
        if not self.config["port_start"] <= port <= self.config["port_end"]:
            raise ValueError("Port outside dedicated pool")
        api_port = self.config["api_port_start"] + port - self.config["port_start"]
        table = table_name(identity)
        command(["nft", "-f", "-"], script=firewall(identity, port, grant["speed_mbps"], grant["byte_budget"], ttl))
        path = self.root / (identity + ".json")
        runtime = xray_config(grant, self.config, api_port)
        # Certificate replication keeps keys root-only and replaces them on
        # renewal. Read the current identity as the root agent; give only this
        # lease's unprivileged process access through its protected config.
        certificate = runtime["inbounds"][0]["streamSettings"]["tlsSettings"]["certificates"][0]
        certificate["certificate"] = Path(certificate.pop("certificateFile")).read_text().splitlines()
        certificate["key"] = Path(certificate.pop("keyFile")).read_text().splitlines()
        path.write_text(json.dumps(runtime))
        os.chown(path, 0, self.worker_user.pw_gid)
        os.chmod(path, 0o640)
        try:
            command([self.config["xray"], "run", "-test", "-config", str(path)])
            process = subprocess.Popen([self.config["xray"], "run", "-config", str(path)], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, user=self.worker_user.pw_uid,
                group=self.worker_user.pw_gid, extra_groups=[])
        except BaseException:
            command(["nft", "flush", "set", "inet", table, "live"])
            raise
        self.processes[identity] = process
        self.rows[identity] = {"lease_id": identity, "sequence": 0, "active_ms": 0, "bytes": 0, "state": "ready",
            "api_port": api_port, "deadline": time.monotonic() + ttl, "expiry": grant["expires_at"], "port": port,
            "byte_budget": grant["byte_budget"], "sampled_at": time.monotonic(), "pid":process.pid, "auth_bytes":0}
        self.save(identity)

    def sample(self):
        current = time.monotonic()
        self.last_tick = current
        for identity, row in self.rows.items():
            if row["state"] in {"closed", "failed"}:
                continue
            process = self.processes.get(identity)
            if not process or process.poll() is not None:
                self.kill(identity)
                row["state"] = "closed" if current >= row["deadline"] else "failed"
            else:
                try:
                    elapsed_ms=max(0,int((min(current,row["deadline"])-row.get("sampled_at",current))*1000))
                    # Bytes are counted by the kernel on the client-facing port,
                    # including both directions, with the quota checked before accept.
                    counters = json.loads(command(["nft", "-j", "list", "counter", "inet", table_name(identity), "traffic"]))
                    row["bytes"] = min(row["byte_budget"], next(e["counter"]["bytes"] for e in counters["nftables"] if "counter" in e))
                    output = subprocess.run([self.config["xray"], "api", "statsonline", "-s", "127.0.0.1:" + str(row["api_port"]),
                        "-t", "1", "-email", identity], capture_output=True, text=True, timeout=2)
                    if output.returncode == 0:
                        value = json.loads(output.stdout)
                        online = int(value.get("stat", {}).get("value", 0))
                    elif "not found" in output.stderr:
                        online = 0
                    else:
                        raise RuntimeError("Cannot verify authenticated VPN sessions")
                    stats=json.loads(command([self.config["xray"],"api","statsquery","-s","127.0.0.1:"+str(row["api_port"]),
                        "-t","1","-pattern","user>>>"+identity+">>>traffic>>>"]))
                    authenticated_bytes=sum(int(s.get("value",0)) for s in stats.get("stat",[]))
                    transient=authenticated_bytes>row.get("auth_bytes",0)
                    row["auth_bytes"]=authenticated_bytes
                    row["state"] = "active" if online else "ready"
                    if online>1:
                        self.kill(identity)
                        row["state"]="closed"
                    if online:
                        row["active_ms"] += elapsed_ms
                    elif transient:
                        # Short authenticated streams between samples must not
                        # become an unlimited unmetered VPN. TLS scans don't
                        # increment Xray's authenticated user counters.
                        row["active_ms"]+=min(1000,elapsed_ms)
                    if row["bytes"] >= row["byte_budget"] or current>=row["deadline"]:
                        self.kill(identity)
                        row["state"] = "closed"
                except Exception:
                    self.kill(identity)
                    row["state"] = "failed"
            row["sequence"] += 1
            row["sampled_at"]=current
            self.save(identity)

    def sync(self):
        payload = {"receipts": [{k: row[k] for k in ("lease_id", "sequence", "active_ms", "bytes", "state")} for row in self.rows.values()]}
        started = time.monotonic()
        request = urllib.request.Request(self.config["api_origin"] + "/api/tea-brew/v1/node/" + self.config["node_id"] + "/sync",
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", "X-Tea-Node-Secret": self.config["secret"]}, method="POST")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=3) as response:
            raw = response.read(2 * 1024**2)
        reply = json.loads(raw)
        self.sample() # Account for an authenticated idle stream during API round trips.
        server = datetime.fromisoformat(reply["server_time"])
        grants = {r["_id"]: r for r in reply["grants"]}
        for identity in list(self.rows):
            if identity not in grants:
                self.kill(identity)
                # Only discard receipts once the API no longer lists the lease.
                with self.db:
                    self.db.execute("delete from leases where id=?", (identity,))
                self.rows.pop(identity)
                path = self.root / (identity + ".json")
                path.unlink(missing_ok=True)
                try:
                    command(["nft", "delete", "table", "inet", table_name(identity)])
                except RuntimeError:
                    pass
        for identity, grant in grants.items():
            ttl = min(30, math.floor((datetime.fromisoformat(grant["expires_at"]) - server).total_seconds() - (time.monotonic() - started)))
            if grant["status"] == "closing" or ttl <= 0:
                if identity in self.rows:
                    self.kill(identity)
                    self.rows[identity]["state"] = "closed"
                    self.rows[identity]["sequence"] += 1
                    self.save(identity)
                else:
                    self.rows[identity] = {"lease_id": identity, "sequence": 0, "active_ms": 0, "bytes": 0, "state": "closed"}
                    self.save(identity)
                continue
            if identity not in self.rows:
                self.start(grant, ttl)
            elif self.rows[identity]["state"] not in {"closed", "failed"} and self.rows[identity]["expiry"] != grant["expires_at"]:
                # Recreate the timed element atomically; preserve quotas/counters.
                table = table_name(identity)
                command(["nft", "-f", "-"], script=f"flush set inet {table} live\nadd element inet {table} live {{ {grant['port']} timeout {ttl}s }}\n")
                self.rows[identity]["deadline"] = time.monotonic() + ttl
                self.rows[identity]["expiry"] = grant["expires_at"]
                self.save(identity)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise RuntimeError("Node API redirects are forbidden")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    config = json.loads(Path(args.config).read_text())
    origin=urlsplit(config["api_origin"])
    if (origin.scheme!="https" or origin.hostname!="teavpn.cc" or origin.port is not None or origin.username is not None
            or origin.password is not None or origin.path not in {"","/"} or origin.query or origin.fragment
            or not re.fullmatch(r"[A-Za-z0-9_-]{3,48}", config["node_id"])):
        raise ValueError("Pinned HTTPS TeaVPN API and safe node ID required")
    config["api_origin"]="https://teavpn.cc"
    agent = Agent(config)
    sentinel=SentinelServer(("127.0.0.1",9444),SentinelHandler)
    threading.Thread(target=sentinel.serve_forever,daemon=True).start()
    stopping = False
    def stop(*_):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping:
        began = time.monotonic()
        agent.sample()
        try:
            agent.sync()
        except Exception:
            # Existing kernel gates expire even while API calls fail.
            pass
        time.sleep(max(0.05, 1 - (time.monotonic() - began)))
    for identity in agent.rows:
        agent.kill(identity)
        agent.rows[identity]["state"] = "closed"
        agent.rows[identity]["sequence"] += 1
        agent.save(identity)
    try:
        agent.sync()
    except Exception:
        pass
    sentinel.shutdown();sentinel.server_close()


if __name__ == "__main__":
    main()
