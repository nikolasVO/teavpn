"""Local interactive wizard adapters. These functions never run as cloud jobs.

Passwords travel in memory or stdin, never command arguments, environment,
reports or logs. Factory writes remain in the reviewed per-unit factory driver.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

from . import StationError
from . import factory, network, private, readiness

XMIR_COMMIT = "16a46e350e3de2cb3415ab2cb652df53783998dc"
XMIR_ARCHIVE_SHA256 = "b33edcf1b5a6406d12428d681e0e117a86826a56fae7ed03ac99c1fc556bdc56"
BUILDER_IMAGE = "teavpn-openwrt-builder:25.12.6"
UNLOCK_METHOD = "xmir-pinned-rd23-v1"


def detect(home, config, router_id):
    """Read and retain this unit's identity, rejecting another box on resume."""
    context = factory.workspace_unit(home, config, router_id)
    route = network.audit(context["target"])
    identity = readiness.factory_identity(context["target"], route)
    factory.require(identity is not None, "FACTORY_RD23_1_0_90_REQUIRED")
    # init_info is unsigned; it identifies a candidate. MT7981 and the exact
    # flash layout are independently required over explicitly trusted SSH.
    previous = context["unit"].get("factory_identity")
    if previous:
        for field in ("model", "firmware_version", "mac", "serial"):
            if previous.get(field):
                factory.require(identity.get(field) == previous[field], "DIFFERENT_FACTORY_UNIT_ON_RESUME")
    factory.require(network.audit(context["target"]) == route, "LOCAL_ROUTE_CHANGED")
    context["unit"]["factory_identity"] = identity
    factory.save_unit(context)
    return identity


def credential_connector(password, base=None):
    """Reuse one hidden prompt within a stage, without saving its password."""
    base = base or factory.SSH

    def connect(route, fingerprint=None):
        connection = base(route, fingerprint)
        original = connection.authenticate

        def authenticate():
            value = password() if callable(password) else password
            factory.require(isinstance(value, str) and bool(value), "ROOT_PASSWORD_REQUIRED")
            return original(value)

        connection.authenticate = authenticate
        return connection

    return connect


def _run_private(args, *, cwd=None, payload=None, timeout=60, env=None, runner=None):
    """Discard private diagnostics; errors only expose a fixed code."""
    runner = runner or subprocess.run
    with tempfile.TemporaryFile() as output:
        try:
            result = runner(args, cwd=cwd, input=payload, stdout=output,
                            stderr=subprocess.STDOUT, timeout=timeout, env=env)
        except (OSError, subprocess.SubprocessError):
            raise StationError("LOCAL_INSTALLER_COMMAND_FAILED") from None
        factory.require(result.returncode == 0, "LOCAL_INSTALLER_COMMAND_FAILED")
        factory.require(output.tell() <= 8 * 1024 * 1024, "LOCAL_INSTALLER_OUTPUT_TOO_LARGE")


def builder_directory(path=None):
    directory = Path(path).expanduser().absolute() if path else Path(__file__).resolve().parents[2] / "firmware" / "build"
    factory.require(not directory.is_symlink() and not any(p.is_symlink() for p in directory.parents), "BUILDER_SOURCE_SYMLINK")
    for name in ("build_wifi.py", "build.py", "wifi_profile.py", "initial_wifi.py", "verify_wifi_payload.py", "release-lock.json", "in-container.sh"):
        factory.require((directory / name).is_file() and not (directory / name).is_symlink(), "LOCAL_REVIEWED_BUILDER_REQUIRED")
    firmware = directory.parent
    factory.require((firmware / "ui/dist/index.html").is_file() and (firmware / "package/files/usr/lib/teavpn/api.py").is_file(), "LOCAL_FIRMWARE_PAYLOAD_REQUIRED")
    return directory


def ensure_builder(builder_dir=None, runner=None):
    """Check an existing local builder; never pull or execute a remote script."""
    factory.require(sys.platform != "win32", "PERSONALIZED_BUILD_REQUIRES_MAC_OR_LINUX_BUILDER")
    directory = builder_directory(builder_dir)
    _run_private(["docker", "info", "--format", "{{.ServerVersion}}"], runner=runner)
    _run_private(["docker", "image", "inspect", BUILDER_IMAGE], runner=runner)
    return {"build_dir": str(directory), "python": sys.executable}


