#!/usr/bin/env python3
"""Bounded, unprivileged OpenFlux test worker; its JSON protocol uses SSH stdin."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import resource
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

CONTEXT = "teavpn-openflux-lab-v1"
MAX_SECONDS = 180
MAX_LOG_BYTES = 8 * 1024 * 1024


def config_text(role, transport, directory, endpoint="", board_url="", direct_address=""):
    if role not in {"client", "exit"} or transport not in {"boards", "direct"}:
        raise ValueError("Unsupported lab role or transport")
    directory = str(directory)
    for value in (directory, endpoint, board_url, direct_address):
        if any(c in value for c in "\r\n\x00"):
            raise ValueError("Multiline configuration values are forbidden")
    lines = ["[Interface]", "Role = " + role,
             "EncryptionKeyFile = " + directory + "/session.key",
             "CookieStore = " + directory + "/cookies.json"]
    if role == "client":
        lines.extend(["Inbound = socks5", "Socks5 = " + endpoint])
    else:
        lines.append("Mode = l4")
    lines.extend(["", '[Transport "' + transport + '"]', "Priority = 100"])
    if transport == "boards":
        if not board_url:
            raise ValueError("A board URL is required")
        lines.append("URL = " + board_url)
    else:
        address = direct_address if role == "client" else endpoint
        if not address:
            raise ValueError("A direct address is required")
        lines.append(("Dial" if role == "client" else "Listen") + " = " + address)
    return "\n".join(lines) + "\n"


def command(binary, config):
    return [str(binary), "--config=" + str(config), "--negotiate",
            "--session-context=" + CONTEXT, "--max-packet-size=1500"]


def production_state():
    hashes = {}
    for name in ("/usr/local/etc/xray/config.json", "/etc/teavpn/manifest.json"):
        p = Path(name)
        if p.is_file():
            hashes[name] = hashlib.sha256(p.read_bytes()).hexdigest()
    services = {}
    for name in ("xray.service", "teavpn-expiry.timer"):
        result = subprocess.run(["systemctl", "is-active", name],
                                capture_output=True, text=True, timeout=10)
        services[name] = result.stdout.strip()
    return {"hashes": hashes, "services": services}


def emit(data):
    print(json.dumps(data), flush=True)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def stop_process(process):
    if process and process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)


def serve(base, request):
    if os.geteuid() != 0:
        raise ValueError("The SSH operator must be root to drop test privileges")
    if request.get("transport") not in {"direct", "boards"}:
        raise ValueError("Unsupported transport")
    if not re.fullmatch(r"[0-9a-f]{64}", request.get("key", "")):
        raise ValueError("Invalid session key")
    seconds = int(request.get("seconds", 120))
    if not 15 <= seconds <= MAX_SECONDS:
        raise ValueError("Invalid lifetime")
    binary = base / "openflux"
    if hashlib.sha256(binary.read_bytes()).hexdigest() != request.get("sha256"):
        raise ValueError("Remote binary checksum mismatch")
    before = production_state()
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=base))
    account = pwd.getpwnam("nobody")
    process = None
    log_path = run_dir / "exit.log"
    reason = "deadline"
    interrupted = [False]
    old_handlers = {}
    for signum in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        old_handlers[signum] = signal.signal(signum, lambda *_: interrupted.__setitem__(0, True))
    try:
        port = free_port() if request["transport"] == "direct" else None
        config = config_text("exit", request["transport"], run_dir,
                             "127.0.0.1:" + str(port) if port else "",
                             request.get("board_url", ""))
        for name, data in (("session.key", request["key"]), ("exit.conf", config)):
            p = run_dir / name
            p.write_text(data)
            p.chmod(0o600)
            os.chown(p, account.pw_uid, account.pw_gid)
        os.chown(run_dir, account.pw_uid, account.pw_gid)

        def drop_privileges():
            os.setgroups([])
            os.setgid(account.pw_gid)
            os.setuid(account.pw_uid)
            os.umask(0o077)
            os.nice(10)
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_LOG_BYTES, MAX_LOG_BYTES))
            resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
            resource.setrlimit(resource.RLIMIT_CPU, (90, 90))

        with log_path.open("w+b") as log:
            log_path.chmod(0o600)
            process = subprocess.Popen(command(binary, run_dir / "exit.conf"),
                cwd=run_dir, stdout=log, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, start_new_session=True, preexec_fn=drop_privileges,
                env={"PATH": "/usr/bin:/bin", "HOME": str(run_dir),
                     "GOMAXPROCS": "2", "GOMEMLIMIT": "128MiB"})
            emit({"event": "started", "port": port, "before": before,
                  "uid": account.pw_uid, "max_seconds": seconds})
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline and not interrupted[0]:
                if process.poll() is not None:
                    reason = "exit_stopped"
                    break
                status = Path("/proc") / str(process.pid) / "status"
                if status.exists():
                    rss = re.search(r"^VmRSS:\s+(\d+)", status.read_text(), re.M)
                    if rss and int(rss.group(1)) > 256 * 1024:
                        reason = "memory_limit"
                        break
                readable, _, _ = select.select([sys.stdin], [], [], 0.25)
                if readable:
                    # EOF also means the controlling SSH connection disappeared.
                    sys.stdin.readline()
                    reason = "controller_closed"
                    break
            if interrupted[0]:
                reason = "signal"
            stop_process(process)
            log.seek(0, os.SEEK_END)
            size = log.tell()
            log.seek(max(0, size - 65536))
            tail = log.read().decode("utf-8", errors="replace")
        after = production_state()
        shutil.rmtree(run_dir)
        emit({"event": "finished", "reason": reason,
              "exit_code": process.returncode, "after": after,
              "production_unchanged": before == after, "cleanup_confirmed": True,
              "private_log": tail})
    finally:
        stop_process(process)
        if run_dir.exists():
            shutil.rmtree(run_dir)
        for signum, handler in old_handlers.items():
            signal.signal(signum, handler)


def main():
    os.umask(0o077)
    base = Path(__file__).resolve().parent
    if not re.fullmatch(r"/var/tmp/teavpn-openflux-lab-[0-9a-f]{16}", str(base)):
        raise ValueError("Unexpected remote lab directory")
    if len(sys.argv) == 2 and sys.argv[1] == "inspect":
        emit({"state": production_state(), "binary_sha256":
              hashlib.sha256((base / "openflux").read_bytes()).hexdigest()})
        return
    line = sys.stdin.readline(65537)
    if len(line) > 65536 or not line.endswith("\n"):
        raise ValueError("Invalid control request")
    serve(base, json.loads(line))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Requests and upstream errors may contain board links or cookies.
        emit({"event": "error", "message": "Remote lab worker failed; inspect private diagnostics"})
        sys.exit(1)
