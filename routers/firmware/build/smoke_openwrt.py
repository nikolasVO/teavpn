#!/usr/bin/env python3
"""Exercise native OpenWrt daemons and the packaged CGI inside an ephemeral container.

Never run this on the router. The test sets an ephemeral container root password.
It does not enable VPN, change Wi-Fi/WAN, or contact the TeaVPN cloud.
"""
import ctypes
import hashlib
import hmac
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid


def main():
    if os.environ.get("TEAVPN_SMOKE_ALLOW_CONTAINER") != "1" or not Path("/.dockerenv").is_file():
        raise SystemExit("This test is only permitted inside its ephemeral Docker container.")
    sys.path.insert(0, "/usr/lib/teavpn")
    import core
    import api
    import engine
    assert core.domain_name("EXAMPLE.COM") == "example.com"
    assert core.domain_name("пример.рф") == "xn--e1afmkfd.xn--p1ai"
    assert ctypes.CDLL(None).prctl is not None
    assert subprocess.check_output(["uci", "-q", "get", "xray.enabled.enabled"]).strip() == b"0"
    for directory in ("/var/run/ubus", "/var/lock", "/tmp/teavpn", "/etc/teavpn"):
        Path(directory).mkdir(parents=True, exist_ok=True)
    # The image is imported into an isolated container with no init/procd.
    daemons = []
    logs = []
    jar = http.cookiejar.CookieJar()
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    base = "http://127.0.0.1:8080"
    checks = []

    def request(path, payload=None, method=None, token=None, origin=base):
        if payload is not None and token is not None:
            payload = {**payload, "_csrf": token}
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {"Accept": "application/json", "Origin": origin}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["X-CSRF-Token"] = token
        req = urllib.request.Request(base + "/cgi-bin/teavpn/" + path, data=body, headers=headers, method=method)
        try:
            response = client.open(req, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    try:
        for name, command in (
            ("ubusd", ["/sbin/ubusd", "-s", "/var/run/ubus/ubus.sock"]),
            ("rpcd", ["/sbin/rpcd", "-s", "/var/run/ubus/ubus.sock"]),
            ("uhttpd", ["/usr/sbin/uhttpd", "-f", "-p", "127.0.0.1:8080", "-h", "/www", "-x", "/cgi-bin"]),
        ):
            log = open("/tmp/teavpn-smoke-" + name + ".log", "wb")
            logs.append(log)
            daemons.append(subprocess.Popen(command, stdout=log, stderr=log))
            time.sleep(0.4)
        for _ in range(30):
            try:
                status, data = request("bootstrap")
                if status == 200:
                    break
            except (OSError, ValueError):
                pass
            time.sleep(0.2)
        else:
            raise AssertionError("Native CGI bootstrap did not start")
        assert data["authenticated"] is False and data["setupRequired"] is True
        token = data["csrfToken"]
        checks.append("native CGI bootstrap + session cookie")
        probe = Path("/www/cgi-bin/native-env-probe")
        probe.write_text("#!/usr/bin/python3\nimport os,json\nprint('Status: 200 OK\\r\\nContent-Type: application/json\\r\\n\\r\\n'+json.dumps({k:bool(os.environ.get(k)) for k in ['HTTP_COOKIE','HTTP_X_CSRF_TOKEN','HTTP_ORIGIN','HTTP_SEC_FETCH_SITE']}))\n")
        probe.chmod(0o755)
        with client.open(urllib.request.Request(base + "/cgi-bin/native-env-probe", headers={"Origin": base, "X-CSRF-Token": token, "Sec-Fetch-Site": "same-origin"}), timeout=15) as response:
            forwarded = json.loads(response.read())
        print("Native CGI forwarded header booleans: " + json.dumps(forwarded), file=sys.stderr)
        if os.environ.get("TEAVPN_SMOKE_PROBE_ONLY") == "1":
            print(json.dumps(forwarded))
            return
        status, data = request("vpn")
        assert status == 401, (status, data)
        assert request("setup", {"password": "Ephemeral-Only-Smoke-39!"})[0] == 403
        assert request("setup", {"password": "Ephemeral-Only-Smoke-39!"}, token=token, origin="https://evil.example")[0] == 403
        checks.append("unauthenticated, CSRF and cross-origin rejection")
        status, data = request("setup", {"password": "Ephemeral-Only-Smoke-39!"}, token=token)
        assert status == 200 and data["authenticated"], (status, data)
        token = data["csrfToken"]
        checks.append("real root passwd + rpcd login")
        status, data = request("vpn")
        assert status == 200 and data["enabled"] is False and data["pairing"]["paired"] is False
        assert data["subscription"]["status"] == "unknown"
        assert request("vpn", {"enabled": True}, token=token)[0] == 403
        checks.append("unpaired state and paid-subscription enforcement")
        status, data = request("bypass", {"domain": "пример.рф"}, token=token)
        assert status == 200 and "xn--e1afmkfd.xn--p1ai" in data["bypassDomains"]
        status, data = request("bypass", {"domain": "пример.рф"}, method="DELETE", token=token)
        assert status == 200 and data["bypassDomains"] == []
        checks.append("native IDNA domain rule add/delete")
        status, data = request("logout", {}, token=token)
        assert status == 200
        token = data["csrfToken"]
        assert request("vpn")[0] == 401
        # Match the real UI: log in immediately after logout without another
        # bootstrap request in between.
        status, data = request("login", {"password": "Ephemeral-Only-Smoke-39!"}, token=token)
        assert status == 200 and data["authenticated"] is True
        checks.append("rpcd session logout/re-login")
        for path in ("/", "/teavpn/"):
            try:
                with client.open(base + path, timeout=15) as response:
                    assert response.status == 200
                    assert len(response.read()) > 50
            except urllib.error.HTTPError as error:
                print("Native web error " + path + ": " + error.read(12000).decode(errors="replace"), file=sys.stderr)
                raise AssertionError("Native web path failed: " + path + " (" + str(error.code) + ")")
        checks.append("root redirect and bundled UI served by real uhttpd")
        limitations = []
        try:
            with client.open(base + "/cgi-bin/luci/", timeout=15) as response:
                assert response.status == 200
            checks.append("LuCI page served")
        except urllib.error.HTTPError as error:
            body = error.read(12000).decode(errors="replace")
            board_missing = not core.ubus("system", "board", check=False)
            if error.code != 500 or not board_missing or "left-hand side expression is null" not in body:
                raise
            # LuCI's unmodified bootstrap header dereferences system.board.
            # This container intentionally has no procd/init or fake system bus.
            limitations.append("LuCI dispatcher HTTP500 in no-init container: procd system.board is absent; full LuCI boot requires hardware/VM validation")
        digests = {name: hashlib.sha256((Path("/usr/lib/teavpn") / name).read_bytes()).hexdigest() for name in ("core.py", "api.py", "engine.py")}
        print(json.dumps({"result": "passed", "python": sys.version.split()[0], "checks": checks, "limitations": limitations, "runtime_sha256": digests, "network": "Docker --network=none", "cloud_contacted": False}, ensure_ascii=False, indent=2))
    except BaseException:
        for name in ("ubusd", "rpcd", "uhttpd"):
            logfile = Path("/tmp/teavpn-smoke-" + name + ".log")
            if logfile.exists():
                print(name + ": " + logfile.read_text(errors="replace")[-4000:], file=sys.stderr)
        raise
    finally:
        for daemon in reversed(daemons):
            daemon.terminate()
        for daemon in reversed(daemons):
            try:
                daemon.wait(timeout=3)
            except subprocess.TimeoutExpired:
                daemon.kill()
        for log in logs:
            log.close()


if __name__ == "__main__":
    main()
