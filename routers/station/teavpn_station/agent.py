"""Sequential typed jobs, private journals and explicit local inventory scope."""
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import re
import uuid

from . import StationError, VERSION
from . import private, readiness
from .client import FleetClient


def identity(config):
    platform = config.get("platform")
    name = config.get("name")
    if platform not in ("macos", "windows") or not isinstance(name, str) or not 1 <= len(name) <= 96 or any(ord(c) < 32 for c in name):
        raise StationError("STATION_IDENTITY_INVALID")
    return {"platform": platform, "name": name, "firmware_version": VERSION}


def validate_job(job):
    if not isinstance(job, dict) or set(job) - {"id", "action", "parameters", "router_id", "lease_token", "expires_at"}:
        raise StationError("JOB_ENVELOPE_INVALID")
    readiness.identifier(job.get("id"))
    readiness.identifier(job.get("router_id"))
    if job.get("action") not in ("inspect", "prepare"):
        raise StationError("JOB_ACTION_FORBIDDEN")
    params = job.get("parameters", {})
    allowed = {"expected_identity"} | ({"release_id"} if job["action"] == "prepare" else set())
    if not isinstance(params, dict) or set(params) - allowed:
        raise StationError("JOB_PARAMETERS_FORBIDDEN")
    if "release_id" in params:
        readiness.identifier(params["release_id"])
    if not isinstance(job.get("lease_token"), str) or not re.fullmatch(r"[A-Za-z0-9_.-]{16,512}", job["lease_token"]):
        raise StationError("JOB_LEASE_INVALID")
    try:
        deadline = datetime.fromisoformat(job["expires_at"].replace("Z", "+00:00"))
        seconds = (deadline - datetime.now(timezone.utc)).total_seconds()
        if not 0 < seconds <= 3600:
            raise ValueError()
    except (KeyError, TypeError, AttributeError, ValueError):
        raise StationError("JOB_LEASE_INVALID") from None
    return params


