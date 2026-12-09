"""Bounded, explicitly authorized support commands. No listening network port."""
import json
import os
import re
import selectors
import signal
import subprocess
import time

import core

LIMIT = 32768


def redact(value):
    secrets = set()
    def visit(item, key=""):
        if isinstance(item, dict):
            for k, v in item.items():
                visit(v, k)
        elif isinstance(item, list):
            for v in item:
                visit(v, key)
        elif isinstance(item, str) and len(item) >= 4 and any(s in key.lower() for s in ("password", "token", "secret", "private", "psk", "uuid")):
            secrets.add(item)
    for path in core.CONFIG.glob("*.json"):
        try:
            if path.stat().st_size <= 262144:
                visit(json.loads(path.read_text()))
        except (OSError, ValueError):
            pass
    try:
        wireless = (__import__("pathlib").Path("/etc/config/wireless")).read_text()
        secrets.update(re.findall(r"option\s+key\s+['\"]([^'\"]+)['\"]", wireless))
    except OSError:
        pass
    for secret in sorted(secrets, key=len, reverse=True):
        value = value.replace(secret, "[скрыто]")
    value = re.sub(r"(?:tvfm_|tven_|tvfl_|tvrd_|tvpd_)[A-Za-z0-9_-]+", "[скрыто]", value)
    value = re.sub(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", "[скрыто]", value)
    value = re.sub(r"\$(?:1|2[aby]?|5|6|y)\$[^\s:'\"]+", "[скрыто]", value)
    # Terminal escape sequences must never reach the browser's transcript.
    return "".join(c for c in value if c in "\n\t" or (ord(c) >= 32 and ord(c) != 127))[:LIMIT]


def run_command(command, timeout=15):
    if not isinstance(command, str) or not 1 <= len(command) <= 2048 or "\x00" in command:
        raise ValueError("Invalid support command")
    timeout = max(0.1, min(15, timeout))
    child = subprocess.Popen(["/bin/sh", "-c", command], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                             env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LANG": "C", "TERM": "dumb"})
    captured = bytearray()
    truncated = False
    timed_out = False
    deadline = time.monotonic() + timeout
    poller = selectors.DefaultSelector()
    poller.register(child.stdout, selectors.EVENT_READ)
    try:
        while poller.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            for key, _ in poller.select(min(remaining, 0.1)):
                chunk = os.read(key.fileobj.fileno(), 4096)
                if not chunk:
                    poller.unregister(key.fileobj)
                    continue
                capacity = LIMIT - len(captured)
                captured.extend(chunk[:capacity])
                truncated = truncated or len(chunk) > capacity
        if child.poll() is None and not timed_out:
            try:
                child.wait(timeout=max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                timed_out = True
    finally:
        # Commands cannot leave detached background jobs after their lease.
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait(timeout=2)
        child.stdout.close()
        poller.close()
    return {"output": redact(captured.decode("utf-8", "replace")), "exit_code": child.returncode,
            "timed_out": timed_out, "truncated": truncated}


def cycle(agent, registration):
    response = agent.cloud("/support/claim", {}, registration["agent_token"])
    item = response.get("command")
    if item is None:
        return False
    deadline = core.timestamp(item.get("expires_at"))
    if (item.get("router_id") != registration["router_id"] or not deadline or deadline <= time.time()
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", item.get("id", ""))
            or not re.fullmatch(r"tvfl_[A-Za-z0-9_-]{43}", item.get("lease_token", ""))):
        raise ValueError("Invalid console lease")
    with core.lock("fleet-enrollment"):
        current = agent.credentials()
        if not current or current.get("disabled") or current.get("agent_token") != registration["agent_token"]:
            raise ValueError("Management revoked")
        receipts = core.read_json(core.RUN / "support-receipts.json", {})
        result = receipts.get(item["id"])
        if result is None:
            # A lost result is replayable; a command with unknown outcome is not.
            receipts[item["id"]] = {"output": "Исход предыдущего запуска неизвестен", "exit_code": 125, "timed_out": False, "truncated": False}
            core.write_json(core.RUN / "support-receipts.json", dict(list(receipts.items())[-20:]))
            remaining = deadline - time.time() - 3
            if remaining <= 0:
                return True
            result = run_command(item["command"], min(15, remaining))
            receipts[item["id"]] = result
            core.write_json(core.RUN / "support-receipts.json", dict(list(receipts.items())[-20:]))
        agent.cloud("/support/commands/" + item["id"] + "/result", {"lease_token": item["lease_token"], **result}, registration["agent_token"])
    return True


def diagnostic_text():
    pieces = []
    for label, args in [("WAN", ["ubus", "call", "network.interface.wan", "status"]),
                        ("Маршруты", ["ip", "route", "show"]),
                        ("Правила маршрутизации", ["ip", "rule", "show"]),
                        ("Службы TeaVPN", ["ubus", "call", "service", "list", '{"name":"teavpn"}']),
                        ("Журнал TeaVPN", ["logread", "-e", "teavpn"])]:
        try:
            # The same bounded runner also limits a very large logread stream.
            import shlex
            data = run_command(shlex.join(args), 2)
            pieces.append(label + ":\n" + data["output"][-2500:])
        except (OSError, ValueError):
            pieces.append(label + ": недоступно")
    for name in ("status.json", "worker-state.json", "fleet-status.json"):
        try:
            value = core.read_json(core.RUN / name, {})
            pieces.append(name + ": " + redact(json.dumps(value, ensure_ascii=False))[:1500])
        except core.Error:
            pass
    return redact("\n\n".join(pieces))[:12000]
