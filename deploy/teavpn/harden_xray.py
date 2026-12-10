#!/usr/bin/env python3
"""Apply an isolated, validated Xray configuration with a private rollback copy."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

PRIVATE_TARGETS = ["0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/4", "240.0.0.0/4", "::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8"]


def prepare_routing_api(config):
    """Prepare an ingress for fail-closed route replacement, once at startup.

    Xray 26.3.27 rebuilds routing incrementally. Its default outbound must be
    blackhole so a concurrent request cannot escape while the rule list is empty.
    Rule fingerprints let the helper verify the complete, ordered runtime list.
    """
    data = deepcopy(config)
    outbounds = data.get('outbounds', [])
    block = [item for item in outbounds if item.get('tag') == 'block']
    if len(block) != 1 or block[0].get('protocol') != 'blackhole':
        raise ValueError('Ingress requires one blackhole outbound')
    data['outbounds'] = block + [item for item in outbounds if item.get('tag') != 'block']
    api = data.get('api', {})
    local = any(item.get('tag') == 'api-in' and item.get('listen') == '127.0.0.1'
                and item.get('port') == 10085 for item in data.get('inbounds', []))
    if local and api.get('tag') == 'api' and isinstance(api.get('services'), list):
        if 'RoutingService' not in api['services']:
            api['services'].append('RoutingService')
    for index, rule in enumerate(data.get('routing', {}).get('rules', [])):
        if not rule.get('ruleTag') or rule['ruleTag'].startswith('teavpn-hot-'):
            content = {key: value for key, value in rule.items() if key != 'ruleTag'}
            digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:20]
            rule['ruleTag'] = 'teavpn-hot-' + str(index) + '-' + digest
    return data


def harden(config):
    data = deepcopy(config)
    # Domain histories are unnecessary for StatsService byte counters. Explicit
    # "none" also prevents Xray's default stdout/journal access logging.
    data['log'] = {'access': 'none', 'error': 'none', 'loglevel': 'none', 'dnsLog': False}
    if not any(o.get("tag") == "block" for o in data.setdefault("outbounds", [])):
        data["outbounds"].append({"tag": "block", "protocol": "blackhole"})
    routing = data.setdefault("routing", {})
    routing["domainStrategy"] = "IPOnDemand"
    rules = [r for r in routing.get("rules", []) if r.get("ruleTag") != "teavpn-private-isolation"]
    api = [r for r in rules if r.get("inboundTag") == ["api-in"]]
    routing["rules"] = api + [{"ruleTag": "teavpn-private-isolation", "type": "field", "ip": PRIVATE_TARGETS, "outboundTag": "block"}] + [r for r in rules if r not in api]
    return data


def main():
    os.umask(0o077)
    target = Path("/usr/local/etc/xray/config.json")
    if not target.exists():
        print(json.dumps({"changed": False, "reason": "no-xray-config"}))
        return
    previous = target.read_bytes()
    current = json.loads(previous)
    hardened = harden(current)
    if hardened == current:
        target.chmod(0o600)
        print(json.dumps({"changed": False, "already_isolated": True}))
        return
    backups = Path("/var/backups/teavpn/xray")
    backups.mkdir(parents=True, exist_ok=True, mode=0o700)
    rollback = backups / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    rollback.write_bytes(previous)
    rollback.chmod(0o600)
    fd, filename = tempfile.mkstemp(prefix=".validated-", suffix=".json", dir=target.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(hardened, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        test = subprocess.run(["/usr/local/bin/xray", "run", "-test", "-config", filename], capture_output=True, timeout=20)
        if test.returncode:
            raise RuntimeError("Xray validation rejected candidate; original configuration kept")
        os.replace(filename, target)
        restart = subprocess.run(["systemctl", "restart", "xray"], capture_output=True, timeout=20)
        active = subprocess.run(["systemctl", "is-active", "--quiet", "xray"], capture_output=True, timeout=5)
        if restart.returncode or active.returncode:
            shutil.copyfile(rollback, target)
            target.chmod(0o600)
            subprocess.run(["systemctl", "restart", "xray"], capture_output=True, timeout=20)
            raise RuntimeError("Xray start failed; previous configuration restored")
        print(json.dumps({"changed": True, "validated": True, "active": True, "rollback": str(rollback)}))
    finally:
        Path(filename).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
