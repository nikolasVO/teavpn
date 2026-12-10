"""Logging minimisation must preserve paid access, routing and quota settings."""
import json

from privacy_node_logs import candidate, LOG


def test_logging_only_candidate_preserves_all_non_logging_configuration():
    original = {"log": {"access": "/var/log/xray/access.log", "dnsLog": True},
        "api": {"services": ["StatsService", "HandlerService"]}, "stats": {},
        "policy": {"levels": {"0": {"statsUserUplink": True, "statsUserDownlink": True}}},
        "inbounds": [{"settings": {"clients": [{"id": "synthetic-paid", "email": "synthetic"}]}}],
        "routing": {"rules": [{"outboundTag": "paid-route"}]}, "outbounds": [{"tag": "paid-route"}]}
    result = json.loads(candidate(json.dumps(original).encode()))
    assert result.pop("log") == LOG
    assert result == {key: value for key, value in original.items() if key != "log"}
    assert json.loads(candidate(candidate(json.dumps(original).encode())))["log"] == LOG
