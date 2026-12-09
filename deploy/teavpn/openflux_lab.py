#!/usr/bin/env python3
"""Isolated OpenFlux PC/server lab. Never imports production environments."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import select
import shlex
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit

try:
    from . import openflux_lab_remote as worker
except ImportError:
    import openflux_lab_remote as worker

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "artifacts/openflux-lab"
PRIVATE = LAB / "private"
ENV = ROOT / ".env.openflux.local"
MANIFEST = Path(__file__).with_name("openflux-lab-release.json")


class LabError(Exception):
    pass


def write_private(path, content):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(content)
    path.chmod(0o600)


def json_file(path, data):
    write_private(path, json.dumps(data, indent=2) + "\n")


def board_settings(path=ENV):
    values = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name, separator, value = line.partition("=")
            if not separator or name not in {"OPENFLUX_BOARDS_URL", "OPENFLUX_BOARDS_PASSWORD"}:
                raise LabError("Unexpected board settings; use only the two documented fields")
            value = value.strip()
            if value.startswith(('"', "'")):
                if len(value) < 2 or value[-1] != value[0]:
                    raise LabError("Unclosed quote in board settings")
                value = value[1:-1]
            if any(c in value for c in "\x00\r\n"):
                raise LabError("Invalid board settings")
            values[name] = value
    url = values.get("OPENFLUX_BOARDS_URL", "")
    if url:
        try:
            parsed = urlsplit(url)
            valid = (parsed.scheme == "https" and parsed.hostname == "boards.yandex.ru"
                     and parsed.port in (None, 443) and not parsed.username
                     and not parsed.password and not parsed.fragment
                     and not any(c.isspace() for c in url)
                     and bool(parse_qs(parsed.query).get("hash", [""])[0]))
        except ValueError:
            valid = False
        if not valid:
            raise LabError("Expected an HTTPS boards.yandex.ru guest link containing hash")
    return url, values.get("OPENFLUX_BOARDS_PASSWORD", "")


def local_asset():
    system = {"Darwin": "darwin", "Linux": "linux"}.get(platform.system())
    arch = {"x86_64": "amd64", "amd64": "amd64", "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine())
    name = "openflux-" + str(system) + "-" + str(arch)
    if name not in json.loads(MANIFEST.read_text())["assets"]:
        raise LabError("This lab has no pinned release for the local platform")
    return name


def binary(name):
    manifest = json.loads(MANIFEST.read_text())
    path = LAB / "bin" / name
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != manifest["assets"][name]:
        raise LabError("Missing or mismatched OpenFlux binary; run prepare")
    return path


def settings():
    path = PRIVATE / "settings.json"
    if not path.is_file():
        raise LabError("Run prepare first")
    data = json.loads(path.read_text())
    if not re.fullmatch(r"[A-Za-z0-9.-]+", data["host"]) or data["host"].startswith("-"):
        raise LabError("Invalid SSH host")
    if not re.fullmatch(r"/var/tmp/teavpn-openflux-lab-[0-9a-f]{16}", data["remote_dir"]):
        raise LabError("Invalid remote lab path")
    for name in ("identity", "known_hosts"):
        if not Path(data[name]).is_file():
            raise LabError("Missing SSH identity or host-key file")
    return data


def ssh_base(data):
    return ["ssh", "-F", "/dev/null", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=12",
            "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
            "-o", "LogLevel=ERROR", "-o", "UserKnownHostsFile=" + data["known_hosts"],
            "-i", data["identity"]]


def ssh(data, args, **kwargs):
    return subprocess.run(ssh_base(data) + ["root@" + data["host"], shlex.join(args)],
                          capture_output=True, text=True, timeout=45, **kwargs)


def require_success(result, message):
    if result.returncode:
        raise LabError(message)
    return result


def prepare(host):
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    PRIVATE.chmod(0o700)
    if not (PRIVATE / "settings.json").exists():
        json_file(PRIVATE / "settings.json", {
            "host": host, "identity": str(Path.home() / ".ssh/id_ed25519"),
            "known_hosts": str(Path.home() / ".ssh/known_hosts"),
            "remote_dir": "/var/tmp/teavpn-openflux-lab-" + secrets.token_hex(8)})
    data = settings()
    if data["host"] != host:
        raise LabError("The existing lab targets another host; inspect private settings")
    manifest = json.loads(MANIFEST.read_text())
    for name in dict.fromkeys((local_asset(), "openflux-linux-amd64")):
        path = LAB / "bin" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            partial = path.with_suffix(".part")
            url = manifest["repository"] + "/releases/download/" + manifest["tag"] + "/" + name
            result = subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error",
                "--connect-timeout", "15", "--max-time", "180", "--output", str(partial), url],
                capture_output=True, timeout=190)
            require_success(result, "Official release download failed")
            if hashlib.sha256(partial.read_bytes()).hexdigest() != manifest["assets"][name]:
                partial.unlink()
                raise LabError("Downloaded binary checksum mismatch")
            partial.replace(path)
        binary(name).chmod(0o755)
    help_result = subprocess.run([str(binary(local_asset())), "--help"], capture_output=True, timeout=15)
    require_success(help_result, "Local OpenFlux executable cannot run")
    for flag in (b"--negotiate", b"--boards-url", b"--session-context"):
        if flag not in help_result.stdout + help_result.stderr:
            raise LabError("The release lacks a required lab capability")
    remote_dir = data["remote_dir"]
    code = ("import os,pathlib,platform,sys; "
            "assert platform.machine() in ('x86_64','amd64'); "
            "p=pathlib.Path(sys.argv[1]); assert not p.is_symlink(); "
            "p.mkdir(mode=0o755,exist_ok=True); "
            "assert p.stat().st_uid==0 and p.stat().st_mode&0o022==0")
    require_success(ssh(data, ["python3", "-c", code, remote_dir]), "Remote staging directory check failed")
    for source, name in ((binary("openflux-linux-amd64"), "openflux"),
                         (Path(worker.__file__), "worker.py")):
        # Same pinned SSH settings as execution; no password/bootstrap fallback.
        args = ["scp"] + ssh_base(data)[1:] + ["-q", str(source),
                "root@" + data["host"] + ":" + remote_dir + "/" + name]
        result = subprocess.run(args, capture_output=True, text=True, timeout=90)
        require_success(result, "Remote lab upload failed")
    code = ("import pathlib,sys; p=pathlib.Path(sys.argv[1]); "
            "(p/'openflux').chmod(0o755); (p/'worker.py').chmod(0o644)")
    require_success(ssh(data, ["python3", "-c", code, remote_dir]), "Remote permissions check failed")
    result = require_success(ssh(data, ["python3", remote_dir + "/worker.py", "inspect"]),
                             "Remote lab inspection failed")
    inspected = json.loads(result.stdout)
    if inspected["binary_sha256"] != manifest["assets"]["openflux-linux-amd64"]:
        raise LabError("Remote binary checksum mismatch")
    if inspected["state"]["services"].get("xray.service") != "active":
        raise LabError("Production Xray is not healthy; do not run lab traffic")
    json_file(LAB / "reports/prepared.json", {"tag": manifest["tag"], "local_binary_verified": True,
        "remote_binary_verified": True, "remote_state": inspected["state"]})
    return {"prepared": True, "tag": manifest["tag"], "node": data["host"],
            "board_configured": bool(board_settings()[0])}


def preflight():
    url, password = board_settings()
    binary(local_asset())
    data = settings()
    result = require_success(ssh(data, ["python3", data["remote_dir"] + "/worker.py", "inspect"]),
                             "Remote lab is unavailable")
    inspected = json.loads(result.stdout)
    manifest = json.loads(MANIFEST.read_text())
    if inspected["binary_sha256"] != manifest["assets"]["openflux-linux-amd64"]:
        raise LabError("Remote binary checksum mismatch")
    return {"local_binary_verified": True, "remote_binary_verified": True,
            "board_configured": bool(url), "board_password_present": bool(password),
            "board_password_supported": False,
            "boards_ready": bool(url) and not password, "remote_state": inspected["state"]}


def wait_json(process, seconds):
    readable, _, _ = select.select([process.stdout], [], [], seconds)
    if not readable:
        raise LabError("Remote lab startup timed out")
    line = process.stdout.readline()
    try:
        event = json.loads(line)
    except ValueError:
        raise LabError("Unexpected remote lab response") from None
    if event.get("event") != "started":
        raise LabError("Remote test process could not start")
    return event


def wait_port(port, process, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise LabError("A lab process stopped before becoming ready")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.1)
    raise LabError("Local test listener did not become ready")


def probe(port, expected_ip, process):
    base = ["curl", "--fail", "--silent", "--show-error", "--noproxy", "",
            "--connect-timeout", "8", "--max-time", "20", "--proxy",
            "socks5h://127.0.0.1:" + str(port)]
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise LabError("OpenFlux client stopped; see private logs")
        result = subprocess.run(base + ["https://www.cloudflare.com/cdn-cgi/trace"],
                                capture_output=True, timeout=25)
        if result.returncode == 0:
            fields = dict(line.split("=", 1) for line in result.stdout.decode().splitlines() if "=" in line)
            if fields.get("ip") != expected_ip:
                raise LabError("Tunnel exit IP does not match the selected test server")
            break
        time.sleep(1)
    else:
        raise LabError("HTTPS through the tunnel failed; see private logs")
    start = time.monotonic()
    result = subprocess.run(base + ["https://speed.cloudflare.com/__down?bytes=262144"],
                            capture_output=True, timeout=25)
    if result.returncode or len(result.stdout) != 262144:
        raise LabError("The bounded HTTPS download did not complete")
    return {"https_trace": True, "exit_ip_matches": True, "proxy_resolves_dns": True,
            "download_bytes": len(result.stdout), "download_seconds": round(time.monotonic() - start, 3)}


def run_test(transport):
    url, password = board_settings()
    if transport == "boards":
        if not url:
            raise LabError("Add the guest board URL to .env.openflux.local first")
        if password:
            raise LabError("This release has no board-password option; guest authentication must be adapted before testing")
    data = settings()
    manifest = json.loads(MANIFEST.read_text())
    local = binary(local_asset())
    binary("openflux-linux-amd64")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(3)
    run_dir = PRIVATE / run_id
    run_dir.mkdir(mode=0o700)
    key = secrets.token_hex(32)
    write_private(run_dir / "session.key", key)
    result = {"transport": transport, "tag": manifest["tag"], "passed": False,
              "proves_whitelist_bypass": False, "run_id": run_id}
    remote = tunnel = client = None
    remote_final = None
    client_log = tunnel_log = None
    try:
        remote = subprocess.Popen(ssh_base(data) + ["root@" + data["host"],
            shlex.join(["python3", data["remote_dir"] + "/worker.py"])],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, start_new_session=True)
        request = {"transport": transport, "key": key, "seconds": 180,
            "sha256": manifest["assets"]["openflux-linux-amd64"],
            "board_url": url if transport == "boards" else ""}
        remote.stdin.write(json.dumps(request) + "\n")
        remote.stdin.flush()
        started = wait_json(remote, 30)
        result["exit_uid"] = started["uid"]
        if started["uid"] == 0:
            raise LabError("Test exit unexpectedly runs as root")
        endpoint = ""
        if transport == "direct":
            port = worker.free_port()
            tunnel_log = (run_dir / "ssh-forward.log").open("wb")
            tunnel = subprocess.Popen(ssh_base(data) + ["-N", "-o", "ExitOnForwardFailure=yes",
                "-L", "127.0.0.1:" + str(port) + ":127.0.0.1:" + str(started["port"]),
                "root@" + data["host"]], stdout=tunnel_log, stderr=subprocess.STDOUT,
                start_new_session=True)
            wait_port(port, tunnel)
            endpoint = "127.0.0.1:" + str(port)
        socks = worker.free_port()
        config = worker.config_text("client", transport, run_dir,
            "127.0.0.1:" + str(socks), url if transport == "boards" else "",
            direct_address=endpoint)
        write_private(run_dir / "client.conf", config)
        client_log = (run_dir / "client.log").open("wb")
        client = subprocess.Popen(worker.command(local, run_dir / "client.conf"),
            cwd=run_dir, stdout=client_log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, start_new_session=True,
            env={"PATH": "/usr/bin:/bin", "HOME": str(run_dir), "TMPDIR": str(run_dir),
                 "GOMAXPROCS": "2", "GOMEMLIMIT": "128MiB"})
        wait_port(socks, client, seconds=60 if transport == "boards" else 15)
        result.update(probe(socks, data["host"], client))
        result["passed"] = True
    except (LabError, OSError, subprocess.SubprocessError) as error:
        # Only our fixed messages are publishable; third-party output stays private.
        result["error"] = str(error) if isinstance(error, LabError) else "Lab execution failed; see private diagnostics"
    finally:
        worker.stop_process(client)
        worker.stop_process(tunnel)
        for log in (client_log, tunnel_log):
            if log:
                log.close()
        if remote:
            try:
                if remote.stdin:
                    remote.stdin.close()
                    remote.stdin = None
                stdout, stderr = remote.communicate(timeout=25)
                write_private(run_dir / "remote-ssh.log", stderr)
                for line in stdout.splitlines():
                    event = json.loads(line)
                    if event.get("event") == "finished":
                        remote_final = event
                        write_private(run_dir / "exit.log", event.pop("private_log", ""))
                json_file(run_dir / "remote-result.json", remote_final)
            except (OSError, ValueError, subprocess.SubprocessError):
                worker.stop_process(remote)
        if remote_final:
            result["remote_cleanup_confirmed"] = remote_final.get("cleanup_confirmed", False)
            result["production_unchanged"] = remote_final["production_unchanged"]
            result["remote_stop_reason"] = remote_final["reason"]
        else:
            result["remote_cleanup_confirmed"] = False
            result["production_unchanged"] = False
        if not result["production_unchanged"] or not result["remote_cleanup_confirmed"]:
            result["passed"] = False
        json_file(LAB / "reports" / (run_id + ".json"), result)
        json_file(LAB / "reports" / ("latest-" + transport + ".json"), result)
    return result


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prepare_parser = commands.add_parser("prepare", help="Download pinned binaries and stage the isolated exit")
    prepare_parser.add_argument("--host", default="195.38.165.81")
    commands.add_parser("preflight", help="Check readiness without opening a board")
    commands.add_parser("test-direct", help="Check encrypted tunnel over a private SSH forward")
    commands.add_parser("test-boards", help="Check board-only transport; no direct fallback")
    args = parser.parse_args()
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = (PRIVATE / "lab.lock").open("a")
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LabError("Another OpenFlux lab command is running") from None
        if args.action == "prepare":
            result = prepare(args.host)
        elif args.action == "preflight":
            result = preflight()
        else:
            result = run_test(args.action.removeprefix("test-"))
        print(json.dumps(result, indent=2))
        return 0 if result.get("passed", True) else 1
    except LabError as error:
        print(json.dumps({"error": str(error)}))
        return 1
    except (OSError, ValueError, subprocess.SubprocessError):
        print(json.dumps({"error": "Lab operation failed; inspect local settings and private diagnostics"}))
        return 1
    finally:
        lock.close()


if __name__ == "__main__":
    sys.exit(main())
