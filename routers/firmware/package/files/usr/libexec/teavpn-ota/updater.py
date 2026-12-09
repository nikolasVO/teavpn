#!/usr/bin/python3
"""Stable, on-demand TeaVPN runtime updater. Never writes a firmware partition.

This file and its boot recovery hook are outside the signed payload allowlist.
Journal and backups are fsynced on overlay before any live file is replaced.
An interrupted apply (including an unconfirmed first boot) restores the previous
runtime. WAN, Wi-Fi configuration, credentials and Xray are never installed here.
"""
import argparse
import base64
import contextlib
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

UPDATER_VERSION = 1
ROOT = Path("/")
MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 8 * 1024 * 1024
MAX_FILES = 64
MAX_MANIFEST = 65536
MAX_BACKOFF = 3600  # connectivity/resource outages defer, never reject a release
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,96}\Z")
LIB_FILES = frozenset(("pinned_ru.py", "pinned_ru_domains.txt", "pinned_ru_contract.json", "api.py", "cgi.py", "controller.uc", "core.py", "devices.py", "engine.py",
                      "firewall-hook", "fleet_agent.py", "fleet-controller.uc", "service_console.py", "luci_bridge.py", "networking.py", "portal.py",
                      "portal-api.uc", "read-api.uc", "state.uc", "worker.py", "xray-gate.uc", "xray-launch"))
NATIVE = {"usr/sbin/teavpnd", "usr/share/teavpn/native.json"}
TERMINAL = {"healthy", "rolled_back", "failed"}


class OTAError(Exception):
    def __init__(self, code, retryable=False):
        self.code, self.retryable = code, retryable
        super().__init__(code)


def boundary(label):
    """Fault injection seam; production is a no-op, tests simulate power loss."""


def rooted(path):
    return ROOT / path.lstrip("/")


def data_dir():
    return rooted("etc/teavpn/ota")


def fsync_dir(path):
    fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def safe_parent(path, create=False):
    """No component of a live or staging destination may be a symlink."""
    relative = path.relative_to(ROOT)
    current = ROOT
    for part in relative.parts[:-1]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if not create:
                raise OTAError("OTA_UNSAFE_PATH") from None
            current.mkdir(mode=0o700 if data_dir() in (current, *current.parents) else 0o755)
            fsync_dir(current.parent)
            info = current.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise OTAError("OTA_UNSAFE_PATH")
    if path.is_symlink():
        raise OTAError("OTA_UNSAFE_PATH")


def prepare():
    directory = data_dir()
    safe_parent(directory / "state.json", create=True)
    os.chmod(directory, 0o700)


def atomic_bytes(path, value, mode=0o600, label="write"):
    safe_parent(path, create=True)
    fd, name = tempfile.mkstemp(prefix=".teavpn-ota-", dir=str(path.parent))
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        boundary(label + ":file-synced")
        os.replace(temporary, path)
        fsync_dir(path.parent)
        boundary(label + ":durable")
    finally:
        temporary.unlink(missing_ok=True)


def atomic_json(path, value, label="journal"):
    atomic_bytes(path, json.dumps(value, sort_keys=True, separators=(",", ":")).encode(), label=label)


def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def decode_json(raw):
    return json.loads(raw, object_pairs_hook=no_duplicates)


