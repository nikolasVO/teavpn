"""Keep deployed domain collection while adding registry-aware node retirement."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

OPS = Path(__file__).resolve().parents[2] / "deploy" / "teavpn"
sys.path.insert(0, str(OPS))

import node_control
import xray_control


def access_line(host, second="01", port=443):
    return (f"2026/11/06 23:00:{second}.123 from 192.0.2.1:30001 "
            f"accepted tcp:{host}:{port} [in >> out] email: ABCDEF12_test\n")


def log_files(tmp_path, monkeypatch):
    # Parser compatibility is retained only for an explicitly opted-in legacy node.
    monkeypatch.setenv('TEAVPN_LEGACY_DNS_HISTORY_ENABLED', 'true')
    log = tmp_path / "access.log"
    state = tmp_path / "state" / "offset.json"
    monkeypatch.setattr(node_control, "ACCESS_LOG", log)
    monkeypatch.setattr(node_control, "DOMAIN_STATE", state)
    return log, state


def test_domains_aggregates_incrementally_and_keeps_partial_line(tmp_path, monkeypatch):
    log, state = log_files(tmp_path, monkeypatch)
    data = (access_line("EXAMPLE.COM.") + access_line("example.com", "02")
            + access_line("192.0.2.2") + access_line("dns.example", port=53))
    partial = access_line("next.example", "03").rstrip("\n")
    log.write_text(data + partial)
    first = node_control.dispatch({"action": "domains"})
    assert first == {"pairs": [["abcdef12", "example.com", 2,
                                "2026-11-06 23:00:01", "2026-11-06 23:00:02"]], "lines": 2}
    assert json.loads(state.read_text())["offset"] == len(data.encode())
    assert node_control.domains() == {"pairs": [], "lines": 0}
    with log.open("a") as handle:
        handle.write("\n")
    assert node_control.domains()["pairs"][0][:3] == ["abcdef12", "next.example", 1]
    assert json.loads(state.read_text())["offset"] == log.stat().st_size


def test_domains_restarts_after_rotation_or_truncation(tmp_path, monkeypatch):
    log, state = log_files(tmp_path, monkeypatch)
    log.write_text(access_line("previous.example") * 2)
    assert node_control.domains()["lines"] == 2
    log.write_text(access_line("short.example"))
    assert node_control.domains()["pairs"][0][1] == "short.example"
    log.rename(tmp_path / "rotated.log")
    log.write_text(access_line("rotated.example"))
    assert node_control.domains()["pairs"][0][1] == "rotated.example"


def test_node_health_preserves_existing_services_and_checks_expiry(monkeypatch):
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(stdout="active\n")
    monkeypatch.setattr(node_control.subprocess, "run", run)
    states = node_control.dispatch({"action": "health"})
    assert set(states) == {"xray", "nginx", "hysteria-server", "teavpn-expiry.timer"}
    assert all(value == "active" for value in states.values())
    assert all(command[:2] == ["systemctl", "is-active"] for command in calls)


@pytest.mark.parametrize("timeout", [None, 10])
def test_remote_preserves_regular_timeout_and_supports_fast_retirement(monkeypatch, timeout):
    seen = {}
    def run(command, **kwargs):
        seen.update(command=command, **kwargs)
        return SimpleNamespace(returncode=0, stdout='{"ready":true}')
    monkeypatch.setattr(xray_control.subprocess, "run", run)
    options = {} if timeout is None else {"timeout": timeout}
    assert xray_control.remote({"host": "192.0.2.5", "name": "TEST"}, {"action": "health"}, **options)["ready"]
    assert seen["timeout"] == (120 if timeout is None else 10)
    assert "StrictHostKeyChecking=yes" in seen["command"]
    assert json.loads(seen["input"]) == {"action": "health"}


def controller_fixture(tmp_path, monkeypatch, action):
    nodes = [{"name": "OLD", "host": "192.0.2.1"}, {"name": "LIVE", "host": "192.0.2.2"}]
    (tmp_path / "nodes.json").write_text(json.dumps(nodes))
    (tmp_path / "public-nodes.json").write_text(json.dumps({"retired_hosts": ["192.0.2.1"]}))
    def mapped_path(value):
        if value.startswith(("/etc/teavpn/", "/var/lib/teavpn-control/")):
            return tmp_path / Path(value).name
        return Path(value)
    monkeypatch.setattr(xray_control, "Path", mapped_path)
    monkeypatch.setattr(xray_control, "open", lambda *args, **kwargs: (tmp_path / "controller.lock").open("w"), raising=False)
    monkeypatch.setattr(xray_control.sys, "argv", ["teavpn-xray-control", action])
    return nodes


def test_domain_collection_remains_best_effort_and_skips_retired_nodes(tmp_path, monkeypatch, capsys):
    controller_fixture(tmp_path, monkeypatch, "domains")
    seen = []
    def remote(node, request, timeout):
        seen.append((node["name"], request, timeout))
        raise TimeoutError("test failure")
    monkeypatch.setattr(xray_control, "remote", remote)
    monkeypatch.setattr(xray_control.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout='{"pairs":[],"lines":0}'))
    xray_control.main()
    result = json.loads(capsys.readouterr().out)
    assert set(result) == {"TW", "LIVE"}
    assert result["LIVE"] == {"ready": False, "error": "TimeoutError"}
    assert seen == [("LIVE", {"action": "domains"}, 120)]


def test_retirement_drains_only_retired_remote_without_installing_clients(tmp_path, monkeypatch, capsys):
    controller_fixture(tmp_path, monkeypatch, "drain")
    seen = []
    def remote(node, request, timeout):
        seen.append((node["name"], request, timeout))
        return {"ready": True}
    def no_local_run(*args, **kwargs):
        pytest.fail("Retirement must not call the primary node helper")
    monkeypatch.setattr(xray_control, "remote", remote)
    monkeypatch.setattr(xray_control.subprocess, "run", no_local_run)
    xray_control.main()
    assert seen == [("OLD", {"action": "sync", "clients": []}, 10)]
    assert json.loads(capsys.readouterr().out) == {"OLD": {"ready": True}}


def test_regular_node_failure_still_fails_command(tmp_path, monkeypatch, capsys):
    controller_fixture(tmp_path, monkeypatch, "health")
    monkeypatch.setattr(xray_control.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="{}"))
    def failed_remote(*args, **kwargs):
        raise TimeoutError("test failure")
    monkeypatch.setattr(xray_control, "remote", failed_remote)
    with pytest.raises(SystemExit) as error:
        xray_control.main()
    assert error.value.code == 1
    assert json.loads(capsys.readouterr().out)["LIVE"]["error"] == "TimeoutError"