def build_profile(home, config, router_id, builder_dir=None, runner=None):
    """Build only this unit's new profile and verify both complete stages."""
    checked = ensure_builder(builder_dir, runner=runner)
    unit = factory.workspace_unit(home, config, router_id)["unit"]
    factory.require(unit.get("factory_fingerprint") and unit.get("backup_dir") and unit.get("profile_id"), "OWN_PIN_BACKUP_PROFILE_REQUIRED")
    release = Path(unit.get("release_dir", ""))
    factory.require(release.name == "release" and release.parent.name == unit["profile_id"], "UNIT_PROFILE_PATH_INVALID")
    if not release.exists():
        _run_private([checked["python"], str(Path(checked["build_dir"]) / "build_wifi.py"), "--profile", str(release.parent)],
                     timeout=1800, runner=runner)
    # A successful docker exit is not evidence of a safe personalized image.
    return factory.plan(home, config, router_id)


def verify_xmir(tool_root):
    root = Path(tool_root).expanduser().absolute()
    factory.require(root.name == "xmir-patcher-" + XMIR_COMMIT and not root.is_symlink()
                    and not any(p.is_symlink() for p in root.parents), "PINNED_SSH_TOOL_PATH_REQUIRED")
    archive = root / "upstream.zip"
    factory.require(archive.is_file() and not archive.is_symlink()
                    and hashlib.sha256(archive.read_bytes()).hexdigest() == XMIR_ARCHIVE_SHA256, "PINNED_SSH_TOOL_ARCHIVE_MISMATCH")
    source = root / "source"
    expected = set()
    prefix = "xmir-patcher-" + XMIR_COMMIT + "/"
    with zipfile.ZipFile(archive) as zipped:
        for entry in zipped.infolist():
            if entry.is_dir():
                continue
            factory.require(entry.filename.startswith(prefix), "PINNED_SSH_SOURCE_INVALID")
            relative = Path(entry.filename[len(prefix):])
            factory.require(relative.parts and not relative.is_absolute() and ".." not in relative.parts, "PINNED_SSH_SOURCE_INVALID")
            target = source / relative
            factory.require(not target.is_symlink() and not any(p.is_symlink() for p in target.parents)
                            and target.is_file() and hashlib.sha256(target.read_bytes()).digest() == hashlib.sha256(zipped.read(entry)).digest(), "PINNED_SSH_SOURCE_MODIFIED")
            expected.add(relative.as_posix())
    for target in source.rglob("*"):
        if target.is_file() and target.suffix.lower() in (".py", ".so", ".pyd"):
            factory.require(target.relative_to(source).as_posix() in expected, "UNREVIEWED_SSH_TOOL_MODULE")
    python = root / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    factory.require(python.is_file(), "PINNED_SSH_TOOL_PYTHON_REQUIRED")
    return source, python


# Isolated child: source was archive-verified by the parent. No upstream flash
# menu is imported. Temporary config/cache files are destroyed on child exit.
# The only listener is bound to the audited physical address; only this router
# may use it. Upstream diagnostics never reach the wizard's terminal or card.
XMIR_CHILD = r'''
import builtins, http.server, json, os, runpy, sys
data=json.loads(sys.stdin.readline())
os.umask(0o077)
sys.dont_write_bytecode=True
sys.path.insert(0, data['source'])
import requests
request=requests.sessions.Session.request
def bounded_request(self, method, url, *args, **kwargs):
    self.trust_env=False
    kwargs['allow_redirects']=False
    return request(self,method,url,*args,**kwargs)
requests.sessions.Session.request=bounded_request
init=http.server.HTTPServer.__init__
def local_listener(self,address,*args,**kwargs):
    if address[0] in ('','0.0.0.0'):
        address=(data['source_ip'],address[1])
    if address != (data['source_ip'],8080):
        raise RuntimeError('UNEXPECTED_CALLBACK_LISTENER')
    return init(self,address,*args,**kwargs)
http.server.HTTPServer.__init__=local_listener
http.server.HTTPServer.verify_request=lambda self,request,address: address[0] == data['ip']
import gateway
detect=gateway.Gateway.detect_device
def exact_unit(self,*args,**kwargs):
    result=detect(self,*args,**kwargs)
    if self.device_name!='RD23' or self.rom_version!='1.0.90':
        raise RuntimeError('FACTORY_IDENTITY_CHANGED')
    expected=data.get('mac')
    if expected and str(self.mac_address).lower()!=expected.lower():
        raise RuntimeError('FACTORY_UNIT_CHANGED')
    serial=data.get('serial')
    if serial and str((self.device_info or {}).get('id',''))!=serial:
        raise RuntimeError('FACTORY_SERIAL_CHANGED')
    return result
gateway.Gateway.detect_device=exact_unit
def approved_import(mod_name, gw):
    # The pinned gateway loader uses cwd-relative filenames. The wizard keeps
    # config.txt/tmp/outdir in an isolated workspace, so resolve only the three
    # reviewed SSH modules against the archive-verified immutable source tree.
    if mod_name not in ('connect6','connect5','connect7'):
        raise RuntimeError('UNAPPROVED_SSH_TOOL_MODULE')
    import importlib.util
    filename=os.path.join(data['source'],mod_name+'.py')
    spec=importlib.util.spec_from_file_location(mod_name,filename)
    module=importlib.util.module_from_spec(spec)
    sys.modules[mod_name]=module
    if gw is not None:
        module.inited_gw=gw
    spec.loader.exec_module(module)
gateway.import_module=approved_import
def hidden(prompt=''):
    if 'web password' in prompt.lower():
        return data['web_password']
    raise RuntimeError('UNEXPECTED_SSH_TOOL_PROMPT')
builtins.input=hidden
sys.argv=[os.path.join(data['source'],'connect.py'),data['ip']]
runpy.run_path(sys.argv[0],run_name='__main__')
'''


