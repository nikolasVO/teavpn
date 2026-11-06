"""Credential/report isolation and cleanup for the operator live-check helper."""
import importlib.util
import json
from pathlib import Path
import stat
import subprocess
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "deploy/teavpn/check_router_live.py"
SPEC = importlib.util.spec_from_file_location("router_live_check_operator", SOURCE)
live = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(live)

CREDENTIALS = {"email": "synthetic@example.test", "password": "PRIVATE_TEST_PASSWORD"}
OUTBOUND = {"tag": "real-proxy", "protocol": "vless", "settings": {"vnext": [{"users": [{"id": "PRIVATE_UUID"}]}]},
            "streamSettings": {"network": "xhttp", "security": "tls"}}


class API:
    def __init__(self):
        self.calls = []
        self.revoked = False
        self.fail_exchange = self.fail_config = self.fail_cleanup = False
        self.access_type = "operator_test"
        self.exchanged = False

    def call(self, path, method="GET", body=None, token=None):
        self.calls.append((path, method, body, token))
        if path == "/auth/login-email":
            assert body == CREDENTIALS
            return {"token": "PRIVATE_USER_TOKEN"}
        if path.endswith("/account/clients"):
            return {"clients": [{"id": "private-slot-id", "access_type": self.access_type}]}
        if path.endswith("/account/devices"):
            return {"devices": []}
        if path.endswith("/pair/start"):
            return {"device_code": "PRIVATE_DEVICE_CODE", "user_code": "PRIVATE_USER_CODE"}
        if path.endswith("/pair/approve"):
            return {"device_id": "private-device-id"}
        if path.endswith("/pair/token"):
            if self.fail_exchange:
                raise live.CheckError("Synthetic exchange failure")
            if self.exchanged:
                raise live.ApiError(409, path)
            self.exchanged = True
            return {"status": "approved", "access_token": "PRIVATE_DEVICE_TOKEN"}
        if path.endswith("/state"):
            if self.revoked:
                raise live.ApiError(401, path)
            return {"countries": [{"code": "NL"}, {"code": "DE"}],
                    "subscription": {"status": "active", "plan_code": "max_test", "label": "Тестовый MAX", "expires_at": "2026-11-06T12:00:00Z"}}
        if "/config?country=" in path:
            if self.fail_config:
                raise live.CheckError("Synthetic configuration failure")
            return {"country": path.rsplit("=", 1)[1], "outbound": OUTBOUND}
        if method == "DELETE":
            if self.fail_cleanup:
                raise live.CheckError("Synthetic cleanup failure")
            self.revoked = True
            return {"status": "revoked"}
        raise AssertionError("Unexpected API call")


def test_live_check_pairs_probes_real_outbounds_and_revokes_without_reporting_private_data():
    api = API()
    countries = iter(("NL", "DE"))

    def probe(outbound):
        assert outbound is OUTBOUND
        return {"up": True, "https_status": "204", "egress_ip": "8.8.8.8", "observed_country": next(countries)}

    result = live.run_check(api, CREDENTIALS, probe=probe)
    assert result["passed"] is True
    assert result["cleanup"] == {"revoked": True, "method": "device_bearer", "revoked_token_rejected": True, "revoked_token_status": 401}
    assert result["device_code_replay_status"] == 409
    assert len([path for path, *_ in api.calls if path.endswith("/pair/start")]) == 1
    assert len(result["countries"]) == 2
    serialized = json.dumps(result)
    for private in ("PRIVATE_TEST_PASSWORD", "PRIVATE_USER_TOKEN", "PRIVATE_DEVICE_TOKEN", "PRIVATE_DEVICE_CODE", "PRIVATE_USER_CODE", "PRIVATE_UUID", "private-device-id", "private-slot-id", CREDENTIALS["email"]):
        assert private not in serialized


@pytest.mark.parametrize("failure", ["fail_exchange", "fail_config"])
def test_failure_still_revokes_the_temporary_binding(failure):
    api = API()
    setattr(api, failure, True)
    result = live.run_check(api, CREDENTIALS, probe=lambda outbound: pytest.fail("No tunnel should run"))
    assert result["passed"] is False
    assert result["cleanup"]["revoked"] is True
    assert api.revoked is True
    if failure == "fail_exchange":
        assert result["cleanup"]["method"] == "account_bearer"


def test_cleanup_failure_is_reported_as_failure_even_when_tunnel_passed():
    api = API()
    api.fail_cleanup = True
    result = live.run_check(api, CREDENTIALS, countries=("NL",), probe=lambda outbound: {"up": True, "observed_country": "NL"})
    assert result["passed"] is False
    assert result["cleanup"]["revoked"] is False


def test_a_paid_customer_slot_is_never_consumed_by_the_operator_check():
    api = API()
    api.access_type = "purchase"
    result = live.run_check(api, CREDENTIALS)
    assert result["passed"] is False
    assert not any("/pair/" in path for path, *_ in api.calls)


def test_country_mismatch_does_not_masquerade_as_a_successful_location_selection():
    result = live.run_check(API(), CREDENTIALS, countries=("NL",), probe=lambda outbound: {"up": True, "observed_country": "DE"})
    assert result["passed"] is False
    assert result["countries"][0]["country_match"] is False
    assert result["cleanup"]["revoked"] is True


def test_real_docker_probe_keeps_uuid_in_a_private_temporary_file_and_never_in_arguments(monkeypatch):
    config_path = []

    def run(arguments, **kwargs):
        mount = arguments[arguments.index("--mount") + 1]
        directory = Path(mount.split("source=", 1)[1].split(",target=", 1)[0])
        path = directory / "config.json"
        config_path.append(path)
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert "PRIVATE_UUID" in path.read_text()
        assert "PRIVATE_UUID" not in str(arguments)
        assert mount.endswith("readonly")
        assert "--publish" not in arguments and "-p" not in arguments
        return SimpleNamespace(returncode=0, stdout=json.dumps({"up": True, "stage": "complete", "https_status": "204", "egress_ip": "8.8.8.8", "observed_country": "NL"}))

    monkeypatch.setattr(live.subprocess, "run", run)
    result = live.tunnel_probe(OUTBOUND)
    assert result["up"] is True
    assert not config_path[0].exists(), "Private configuration must be removed after the container exits"


@pytest.mark.parametrize("recover", [True, False])
def test_arm_container_health_retries_are_bounded_and_report_only_failure_categories(monkeypatch, capsys, recover):
    calls = []
    process = Mock()

    def run(arguments, **kwargs):
        if arguments[0] == "/usr/bin/xray":
            return SimpleNamespace(returncode=0)
        if "generate_204" in arguments[-1]:
            calls.append("health")
            if recover and len(calls) == 2:
                return SimpleNamespace(returncode=0, stdout="204")
            return SimpleNamespace(returncode=7, stdout="000", stderr="PRIVATE_ERROR_DETAILS")
        return SimpleNamespace(returncode=0, stdout="ip=8.8.8.8\nloc=NL\n")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    monkeypatch.setattr(Path, "exists", lambda path: False)
    exec(live.CONTAINER_PROBE, {})
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["initial_failure"] == "connect_failed"
    assert report["health_attempts"] == (2 if recover else 3)
    assert report["up"] is recover
    assert "PRIVATE_ERROR_DETAILS" not in output
    process.terminate.assert_called_once()