def regular_bytes(path, maximum):
    safe_parent(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > maximum:
        raise OTAError("OTA_UNSAFE_FILE")
    with path.open("rb") as stream:
        value = stream.read(maximum + 1)
    if len(value) > maximum:
        raise OTAError("OTA_UNSAFE_FILE")
    return value


def read_json(path, default=None):
    try:
        return decode_json(regular_bytes(path, MAX_MANIFEST * 2))
    except FileNotFoundError:
        return default
    except (ValueError, TypeError):
        raise OTAError("OTA_STATE_INVALID") from None


def run(argv, timeout=10):
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout, check=False,
                              env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin"})
    except (OSError, subprocess.TimeoutExpired):
        raise OTAError("OTA_LOCAL_COMMAND_FAILED") from None


@contextlib.contextmanager
def lock(path, timeout=0):
    safe_parent(path, create=True)
    fd = os.open(str(path), os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise OTAError("OTA_BUSY", True) from None
                time.sleep(0.1)
        yield
    finally:
        os.close(fd)


def write_state(state):
    atomic_json(data_dir() / "state.json", state, "state-" + state["state"])


def status():
    state = read_json(data_dir() / "state.json", {})
    keys = ("release_id", "campaign_id", "state", "error_code", "attempts", "next_attempt_at", "installed_sequence")
    return {key: state[key] for key in keys if key in state}


def validate_path(path):
    if not isinstance(path, str) or len(path) > 160 or "\\" in path or "\x00" in path:
        return False
    parts = path.split("/")
    if any(part in ("", ".", "..") or not re.fullmatch(r"[A-Za-z0-9_.-]+", part) for part in parts):
        return False
    if str(PurePosixPath(path)) != path:
        return False
    if path in NATIVE or path == "www/teavpn-portal/index.html":
        return True
    if path.startswith("usr/lib/teavpn/"):
        return path[len("usr/lib/teavpn/"):] in LIB_FILES
    # Static UI only; no CGI, executable scripts or disguised dot directories.
    return (path.startswith("www/teavpn/") and len(parts) >= 3
            and all(not part.startswith(".") for part in parts)
            and PurePosixPath(path).suffix.lower() in (".html", ".css", ".js", ".json", ".svg", ".png", ".jpg", ".webp", ".ico", ".woff", ".woff2"))


def local_target():
    board = read_json(rooted("etc/board.json"), {}).get("model", {}).get("id")
    raw = regular_bytes(rooted("etc/openwrt_release"), 8192).decode()
    match = re.search(r"^DISTRIB_RELEASE=['\"]([^'\"]+)['\"]$", raw, re.M)
    if not board or not match:
        raise OTAError("OTA_TARGET_UNKNOWN")
    return board, match[1]


def validate_manifest(raw, release_id):
    if len(raw) > MAX_MANIFEST:
        raise OTAError("OTA_MANIFEST_INVALID")
    try:
        value = decode_json(raw)
        required = {"format", "kind", "release_id", "sequence", "version", "board", "openwrt", "created_at",
                    "expires_at", "min_updater", "key_id", "files", "total_bytes"}
        if not isinstance(value, dict) or set(value) != required:
            raise ValueError()
        if type(value["format"]) is not int or value["format"] != 1 or value["kind"] != "teavpn-runtime" or value["release_id"] != release_id:
            raise ValueError()
        for field in ("sequence", "created_at", "expires_at", "min_updater", "total_bytes"):
            if type(value[field]) is not int or value[field] < 1:
                raise ValueError()
        if value["min_updater"] > UPDATER_VERSION or value["sequence"] > 2**53:
            raise ValueError()
        if (not isinstance(value["key_id"], str) or not IDENTIFIER.fullmatch(value["key_id"])
                or not isinstance(value["version"], str) or not re.fullmatch(r"[A-Za-z0-9_.+-]{1,80}", value["version"])):
            raise ValueError()
        if (value["board"], value["openwrt"]) != local_target():
            raise OTAError("OTA_TARGET_MISMATCH")
        if time.time() < 1700000000:
            raise OTAError("OTA_CLOCK_UNSET", True)
        if (value["created_at"] > time.time() + 300 or value["expires_at"] <= time.time()
                or value["expires_at"] <= value["created_at"]):
            raise OTAError("OTA_MANIFEST_EXPIRED")
        if not isinstance(value["files"], list) or not 1 <= len(value["files"]) <= MAX_FILES:
            raise ValueError()
        seen, total = set(), 0
        for item in value["files"]:
            if not isinstance(item, dict) or set(item) != {"path", "size", "sha256", "mode"}:
                raise ValueError()
            if not validate_path(item["path"]) or item["path"] in seen:
                raise ValueError()
            if (type(item["size"]) is not int or not 1 <= item["size"] <= MAX_FILE
                    or type(item["mode"]) is not int or item["mode"] not in (0o644, 0o755)
                    or not isinstance(item["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"])):
                raise ValueError()
            if item["path"].startswith("www/") or item["path"].endswith("native.json"):
                if item["mode"] != 0o644:
                    raise ValueError()
            if item["path"] == "usr/sbin/teavpnd" and item["mode"] != 0o755:
                raise ValueError()
            seen.add(item["path"])
            total += item["size"]
        if (seen & NATIVE and seen & NATIVE != NATIVE) or total != value["total_bytes"] or total > MAX_TOTAL:
            raise ValueError()
        return value
    except (ValueError, TypeError, KeyError, AttributeError):
        raise OTAError("OTA_MANIFEST_INVALID") from None


def verify_signature(raw, signature, manifest):
    if len(signature) > 4096 or not signature:
        raise OTAError("OTA_SIGNATURE_INVALID")
    key = rooted("etc/teavpn/ota-keys") / (manifest["key_id"] + ".pub")
    try:
        regular_bytes(key, 4096)
        if key.stat().st_uid != os.geteuid() or key.stat().st_mode & 0o022:
            raise OTAError("OTA_SIGNING_KEY_UNKNOWN")
    except (OSError, OTAError):
        raise OTAError("OTA_SIGNING_KEY_UNKNOWN") from None
    atomic_bytes(data_dir() / "manifest.raw", raw, label="manifest")
    atomic_bytes(data_dir() / "manifest.sig", signature, label="signature")
    result = run([str(rooted("usr/bin/usign")), "-V", "-m", str(data_dir() / "manifest.raw"),
                  "-p", str(key), "-x", str(data_dir() / "manifest.sig")])
    if result.returncode:
        raise OTAError("OTA_SIGNATURE_INVALID")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(path, maximum, sink=None):
    defaults = read_json(rooted("etc/teavpn/defaults.json"), {})
    if not isinstance(defaults, dict):
        raise OTAError("OTA_ORIGIN_INVALID")
    origin = urllib.parse.urlsplit(defaults.get("website_url", ""))
    if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
            or origin.path not in ("", "/") or origin.query or origin.fragment):
        raise OTAError("OTA_ORIGIN_INVALID")
    credentials_path = rooted("etc/teavpn/fleet.json")
    credentials = read_json(credentials_path, {})
    if (credentials_path.stat().st_mode & 0o077 or credentials_path.parent.stat().st_mode & 0o077
            or credentials_path.stat().st_uid != os.geteuid()):
        raise OTAError("OTA_CREDENTIALS_NOT_PRIVATE")
    if not isinstance(credentials, dict) or credentials.get("disabled") is True:
        raise OTAError("OTA_CREDENTIALS_INVALID")
    token = credentials.get("agent_token")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{16,512}", token):
        raise OTAError("OTA_CREDENTIALS_INVALID")
    base = urllib.parse.urlunsplit(("https", origin.netloc, "/api/router/fleet/v1/agent/ota/releases/", "", ""))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                        urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    request = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + token,
                                     "User-Agent": "TeaVPN-OTA/1", "Accept-Encoding": "identity"})
    deadline = time.monotonic() + 60
    try:
        with opener.open(request, timeout=20) as response:
            if response.status != 200 or response.headers.get("Content-Encoding", "identity") != "identity":
                raise OTAError("OTA_DOWNLOAD_FAILED", True)
            result, size = bytearray(), 0
            while True:
                if time.monotonic() > deadline:
                    raise OTAError("OTA_DOWNLOAD_TIMEOUT", True)
                chunk = response.read(min(65536, maximum + 1 - size))
                if not chunk:
                    break
                size += len(chunk)
                if size > maximum:
                    raise OTAError("OTA_DOWNLOAD_TOO_LARGE")
                if sink:
                    sink.write(chunk)
                else:
                    result.extend(chunk)
            return bytes(result)
    except urllib.error.HTTPError as exc:
        raise OTAError("OTA_DOWNLOAD_UNAVAILABLE", exc.code in (401, 403, 408, 429) or exc.code >= 500) from None
    except (OSError, urllib.error.URLError, http.client.HTTPException):
        raise OTAError("OTA_DOWNLOAD_UNAVAILABLE", True) from None


