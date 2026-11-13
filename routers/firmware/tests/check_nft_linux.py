#!/usr/bin/env python3
"""Manual real-nft check: run ONLY in a disposable Docker network namespace.

docker run --rm --network=none --cap-add NET_ADMIN --read-only --tmpfs /tmp \
  -e TEAVPN_NFT_ISOLATED=1 \
  -v "$PWD/routers/firmware/package/files/usr/lib/teavpn:/runtime:ro" \
  -v "$PWD/routers/firmware/tests/check_nft_linux.py:/check.py:ro" \
  teavpn-nft-check:local python3 /check.py

The image needs python3, nftables and iproute2. Never pass --network=host.
This script is intentionally excluded from unittest discovery.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def run(args, data=None):
    result = subprocess.run(args, input=data, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(" ".join(args) + " failed:\n" + result.stderr)
    return result.stdout


def main():
    if os.environ.get("TEAVPN_NFT_ISOLATED") != "1" or not Path("/runtime/engine.py").is_file():
        raise RuntimeError("Requires the documented disposable Docker invocation; do not run on a router or host")
    interfaces = json.loads(run(["ip", "-j", "link", "show"]))
    kernel_tunnels = {"tunl0", "gre0", "gretap0", "erspan0", "ip_vti0", "ip6_vti0", "sit0", "ip6tnl0", "ip6gre0"}
    if any(interface["ifname"] != "lo" and (interface["ifname"] not in kernel_tunnels or "UP" in interface["flags"])
           for interface in interfaces) or json.loads(run(["ip", "-j", "route", "show", "default"])):
        raise RuntimeError("Refusing attached network namespace; use --network=none")
    sys.path.insert(0, "/runtime")
    import core
    import engine

    print(run(["nft", "--version"]).strip(), flush=True)
    print(run(["uname", "-r"]).strip(), flush=True)
    for intercept in (False, True):
        run(["nft", "-c", "-f", "-"], engine.nft_rules("br-lan", intercept))
        print("PASS nft -c, intercept=" + str(intercept), flush=True)
    for captive in (False, True):
        rules = engine.nft_rules("br-teavpn", intercept=not captive,
                                 lease_seconds=None if captive else 300,
                                 portal={"enabled": captive, "supported": True},
                                 garden=["31.130.128.100"] if captive else [], garden_seconds=300)
        run(["nft", "-c", "-f", "-"], rules)
        print("PASS nft -c, subscription portal=" + str(captive), flush=True)

    # Independent objects must survive every TeaVPN update and cleanup.
    run(["nft", "-f", "-"], "table inet teavpn_test_sentinel {\n chain keep {\n  type filter hook forward priority 100; policy accept;\n  counter accept\n }\n}\n")
    run(["ip", "rule", "add", "priority", "11001", "fwmark", "0x1234", "table", "22001"])
    run(["ip", "route", "replace", "local", "0.0.0.0/0", "dev", "lo", "table", "22001"])
    with tempfile.TemporaryDirectory() as temporary:
        engine.RUN = core.RUN = Path(temporary)
        core.lan_device = lambda: "br-lan"
        core.vpn_device = lambda: "br-teavpn"
        engine.firewall(True, intercept=False, portal={"enabled": False})
        guard = run(["nft", "list", "table", "inet", "teavpn"])
        assert "tproxy" not in guard and "drop" in guard
        print("PASS install drop guard", flush=True)
        engine.firewall(True, intercept=True, portal={"enabled": False})
        capture = run(["nft", "list", "table", "inet", "teavpn"])
        assert "tproxy" in capture
        rules = json.loads(run(["ip", "-j", "rule", "show"]))
        assert any(str(rule.get("priority")) == engine.PRIORITY and str(rule.get("table")) == engine.TABLE for rule in rules)
        print("PASS install TPROXY and policy routes", flush=True)
        engine.firewall(True, intercept=True, portal={"enabled": False})
        rules = json.loads(run(["ip", "-j", "rule", "show"]))
        assert len([rule for rule in rules if str(rule.get("priority")) == engine.PRIORITY]) == 1
        print("PASS idempotent owned rule", flush=True)
        engine.firewall(False)
        tables = run(["nft", "list", "tables"])
        assert "table inet teavpn\n" not in tables
        assert "table inet teavpn_test_sentinel" in tables
        rules = json.loads(run(["ip", "-j", "rule", "show"]))
        assert not any(str(rule.get("priority")) == engine.PRIORITY for rule in rules)
        assert any(str(rule.get("priority")) == "11001" for rule in rules)
        assert json.loads(run(["ip", "-j", "route", "show", "table", "22001"]))
        assert not json.loads(run(["ip", "-j", "route", "show", "table", engine.TABLE]))
        print("PASS cleanup preserves unrelated nft table, policy rule and route", flush=True)


if __name__ == "__main__":
    main()