class Agent:
    def __init__(self, home, config, client=None):
        self.home = private.directory(home)
        self.config = config
        readiness.local_targets(config)
        identity(config)
        self.client = client or FleetClient(config["fleet_origin"], config.get("agent_token"))
        self.boot_id = str(uuid.uuid4())

    def enroll(self, code):
        if not isinstance(code, str) or not 8 <= len(code) <= 256 or any(ord(c) < 32 for c in code):
            raise StationError("ENROLLMENT_CODE_INVALID")
        reply = self.client.post("/agent/enroll", {"enrollment_code": code, "kind": "station", "identity": identity(self.config)})
        agent_id, token = reply.get("agent_id"), reply.get("agent_token")
        readiness.identifier(agent_id)
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{24,512}", token):
            raise StationError("FLEET_ENROLLMENT_REPLY_INVALID")
        self.config.update(agent_id=agent_id, agent_token=token)
        private.write_json(self.home / "config.json", self.config)
        self.client.token = token
        return agent_id

    def execute(self, job):
        params = validate_job(job)
        if job["router_id"] not in readiness.local_targets(self.config):
            return {"lease_token": job["lease_token"], "status": "failed", "result": {
                "prepared": False, "backup_verified": False, "manual_required": True,
                "local_route_verified": False, "error_code": "ROUTER_NOT_IN_LOCAL_SCOPE", "station_state": "blocked"}}
        journal = self.home / "jobs" / (job["id"] + ".json")
        if journal.exists():
            cached = private.read_json(journal)
            if cached.get("router_id") != job["router_id"] or cached.get("action") != job["action"]:
                raise StationError("JOB_ID_REUSED")
            if cached.get("state") == "finished":
                # A reporting retry may have a renewed lease; never rerun the task.
                return {**cached["outcome"], "lease_token": job["lease_token"]}
            raise StationError("PREVIOUS_JOB_OUTCOME_UNKNOWN")
        private.write_json(journal, {"state": "running", "router_id": job["router_id"], "action": job["action"]})
        try:
            value = readiness.inspect(self.home, self.config, job["router_id"], expected=params.get("expected_identity"),
                                      prepare=job["action"] == "prepare", release_id=params.get("release_id"))
            outcome = {"status": "succeeded", "result": value}
        except StationError as exc:
            outcome = {"status": "failed", "result": {"prepared": False, "backup_verified": False, "manual_required": True,
                        "local_route_verified": False, "station_state": "blocked", "error_code": exc.code}}
        private.write_json(journal, {"state": "finished", "router_id": job["router_id"], "action": job["action"], "outcome": outcome})
        return {**outcome, "lease_token": job["lease_token"]}

    def cycle(self):
        self.client.post("/agent/heartbeat", {"boot_id": self.boot_id, "capabilities": ["inspect", "prepare"], "identity": identity(self.config)})
        outbox = private.directory(self.home / "outbox")
        # Claim does not redeliver an active lease. Retry durable result delivery
        # before asking for another task, including a lost HTTP acknowledgement.
        pending = sorted(outbox.glob("*.json"))
        if pending:
            expired = False
            for path in pending:
                receipt = private.read_json(path)
                job_id = readiness.identifier(path.stem)
                try:
                    self.client.post("/agent/jobs/" + job_id + "/result", receipt["outcome"])
                except StationError as exc:
                    if exc.http_status != 409:
                        raise
                    # The server owns lease expiry. Drop only delivery state;
                    # keep the completed execution journal for any new lease.
                    expired = True
                path.unlink()
            return "expired_result_lease" if expired else "reported"
        reply = self.client.post("/agent/jobs/claim", {})
        job = reply.get("job")
        if job is None:
            return "idle"
        try:
            outcome = self.execute(job)
        except StationError as exc:
            # Reject malformed envelopes locally. Do not reflect untrusted ids/tokens.
            return exc.code
        pending_path = outbox / (job["id"] + ".json")
        private.write_json(pending_path, {"outcome": outcome})
        self.client.post("/agent/jobs/" + job["id"] + "/result", outcome)
        pending_path.unlink()
        self.write_view()
        return outcome["status"]

    def write_view(self):
        """Offline setup view. No listener, external assets or embedded credentials."""
        rows = []
        for router_id in readiness.local_targets(self.config):
            path = self.home / "devices" / router_id / "readiness.json"
            state = private.read_json(path).get("station_state", "not_inspected") if path.exists() else "not_inspected"
            rows.append("<tr><td>" + html.escape(router_id) + "</td><td>" + html.escape(state) + "</td><td>Только проверка и подготовка</td></tr>")
        content = """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TeaVPN Station</title><style>body{font:16px -apple-system,Segoe UI,sans-serif;max-width:960px;margin:48px auto;padding:0 24px;background:#f5f7fb;color:#243247}main{background:white;padding:32px;border-radius:16px}h1{margin-top:0}p{line-height:1.6}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:14px;border-bottom:1px solid #e5eaf3}button{padding:12px;background:#247cff;color:white;border:0;border-radius:8px}</style>
<main><h1>TeaVPN Station</h1><p>Локальная станция подготовки роутеров. Соединение с центром только исходящее по HTTPS.</p>
<p><b>Автоматическая первая прошивка не включена.</b> Inspect проверяет подключение и устройство. Prepare создаёт личную папку и список требований; запись NAND выполняется только отдельным проверенным драйвером и оператором у компьютера.</p>
<table><thead><tr><th>Роутер в учёте</th><th>Состояние</th><th>Доступные действия</th></tr></thead><tbody>""" + "".join(rows) + """</tbody></table><p>Пароли, IP роутеров, SSH-ключи и резервные копии в центр не отправляются. Эта страница читается с диска; для актуальных данных обновите её.</p><button onclick="location.reload()">Обновить страницу</button></main></html>"""
        # Use the same atomic private writer, then a local HTML extension.
        target = self.home / "status.html"
        if target.is_symlink():
            raise StationError("PRIVATE_PATH_SYMLINK")
        import os, tempfile
        descriptor, name = tempfile.mkstemp(dir=self.home, prefix=".status-")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                private.protect(Path(name))
                stream.write(content)
            os.replace(name, target)
            private.protect(target)
        finally:
            Path(name).unlink(missing_ok=True)
        return target
