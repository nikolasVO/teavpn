"""Server-side isolation shared by deployment and the provisioning writer."""
from copy import deepcopy

PRIVATE_TARGETS = [
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
    "224.0.0.0/4", "240.0.0.0/4", "::/128", "::1/128",
    "fc00::/7", "fe80::/10", "ff00::/8",
]


def isolate_client_targets(config):
    result = deepcopy(config)
    outbounds = result.setdefault("outbounds", [])
    if not any(o.get("tag") == "block" for o in outbounds):
        outbounds.append({"tag": "block", "protocol": "blackhole"})
    routing = result.setdefault("routing", {})
    routing["domainStrategy"] = "IPOnDemand"
    rules = [r for r in routing.get("rules", []) if r.get("ruleTag") != "teavpn-private-isolation"]
    api_rules = [r for r in rules if r.get("inboundTag") == ["api-in"]]
    other_rules = [r for r in rules if r not in api_rules]
    routing["rules"] = api_rules + [{
        "ruleTag": "teavpn-private-isolation", "type": "field",
        "ip": PRIVATE_TARGETS, "outboundTag": "block",
    }] + other_rules
    return result
