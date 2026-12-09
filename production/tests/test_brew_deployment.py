"""BREW release boundaries and rollback to a release without the game API."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy/teavpn"))
import deploy_brew_release as deploy


def manifest(payload):
    files = {path.relative_to(payload).as_posix(): deploy.base.digest(path)
             for path in payload.rglob("*.py")}
    (payload / "manifest.json").write_text(json.dumps({"schema_version": 1, "files": files}))


def test_payload_rejects_unrelated_admin_code_even_with_valid_hashes(tmp_path):
    for name in deploy.base.REQUIRED | deploy.GAME_FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# synthetic reviewed overlay\n")
    manifest(tmp_path)
    assert len(deploy.validate_payload(tmp_path)["files"]) == 16
    (tmp_path / "api/routes/admin_console.py").write_text("# unrelated work\n")
    manifest(tmp_path)
    with pytest.raises(ValueError, match="Only the public TEA BREW"):
        deploy.validate_payload(tmp_path)


@pytest.mark.parametrize("failure", [False, True])
def test_rollback_checks_previous_api_without_requiring_new_brew_routes(monkeypatch, failure):
    visited = []
    def old_restore(metadata):
        assert deploy.base.check_api is deploy.original_check
        visited.append(metadata)
        if failure:
            raise RuntimeError("Synthetic old-release readiness failure")
        return "restored"
    monkeypatch.setattr(deploy, "original_restore", old_restore)
    monkeypatch.setattr(deploy.base, "check_api", deploy.check_api)
    if failure:
        with pytest.raises(RuntimeError, match="readiness failure"):
            deploy.restore({"previous": "synthetic"})
    else:
        assert deploy.restore({"previous": "synthetic"}) == "restored"
    assert len(visited) == 1
    assert deploy.base.check_api is deploy.check_api


@pytest.mark.parametrize("bad", [None, "public_state", "cached_state", "missing_provider"])
def test_candidate_checks_require_protected_uncached_game_routes(monkeypatch, bad):
    monkeypatch.setattr(deploy, "original_check", lambda address, paths: {"health": True})
    monkeypatch.setattr(deploy, "functional_check", lambda address: {"guest_taps": 3})
    def request(address, path):
        headers = {"Cache-Control": "no-store"}
        if path.endswith("/auth/providers"):
            values = {key: {"enabled": False} for key in ["apple", "email_otp", "telegram"]}
            if bad == "missing_provider":
                values.pop("apple")
            return 200, json.dumps(values), headers
        if path.endswith("/state"):
            if bad == "public_state":
                return 200, "{}", headers
            if bad == "cached_state":
                headers = {}
        return 401, "{}", headers
    monkeypatch.setattr(deploy.base, "request", request)
    if bad:
        with pytest.raises(RuntimeError):
            deploy.check_api("http://synthetic", {})
    else:
        assert deploy.check_api("http://synthetic", {})["brew_auth_checks"] == 5