def fetch_manifest(release_id):
    try:
        response = decode_json(fetch(release_id + "/manifest", MAX_MANIFEST * 2))
        raw = base64.b64decode(response["manifest"], validate=True)
        signature = base64.b64decode(response["signature"], validate=True)
    except (KeyError, TypeError, ValueError):
        raise OTAError("OTA_MANIFEST_INVALID") from None
    manifest = validate_manifest(raw, release_id)
    verify_signature(raw, signature, manifest)
    return manifest


def digest_file(path, expected):
    try:
        raw = regular_bytes(path, MAX_FILE)
        return len(raw) == expected["size"] and hashlib.sha256(raw).hexdigest() == expected["sha256"]
    except FileNotFoundError:
        return False


def download(manifest):
    # Previous confirmed transactions no longer require rollback copies. Free
    # them before measuring space; otherwise successive releases could strand
    # an otherwise safe router in OTA_STORAGE_LOW. Retain verified payload
    # indices that this release may reuse, and discard obsolete staging slots.
    for directory in (data_dir() / "backup", data_dir() / "payload"):
        if not directory.exists():
            continue
        safe_parent(directory / "temporary")
        modified = False
        for path in directory.iterdir():
            if re.fullmatch(r"[0-9]{1,2}(?:\.part)?", path.name):
                index = int(path.name.split(".")[0])
                if (directory.name == "backup" or index >= len(manifest["files"]) or path.name.endswith(".part")):
                    if not stat.S_ISREG(path.lstat().st_mode):
                        raise OTAError("OTA_UNSAFE_FILE")
                    path.unlink()
                    modified = True
        if modified:
            fsync_dir(directory)
    # Payload + previous files + atomic replacements may briefly need 4x size.
    available = shutil.disk_usage(data_dir()).free
    if available < manifest["total_bytes"] * 4 + 2 * 1024 * 1024:
        raise OTAError("OTA_STORAGE_LOW", True)
    memory = regular_bytes(rooted("proc/meminfo"), 8192).decode()
    match = re.search(r"^MemAvailable:\s+(\d+) kB", memory, re.M)
    if not match or int(match[1]) < 12 * 1024:
        raise OTAError("OTA_MEMORY_LOW", True)
    deadline = time.monotonic() + 600
    for index, item in enumerate(manifest["files"]):
        if time.monotonic() > deadline:
            raise OTAError("OTA_DOWNLOAD_TIMEOUT", True)
        destination = data_dir() / "payload" / str(index)
        safe_parent(destination, create=True)
        if digest_file(destination, item):
            continue
        temporary = destination.with_suffix(".part")
        safe_parent(temporary)
        # Partial files are never trusted or executed. A disconnect restarts
        # only this file; complete verified files survive and are reused.
        try:
            with temporary.open("wb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                fetch(manifest["release_id"] + "/files/" + str(index), item["size"], sink=stream)
                stream.flush()
                os.fsync(stream.fileno())
            if temporary.stat().st_size < item["size"]:
                raise OTAError("OTA_DOWNLOAD_INCOMPLETE", True)
            if not digest_file(temporary, item):
                raise OTAError("OTA_FILE_HASH_INVALID")
            os.replace(temporary, destination)
            fsync_dir(destination.parent)
            boundary("download-" + str(index) + ":durable")
        finally:
            temporary.unlink(missing_ok=True)


def strict_recovery_gate(replacements):
    """Resolve a complete candidate before writing any file, including rollback.

    A corrupt enrollment marker fails closed. The stable updater checks this
    without importing potentially replaced application Python modules.
    """
    enrollment = rooted('etc/teavpn/pinned-ru-state.json')
    if not enrollment.exists():
        return
    def candidate(name):
        if name in replacements:
            raw = replacements[name]
            if raw is None:
                raise OTAError('PINNED_RU_UNSAFE_ROLLBACK')
            return raw
        return regular_bytes(rooted(name), MAX_FILE)
    try:
        contract = decode_json(candidate('usr/lib/teavpn/pinned_ru_contract.json'))
        files = contract['runtime_files']
        critical = {'core.py', 'engine.py', 'worker.py', 'pinned_ru.py', 'pinned_ru_domains.txt',
                    'controller.uc', 'xray-gate.uc', 'xray-launch', 'firewall-hook'}
        if contract.get('policy_schema') != 1 or set(files) != critical:
            raise ValueError()
        for name, digest in files.items():
            if hashlib.sha256(candidate('usr/lib/teavpn/' + name)).hexdigest() != digest:
                raise ValueError()
    except (KeyError, TypeError, ValueError, OSError, OTAError):
        raise OTAError('PINNED_RU_UNSAFE_ROLLBACK') from None


def preflight(manifest):
    strict_recovery_gate({item['path']: regular_bytes(data_dir()/'payload'/str(index), MAX_FILE)
                          for index, item in enumerate(manifest['files'])})
    native_metadata = None
    ucode_payload = {}
    for index, item in enumerate(manifest["files"]):
        path = data_dir() / "payload" / str(index)
        if not digest_file(path, item):
            raise OTAError("OTA_FILE_HASH_INVALID")
        if item["path"].endswith(".py"):
            try:
                compile(regular_bytes(path, MAX_FILE), item["path"], "exec")
            except (SyntaxError, ValueError):
                raise OTAError("OTA_PYTHON_INVALID") from None
        if item["path"].endswith(".uc"):
            ucode_payload[Path(item["path"]).name] = regular_bytes(path, MAX_FILE)
        if item["path"] == "usr/share/teavpn/native.json":
            native_metadata = read_json(path, {})
    if ucode_payload:
        # ucode -c resolves relative imports at compile time. Numeric payload
        # slots cannot resolve controller.uc's './state.uc'. Build the complete
        # candidate module directory from current files plus signed replacements
        # and compile all modules, including dependants of a changed module.
        candidate = data_dir() / "check"
        modules = []
        for name in sorted(LIB_FILES):
            if not name.endswith(".uc"):
                continue
            live, staged = rooted("usr/lib/teavpn") / name, candidate / name
            raw = ucode_payload.get(name)
            if raw is None and live.exists():
                raw = regular_bytes(live, MAX_FILE)
            if raw is None:
                if staged.exists():
                    staged.unlink()
                continue
            # A shebang is valid for ucode entry scripts, but rejected when
            # imported as a module by our compile-only wrapper. Remove it only
            # from this private mirror, keeping line numbers and signed/live
            # payload bytes unchanged.
            if raw.startswith(b"#!"):
                raw = b"\n" + raw.partition(b"\n")[2]
            atomic_bytes(staged, raw, label="check-" + name)
            modules.append(name)
        fsync_dir(candidate)
        # Exporting modules (state.uc) cannot be compiled as bare scripts.
        # Import every candidate through one non-executed wrapper, validating
        # exports and relative dependencies in their proper module context.
        wrapper = candidate / "_verify.uc"
        source = "".join("import * as validate_%d from './%s';\n" % (index, name)
                         for index, name in enumerate(modules))
        atomic_bytes(wrapper, source.encode(), label="check-wrapper")
        if run([str(rooted("usr/bin/ucode")), "-c", "-o", "/dev/null", str(wrapper)]).returncode:
            raise OTAError("OTA_UCODE_INVALID")
    if any(item["path"] == "usr/sbin/teavpnd" for item in manifest["files"]):
        binary_index = next(i for i, item in enumerate(manifest["files"]) if item["path"] == "usr/sbin/teavpnd")
        raw = regular_bytes(data_dir() / "payload" / str(binary_index), MAX_FILE)
        if (not isinstance(native_metadata, dict) or not isinstance(native_metadata.get("platform"), dict)
                or len(raw) < 64 or raw[:6] != b"\x7fELF\x02\x01" or raw[18:20] != b"\xb7\x00"
                or native_metadata.get("binarySha256") != hashlib.sha256(raw).hexdigest()
                or native_metadata.get("protocol") != 1
                or native_metadata.get("platform", {}).get("openwrt") != manifest["openwrt"]):
            raise OTAError("OTA_NATIVE_INVALID")


def service(name, action):
    result = run([str(rooted("etc/init.d") / name), action], timeout=20)
    if result.returncode:
        raise OTAError("OTA_SERVICE_FAILED")


def service_enabled(name):
    return run([str(rooted("etc/init.d") / name), "enabled"]).returncode == 0


def pause_services(native):
    service("teavpn", "stop")
    if native:
        service("teavpnd", "stop")


def resume_services(native):
    if native:
        service("teavpnd", "start")
    service("teavpn", "start")


@contextlib.contextmanager
def runtime_locks():
    with lock(rooted("tmp/teavpn/worker.lock"), 45), lock(rooted("tmp/teavpn/state.lock"), 45):
        yield


@contextlib.contextmanager
def heavy_preflight():
    # The ucode scheduler validates this PID/cmdline/short lease and keeps its
    # expiry checks and snapshots alive while avoiding new Python workers.
    # Acquire the same worker lock so a worker already in flight can finish
    # before compilation allocates its larger transient working set.
    flag = rooted("tmp/teavpn/ota-heavy.json")
    started = int(time.time())
    atomic_json(flag, {"pid": os.getpid(), "created_at": started, "expires_at": started + 120}, "heavy-preflight")
    try:
        with lock(rooted("tmp/teavpn/worker.lock"), 45):
            yield
    finally:
        flag.unlink(missing_ok=True)
        fsync_dir(flag.parent)


def backup(manifest, state):
    prior = []
    for index, item in enumerate(manifest["files"]):
        live = rooted(item["path"])
        safe_parent(live, create=True)
        record = {"path": item["path"], "exists": live.exists(), "mode": None, "sha256": None}
        if record["exists"]:
            raw = regular_bytes(live, MAX_FILE)
            record["mode"] = stat.S_IMODE(live.stat().st_mode)
            record["sha256"] = hashlib.sha256(raw).hexdigest()
            atomic_bytes(data_dir() / "backup" / str(index), raw, label="backup-" + str(index))
        prior.append(record)
    transaction = {"version": 1, "release_id": manifest["release_id"], "campaign_id": state["campaign_id"],
                   "phase": "installing", "sequence": manifest["sequence"], "prior": prior,
                   "native": "usr/sbin/teavpnd" in [item["path"] for item in manifest["files"]],
                   "native_enabled": service_enabled("teavpnd")}
    # This is the write-ahead boundary. A power loss before it has changed no
    # runtime files; after it, recovery always has a complete old generation.
    atomic_json(data_dir() / "transaction.json", transaction, "transaction-installing")
    return transaction


def replace_payload(manifest):
    for index, item in enumerate(manifest["files"]):
        raw = regular_bytes(data_dir() / "payload" / str(index), MAX_FILE)
        atomic_bytes(rooted(item["path"]), raw, item["mode"], "install-" + str(index))


def local_health(timeout=45):
    deadline, consecutive = time.monotonic() + timeout, 0
    while time.monotonic() < deadline:
        result = run([str(rooted("bin/ubus")), "-t", "2", "list", "teavpn"], timeout=4)
        try:
            snapshot = read_json(rooted("tmp/teavpn/public-status.json"), {})
            fresh = time.time() - rooted("tmp/teavpn/public-status.json").stat().st_mtime < 15
            valid = result.returncode == 0 and b"teavpn" in result.stdout.splitlines()
            valid = valid and fresh and isinstance(snapshot.get("data", {}).get("router"), dict)
        except (OSError, OTAError, AttributeError):
            valid = False
        consecutive = consecutive + 1 if valid else 0
        if consecutive >= 3:
            return True
        time.sleep(2)
    return False


def quarantine(release_id):
    rejected = read_json(data_dir() / "rejected.json", [])
    if not isinstance(rejected, list) or any(not isinstance(item, str) for item in rejected):
        raise OTAError("OTA_STATE_INVALID")
    if release_id not in rejected:
        rejected.append(release_id)
    atomic_json(data_dir() / "rejected.json", rejected[-128:], "quarantine")


def rollback(transaction, error_code, restart=True):
    # Validate every backup before touching even the first live file. Recovery
    # itself may lose power, so backups stay intact and restoration is repeatable.
    prior = transaction.get("prior")
    if (transaction.get("version") != 1 or not isinstance(prior, list) or not 1 <= len(prior) <= MAX_FILES
            or not IDENTIFIER.fullmatch(transaction.get("release_id", ""))):
        raise OTAError("OTA_RECOVERY_INVALID")
    seen = set()
    replacements = {}
    for index, item in enumerate(prior):
        if (not isinstance(item, dict) or not validate_path(item.get("path"))
                or item["path"] in seen or type(item.get("exists")) is not bool):
            raise OTAError("OTA_RECOVERY_INVALID")
        seen.add(item["path"])
        safe_parent(rooted(item["path"]), create=True)
        if item["exists"]:
            raw = regular_bytes(data_dir() / "backup" / str(index), MAX_FILE)
            replacements[item['path']] = raw
            if (hashlib.sha256(raw).hexdigest() != item.get("sha256")
                    or type(item.get("mode")) is not int or item["mode"] & ~0o777):
                raise OTAError("OTA_RECOVERY_BACKUP_INVALID")
        else:
            replacements[item['path']] = None
    strict_recovery_gate(replacements)
    if restart:
        pause_services(transaction.get("native", False))
    with runtime_locks():
        for index, item in enumerate(prior):
            live = rooted(item["path"])
            if item["exists"]:
                atomic_bytes(live, regular_bytes(data_dir() / "backup" / str(index), MAX_FILE),
                             item["mode"], "restore-" + str(index))
            else:
                live.unlink(missing_ok=True)
                fsync_dir(live.parent)
                boundary("remove-" + str(index) + ":durable")
        quarantine(transaction["release_id"])
        transaction["phase"] = "rolled_back"
        transaction["error_code"] = error_code
        atomic_json(data_dir() / "transaction.json", transaction, "transaction-rolled-back")
        write_state({"release_id": transaction["release_id"], "campaign_id": transaction.get("campaign_id"),
                     "state": "rolled_back", "error_code": error_code})
    if restart:
        resume_services(transaction.get("native", False) and transaction.get("native_enabled", False))
    (data_dir() / "maintenance").unlink(missing_ok=True)
    rooted("tmp/teavpn/ota-heavy.json").unlink(missing_ok=True)
    fsync_dir(data_dir())


def recover_locked(restart=False):
    transaction = read_json(data_dir() / "transaction.json", {})
    if transaction.get("phase") in ("installing", "awaiting_health"):
        rollback(transaction, "OTA_INTERRUPTED", restart=restart)
    elif transaction.get("phase") == "healthy":
        # A cut after commit but before the sequence watermark is harmless.
        current = read_json(data_dir() / "installed.json", {})
        if transaction.get("sequence", 0) > current.get("sequence", 0):
            atomic_json(data_dir() / "installed.json", {"sequence": transaction["sequence"],
                        "release_id": transaction["release_id"]}, "installed-sequence")
        state = read_json(data_dir() / "state.json", {})
        if state.get("release_id") == transaction["release_id"] and state.get("state") != "healthy":
            state.update(state="healthy", installed_sequence=transaction["sequence"])
            state.pop("error_code", None)
            write_state(state)
    elif transaction.get("phase") == "rolled_back":
        state = read_json(data_dir() / "state.json", {})
        if state.get("release_id") == transaction["release_id"] and state.get("state") != "rolled_back":
            state.update(state="rolled_back", error_code=transaction.get("error_code", "OTA_INTERRUPTED"))
            write_state(state)
    elif transaction and transaction.get("phase") != "rolled_back":
        raise OTAError("OTA_RECOVERY_INVALID")
    rooted("etc/teavpn/ota/recovery-blocked").unlink(missing_ok=True)
    (data_dir() / "maintenance").unlink(missing_ok=True)
    rooted("tmp/teavpn/ota-heavy.json").unlink(missing_ok=True)
    cleanup_temporary_files(transaction)
    fsync_dir(data_dir())


def cleanup_temporary_files(transaction):
    # A real power cut bypasses atomic_bytes()'s finally block. Reclaim only
    # this updater's reserved root-owned temporary names, under allowlisted
    # parents, after a consistent generation has been restored or committed.
    directories = {data_dir(), data_dir() / "payload", data_dir() / "backup", data_dir() / "check"}
    candidates = list(transaction.get("prior", [])) if isinstance(transaction.get("prior", []), list) else []
    try:
        candidate_manifest = decode_json(regular_bytes(data_dir() / "manifest.raw", MAX_MANIFEST))
        if isinstance(candidate_manifest, dict) and isinstance(candidate_manifest.get("files"), list):
            candidates += candidate_manifest["files"][:MAX_FILES]
    except (FileNotFoundError, OTAError, ValueError):
        pass
    for item in candidates[:MAX_FILES * 2]:
        if isinstance(item, dict) and validate_path(item.get("path")):
            directories.add(rooted(item["path"]).parent)
    for directory in directories:
        if not directory.exists():
            continue
        safe_parent(directory / "temporary")
        modified = False
        for temporary in directory.glob(".teavpn-ota-*"):
            info = temporary.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid():
                temporary.unlink()
                modified = True
        if directory == data_dir() / "payload":
            for temporary in directory.glob("*.part"):
                if (re.fullmatch(r"[0-9]{1,2}\.part", temporary.name)
                        and stat.S_ISREG(temporary.lstat().st_mode)):
                    temporary.unlink()
                    modified = True
        if modified:
            fsync_dir(directory)


def recover():
    prepare()
    try:
        with lock(data_dir() / "updater.lock"):
            try:
                recover_locked()
            except (OTAError, OSError, TypeError, AttributeError):
                atomic_bytes(data_dir() / "recovery-blocked", b"OTA_RECOVERY_REQUIRED\n", label="recovery-blocked")
                raise OTAError("OTA_RECOVERY_REQUIRED") from None
    except OTAError as exc:
        if exc.code != "OTA_BUSY":
            raise
        # Both service init scripts call recover before starting. The installer
        # owns the lock while it intentionally starts its candidate or restored
        # runtime. Only these write-complete phases may bypass boot recovery.
        # A real reboot releases the kernel flock and takes the normal path.
        transaction = read_json(data_dir() / "transaction.json", {})
        safe_resume = transaction.get("phase") in ("awaiting_health", "rolled_back")
        if transaction.get("phase") == "healthy":
            safe_resume = status().get("release_id") == transaction.get("release_id")
        safe_unchanged = (transaction.get("phase") in (None, "healthy")
                          and not (data_dir() / "maintenance").exists())
        if not safe_resume and not safe_unchanged:
            raise
    return status()


def install(release_id, campaign_id):
    if not IDENTIFIER.fullmatch(release_id) or not IDENTIFIER.fullmatch(campaign_id):
        raise OTAError("OTA_IDENTIFIER_INVALID")
    prepare()
    with lock(data_dir() / "updater.lock"):
        try:
            recover_locked(restart=True)
        except (OTAError, OSError, TypeError, AttributeError):
            atomic_bytes(data_dir() / "recovery-blocked", b"OTA_RECOVERY_REQUIRED\n", label="recovery-blocked")
            raise OTAError("OTA_RECOVERY_REQUIRED") from None
        old = read_json(data_dir() / "state.json", {})
        if old.get("release_id") == release_id and old.get("state") in TERMINAL:
            return status()
        if release_id in read_json(data_dir() / "rejected.json", []):
            raise OTAError("OTA_RELEASE_QUARANTINED")
        attempts = old.get("attempts", 0) if old.get("release_id") == release_id else 0
        if old.get("release_id") == release_id and old.get("next_attempt_at", 0) > time.time():
            return status()
        state = {"release_id": release_id, "campaign_id": campaign_id, "state": "downloading", "attempts": min(attempts + 1, 1000000000)}
        write_state(state)
        transaction = None
        services_paused = False
        native_enabled = False
        try:
            manifest = fetch_manifest(release_id)
            current = read_json(data_dir() / "installed.json", {})
            if manifest["sequence"] <= current.get("sequence", 0):
                raise OTAError("OTA_ROLLBACK_REJECTED")
            download(manifest)
            with heavy_preflight():
                preflight(manifest)
            state["state"] = "verified"
            write_state(state)
            native = any(item["path"] == "usr/sbin/teavpnd" for item in manifest["files"])
            native_enabled = native and service_enabled("teavpnd")
            atomic_bytes(data_dir() / "maintenance", b"OTA_RUNTIME_MAINTENANCE\n", label="maintenance")
            services_paused = True
            pause_services(native)
            with runtime_locks():
                transaction = backup(manifest, state)
                state["state"] = "installing"
                write_state(state)
                replace_payload(manifest)
                transaction["phase"] = "awaiting_health"
                atomic_json(data_dir() / "transaction.json", transaction, "transaction-awaiting-health")
                state["state"] = "awaiting_health"
                write_state(state)
            # Initial apply/probe must be able to acquire worker and state locks.
            resume_services(native and transaction["native_enabled"])
            services_paused = False
            if not local_health():
                raise OTAError("OTA_LOCAL_HEALTH_FAILED")
            transaction["phase"] = "healthy"
            atomic_json(data_dir() / "transaction.json", transaction, "transaction-healthy")
            atomic_json(data_dir() / "installed.json", {"release_id": release_id, "sequence": manifest["sequence"]}, "installed-sequence")
            state.update(state="healthy", installed_sequence=manifest["sequence"])
            write_state(state)
            (data_dir() / "maintenance").unlink(missing_ok=True)
            fsync_dir(data_dir())
            return status()
        except (OTAError, OSError) as exc:
            error = exc if isinstance(exc, OTAError) else OTAError("OTA_LOCAL_IO_FAILED", True)
            if transaction is None:
                # The WAL rename may succeed even if its subsequent directory
                # fsync reports an I/O failure. Recover using the durable file
                # instead of assuming backup() never reached its commit point.
                pending = read_json(data_dir() / "transaction.json", {})
                if pending.get("release_id") == release_id and pending.get("phase") in ("installing", "awaiting_health"):
                    transaction = pending
            if transaction:
                try:
                    rollback(transaction, error.code)
                except (OTAError, OSError):
                    atomic_bytes(data_dir() / "recovery-blocked", b"OTA_RECOVERY_REQUIRED\n", label="recovery-blocked")
                    raise OTAError("OTA_RECOVERY_REQUIRED") from None
            else:
                # No live file changed. Removing maintenance lets the stable
                # init recovery barrier resume this unchanged generation while
                # the installer still owns its serialization lock.
                (data_dir() / "maintenance").unlink(missing_ok=True)
                fsync_dir(data_dir())
                if services_paused:
                    resume_services(native_enabled)
                state["error_code"] = error.code
                if error.retryable:
                    delay = min(MAX_BACKOFF, 60 * 2 ** min(state["attempts"] - 1, 6))
                    state.update(state="deferred", next_attempt_at=int(time.time()) + delay)
                else:
                    state["state"] = "failed"
                    quarantine(release_id)
                write_state(state)
            return status()


def deadline_expired(signum, frame):
    raise OTAError("OTA_INSTALL_TIMEOUT", True)


@contextlib.contextmanager
def install_deadline():
    previous = signal.signal(signal.SIGALRM, deadline_expired)
    signal.alarm(900)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "recover", "status"))
    parser.add_argument("--release")
    parser.add_argument("--campaign")
    args = parser.parse_args()
    try:
        if os.geteuid() != 0:
            raise OTAError("OTA_ROOT_REQUIRED")
        if args.action == "install":
            with install_deadline():
                result = install(args.release or "", args.campaign or "")
        elif args.action == "recover":
            result = recover()
        else:
            result = status()
        print(json.dumps(result, sort_keys=True))
        return 1 if args.action == "install" and result.get("state") in ("failed", "rolled_back") else 0
    except (OTAError, OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        code = exc.code if isinstance(exc, OTAError) else "OTA_LOCAL_FAILURE"
        print(json.dumps({"error_code": code}))
        return 75 if code == "OTA_BUSY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