def _unlock_identity(identity):
    factory.require(isinstance(identity, dict) and identity.get("model") == "RD23"
                    and identity.get("firmware_version") == "1.0.90", "FACTORY_RD23_1_0_90_REQUIRED")
    result = {key: identity[key] for key in ("model", "firmware_version", "serial", "mac") if identity.get(key)}
    factory.require(bool(result.get("serial") or result.get("mac")), "FACTORY_STABLE_IDENTITY_REQUIRED")
    return result


def record_unlock(context, identity, fingerprint, *, origin="reviewed_worker"):
    """Persist an observed successful unlock before the separate SSH trust UI.

    A caller using owner_terminal_witness must have checked the exact live unit
    and unauthenticated host key against its successful local unlock transcript.
    This receipt neither trusts that key for authentication nor authorizes flash.
    """
    bound = _unlock_identity(identity)
    factory.require(origin in ("reviewed_worker", "owner_terminal_witness")
                    and isinstance(fingerprint, str)
                    and re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", fingerprint), "SSH_UNLOCK_RECEIPT_INVALID")
    unit = context["unit"]
    if unit.get("factory_identity"):
        factory.require(_unlock_identity(unit["factory_identity"]) == bound, "DIFFERENT_FACTORY_UNIT_ON_RESUME")
    factory.require(not unit.get("factory_fingerprint") or unit["factory_fingerprint"] == fingerprint, "UNIT_SSH_HOSTKEY_MISMATCH")
    unit["ssh_unlock"] = {"version": 1, "method": UNLOCK_METHOD, "origin": origin, "identity": bound,
                          "fingerprint": fingerprint, "password_mode": "xmir_temporary_root",
                          "confirmed_at": datetime.now(timezone.utc).isoformat()}
    factory.save_unit(context)
    return unit["ssh_unlock"]


def _known_unlock(context, identity, fingerprint):
    receipt = context["unit"].get("ssh_unlock")
    if receipt is None:
        return False
    factory.require(isinstance(receipt, dict) and type(receipt.get("version")) is int
                    and receipt.get("version") == 1 and receipt.get("method") == UNLOCK_METHOD
                    and receipt.get("origin") in ("reviewed_worker", "owner_terminal_witness")
                    and receipt.get("identity") == _unlock_identity(identity)
                    and receipt.get("fingerprint") == fingerprint
                    and receipt.get("password_mode") == "xmir_temporary_root"
                    and isinstance(receipt.get("confirmed_at"), str), "SSH_UNLOCK_RECEIPT_MISMATCH")
    return True


def _ssh_banner(route):
    """Read a bounded SSH identification line; never send authentication data."""
    import socket
    try:
        connection = socket.create_connection((route["target"], 22), timeout=4,
                                               source_address=(route["source_ip"], 0))
    except OSError:
        return False
    with connection:
        connection.settimeout(4)
        raw = bytearray()
        try:
            while len(raw) <= 512 and b"\n" not in raw:
                chunk = connection.recv(min(128, 513 - len(raw)))
                if not chunk:
                    break
                raw.extend(chunk)
        except OSError:
            raise StationError("FACTORY_SSH_BANNER_UNCONFIRMED") from None
        first_line = bytes(raw).partition(b"\n")[0] + b"\n"
        factory.require(len(raw) <= 512 and b"\n" in raw and bool(re.fullmatch(
            rb"SSH-2\.0-[A-Za-z0-9_.+\-]{1,80}(?: [\x20-\x7e]{0,128})?\r?\n", first_line)), "FACTORY_SSH_BANNER_UNCONFIRMED")
        return True


def _ssh_fingerprint(route, connector=None):
    """Perform key exchange only. The trust prompt and auth remain separate."""
    connection = None
    try:
        connection = (connector or factory.SSH)(route)
        fingerprint = connection.fingerprint
        factory.require(isinstance(fingerprint, str) and re.fullmatch(
            r"SHA256:[A-Za-z0-9+/]{43}", fingerprint), "FACTORY_SSH_HANDSHAKE_UNCONFIRMED")
        return fingerprint
    except StationError:
        raise
    except Exception:
        raise StationError("FACTORY_SSH_HANDSHAKE_UNCONFIRMED") from None
    finally:
        if connection is not None:
            connection.close()


def enable_ssh(home, config, router_id, web_password, tool_root=None, runner=None):
    """Explicitly unlock SSH only, after the wizard's local setup confirmation.

    Stock unlock temporarily sets root to 'root'. It is kept in memory for the
    backup and first stage, then replaced by the unit's chosen panel password.
    Windows can use the generic factory driver with a prepared per-unit release;
    this initial unlock entry is restricted until its firewall flow is verified.
    """
    factory.operator_terminal()
    factory.require(sys.platform != "win32", "FIRST_SSH_UNLOCK_REQUIRES_REVIEWED_MAC_STATION")
    identity = detect(home, config, router_id)
    factory.require(identity.get("initialized") is not False, "COMPLETE_XIAOMI_INITIAL_SETUP_FIRST")
    context = factory.workspace_unit(home, config, router_id)
    factory.require(not context["unit"].get("initial_attempt"), "PREVIOUS_FLASH_ATTEMPT_REQUIRES_REVIEW")
    route = network.audit(context["target"])
    if _ssh_banner(route):
        fingerprint = _ssh_fingerprint(route)
        known = _known_unlock(context, identity, fingerprint)
        factory.require(network.audit(context["target"]) == route, "LOCAL_ROUTE_CHANGED")
        return {"enabled": True, "root_password": "root" if known else None, "password_required": not known,
                "factory_identity": identity, "observed_fingerprint": fingerprint}
    web_password = web_password() if callable(web_password) else web_password
    factory.require(isinstance(web_password, str) and bool(web_password) and len(web_password) <= 256, "FACTORY_WEB_PASSWORD_REQUIRED")
    root = (Path(tool_root) if tool_root else Path(__file__).resolve().parents[2] / "firmware" / "artifacts/tools" / ("xmir-patcher-" + XMIR_COMMIT))
    source, python = verify_xmir(root)
    # Check that the audited address can host the one short-lived callback.
    import socket
    try:
        with socket.socket() as callback:
            callback.bind((route["source_ip"], 8080))
    except OSError:
        raise StationError("LOCAL_CALLBACK_8080_UNAVAILABLE") from None
    payload = json.dumps({"source": str(source), "source_ip": route["source_ip"], "ip": route["target"],
                          "mac": identity.get("mac"), "serial": identity.get("serial"), "web_password": web_password}).encode()
    environment = {k: v for k, v in os.environ.items() if k != "XMiR_cfg" and "proxy" not in k.lower()}
    factory.require(network.audit(context["target"]) == route, "LOCAL_ROUTE_CHANGED")
    with tempfile.TemporaryDirectory(prefix="teavpn-ssh-unlock-") as work:
        private.protect(work, directory=True)
        _run_private([str(python), "-c", XMIR_CHILD], cwd=work, payload=payload, timeout=240, env=environment, runner=runner)
    payload = None
    factory.require(network.audit(context["target"]) == route, "LOCAL_ROUTE_CHANGED_AFTER_SSH_UNLOCK")
    factory.require(_ssh_banner(route), "SSH_UNLOCK_NOT_CONFIRMED")
    fingerprint = _ssh_fingerprint(route)
    factory.require(network.audit(context["target"]) == route, "LOCAL_ROUTE_CHANGED_AFTER_SSH_UNLOCK")
    record_unlock(context, identity, fingerprint)
    # This records only this reviewed helper's known temporary password mode.
    # Explicit host-key trust, authentication, SoC/layout and own-backup checks
    # are still separate mandatory stages before a firmware upload.
    return {"enabled": True, "root_password": "root", "password_required": False,
            "factory_identity": identity, "observed_fingerprint": fingerprint}
