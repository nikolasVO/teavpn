#!/usr/bin/env python3
"""Prepare or install a local, pinned router update without flashing or internet.

Preparation is read-only with respect to the router. --apply installs an already
prepared bundle, backs up replaced files and UCI configuration, and launches a
detached transaction so changing the connected SSID cannot interrupt the update.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import inspect
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import socket
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE = ROOT / "artifacts/network-split-update"
DEFAULT_CARD = ROOT / "artifacts/private-wifi/bee945d72d551738/ACCESS.txt"
DEFAULT_PIN = ROOT / "artifacts/tools/xmir-patcher-16a46e350e3de2cb3415ab2cb652df53783998dc/ssh-final-openwrt-hostkey-pin.json"
MODULES = ("core.py", "engine.py", "api.py", "networking.py", "devices.py", "worker.py", "cgi.py", "fleet_agent.py",
           "controller.uc", "state.uc", "read-api.uc", "xray-gate.uc", "portal.py", "portal-api.uc")
DHCP_RECHECK_HOOK = "/etc/hotplug.d/iface/95-teavpn-dhcp-recheck"
VPN_SERVICE = "/etc/init.d/teavpn"
NATIVE_SERVICE = "/etc/init.d/teavpnd"
NATIVE_BINARY = "/usr/sbin/teavpnd"
NATIVE_MANIFEST = "/usr/share/teavpn/native.json"
DEVICE_HOOK = "/etc/hotplug.d/iface/96-teavpn-devices"
FIREWALL_HOOK = "/usr/lib/teavpn/firewall-hook"
XRAY_SERVICE = "/etc/init.d/teavpn-xray"
FLEET_SERVICE = "/etc/init.d/teavpn-fleet"
XRAY_LAUNCH = "/usr/lib/teavpn/xray-launch"
CGI_ENTRY = "/www/cgi-bin/teavpn"
CONTROLLER_HOOK = "/etc/hotplug.d/iface/97-teavpn-controller"
PORTAL_SETUP = "/etc/uci-defaults/91-teavpn-portal"
PORTAL_CGI = "/www/teavpn-portal/cgi-bin/teavpn-portal"
PORTAL_REDIRECT = "/www/teavpn-portal/cgi-bin/teavpn-captive-redirect"
PORTAL_INDEX = "/www/teavpn-portal/index.html"
RETAIN_LIST = "/lib/upgrade/keep.d/teavpn"
OTA_UPDATER = "/usr/libexec/teavpn-ota/updater.py"
OTA_LAUNCH = "/usr/libexec/teavpn-ota/launch"
OTA_SERVICE = "/etc/init.d/teavpn-ota"
OTA_PUBLIC_KEY = "/etc/teavpn/ota-keys/stable-2026.pub"
EXECUTABLES = (DHCP_RECHECK_HOOK, VPN_SERVICE, DEVICE_HOOK, FIREWALL_HOOK,
               XRAY_SERVICE, FLEET_SERVICE, XRAY_LAUNCH, CGI_ENTRY, CONTROLLER_HOOK,
               PORTAL_SETUP, PORTAL_CGI, PORTAL_REDIRECT, NATIVE_SERVICE,
               OTA_UPDATER, OTA_LAUNCH, OTA_SERVICE)
RUNTIME_SUPPORT = (*EXECUTABLES, RETAIN_LIST, PORTAL_INDEX, OTA_PUBLIC_KEY)
CONFIGS = ("/etc/config/network", "/etc/config/wireless", "/etc/config/dhcp", "/etc/config/firewall", "/etc/config/uhttpd")
PROTECTED = ("/etc/teavpn/device.json", "/etc/shadow")
JOB_RE = r"/etc/teavpn/network-update-[0-9a-f]{16}"


def private_write(path, data):
    path = Path(path)
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):
        raise ValueError("Отказ от записи через символическую ссылку")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".update-")
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def source_files(native_bundle=None):
    files = [("/usr/lib/teavpn/" + name, ROOT / "package/files/usr/lib/teavpn" / name) for name in MODULES]
    files.extend((target, ROOT / "package/files" / target.lstrip("/")) for target in RUNTIME_SUPPORT)
    files += [("/www/teavpn/index.html", ROOT / "ui/dist/index.html")]
    if native_bundle is not None:
        import native_runtime
        native_runtime.verify(native_bundle)
        files.extend(((NATIVE_BINARY, Path(native_bundle) / "teavpnd"),
                      (NATIVE_MANIFEST, Path(native_bundle) / "manifest.json")))
    assets = ROOT / "ui/dist/assets"
    if not assets.is_dir():
        raise ValueError("Сначала соберите локальную панель: npm --prefix routers/firmware/ui run build")
    for source in sorted(assets.iterdir()):
        if not re.fullmatch(r"index-[A-Za-z0-9_-]+\.(?:js|css)", source.name):
            raise ValueError("Неожиданный файл в сборке панели")
        files.append(("/www/teavpn/assets/" + source.name, source))
    return files


def allowed_target(target):
    return (target in {"/usr/lib/teavpn/" + n for n in MODULES}
            or target in RUNTIME_SUPPORT or target in (NATIVE_BINARY, NATIVE_MANIFEST)
            or target == "/www/teavpn/index.html"
            or bool(re.fullmatch(r"/www/teavpn/assets/index-[A-Za-z0-9_-]+\.(?:js|css)", target)))


def prepare(bundle, native_bundle=None):
    records = []
    for index, (target, source) in enumerate(source_files(native_bundle)):
        if source.is_symlink():
            raise ValueError("Символические ссылки в обновлении запрещены")
        data = source.read_bytes()
        if source.suffix == ".py":
            compile(data, str(source), "exec")
        name = "payload-" + str(index)
        private_write(bundle / name, data)
        records.append({"target": target, "file": name, "sha256": hashlib.sha256(data).hexdigest(),
                        "mode": 0o755 if target in EXECUTABLES or target == NATIVE_BINARY else 0o644})
    private_write(bundle / "manifest.json", json.dumps({"version": 1, "files": records}).encode())
    load_bundle(bundle)
    # Reuse the already installed local transport; the launcher never runs pip.
    python = ROOT / "artifacts/tools/quick-installer-venv/bin/python"
    launcher = "#!/bin/bash\nset -euo pipefail\n" + "exec " + " ".join(shlex.quote(str(v)) for v in
        (python, Path(__file__).resolve(), "--bundle", bundle.resolve(), "--apply")) + "\n"
    private_write(bundle / "Update-Router.command", launcher.encode())
    (bundle / "Update-Router.command").chmod(0o700)
    return records


def load_bundle(bundle):
    if bundle.is_symlink() or any(p.is_symlink() for p in bundle.absolute().parents):
        raise ValueError("Недопустимый каталог обновления")
    manifest = bundle / "manifest.json"
    if manifest.is_symlink():
        raise ValueError("Недопустимый манифест обновления")
    value = json.loads(manifest.read_bytes())
    files = value.get("files", [])
    if value.get("version") != 1 or not 5 <= len(files) <= 64:
        raise ValueError("Неверный манифест обновления")
    seen = set()
    for record in files:
        target, name = record.get("target", ""), record.get("file", "")
        if (not allowed_target(target) or target in seen or not re.fullmatch(r"payload-[0-9]+", name)
                or not re.fullmatch(r"[0-9a-f]{64}", record.get("sha256", ""))
                or record.get("mode", 0o644) != (0o755 if target in EXECUTABLES or target == NATIVE_BINARY else 0o644)):
            raise ValueError("Неверный путь в обновлении")
        seen.add(target)
        source = bundle / name
        if source.is_symlink() or source.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("Неверный файл обновления")
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != record["sha256"]:
            raise ValueError("Контрольная сумма обновления не совпала")
        if target.endswith(".py"):
            compile(data, target, "exec")
    if not {"/usr/lib/teavpn/" + name for name in MODULES}.issubset(seen):
        raise ValueError("Обновление содержит не все сетевые модули")
    if DHCP_RECHECK_HOOK not in seen:
        raise ValueError("Обновление не содержит восстановление DHCP; подготовьте новый набор")
    if VPN_SERVICE not in seen:
        raise ValueError("Обновление не содержит службу VPN; подготовьте новый набор")
    if not set(RUNTIME_SUPPORT).issubset(seen):
        raise ValueError("Обновление не содержит восстановление правил устройств; подготовьте новый набор")
    # The dispatcher, stable supervisor, installer and key must travel together.
    # Older local bundles cannot replace the dispatcher while omitting recovery.
    key = next(record for record in files if record["target"] == OTA_PUBLIC_KEY)
    try:
        lines = (bundle / key["file"]).read_bytes().decode("ascii").strip().splitlines()
        record = base64.b64decode(lines[1], validate=True)
        if len(lines) != 2 or not lines[0].startswith("untrusted comment: ") or len(record) != 42 or record[:2] != b"Ed":
            raise ValueError()
    except (ValueError, UnicodeError, IndexError):
        raise ValueError("Некорректный публичный ключ OTA; подготовьте новый набор") from None
    if (NATIVE_BINARY in seen) != (NATIVE_MANIFEST in seen):
        raise ValueError("Native runtime требует бинарник и манифест вместе")
    if NATIVE_BINARY in seen:
        import native_runtime
        binary = next(r for r in files if r["target"] == NATIVE_BINARY)
        metadata = next(r for r in files if r["target"] == NATIVE_MANIFEST)
        payload = (bundle / binary["file"]).read_bytes()
        manifest = json.loads((bundle / metadata["file"]).read_bytes())
        if native_runtime.manifest_for(payload, native_runtime.source_inventory()) != manifest:
            raise ValueError("Native runtime устарел или не соответствует исходникам")
    if "/www/teavpn/index.html" not in seen or not any(t.startswith("/www/teavpn/assets/") for t in seen):
        raise ValueError("Обновление не содержит панель")
    index = next(r for r in files if r["target"] == "/www/teavpn/index.html")
    html = (bundle / index["file"]).read_text()
    references = re.findall(r'''(?:src|href)=["'](?:\./|/teavpn/)?assets/([^"']+)["']''', html)
    if not references or any("/www/teavpn/assets/" + name not in seen for name in references):
        raise ValueError("Панель ссылается на отсутствующий файл обновления")
    return files


def direct_network(host):
    """Reject a VPN/proxy route before sending local administrator credentials."""
    address = ipaddress.IPv4Address(host)
    if not address.is_private:
        raise ValueError("Нужен локальный IPv4-адрес роутера")
    route = subprocess.run(["/sbin/route", "-n", "get", host], capture_output=True, text=True, timeout=8)
    fields = dict(line.strip().split(":", 1) for line in route.stdout.splitlines() if ":" in line)
    interface = fields.get("interface", "").strip()
    flags = fields.get("flags", "").upper()
    if route.returncode or not re.fullmatch(r"en[0-9]+", interface) or any(f in flags for f in ("GATEWAY", "REJECT", "BLACKHOLE")):
        raise ValueError("Подключитесь к Wi-Fi/LAN TeaVPN: нужен прямой локальный маршрут, без VPN на Mac")
    result = subprocess.run(["/sbin/ifconfig", interface], capture_output=True, text=True, timeout=8)
    if "status: active" not in result.stdout:
        raise ValueError("Локальное подключение к роутеру неактивно")
    matches = re.findall(r"\binet ([0-9.]+) netmask (0x[0-9a-f]+|[0-9.]+)", result.stdout)
    if not any(address in ipaddress.IPv4Network((ip, str(ipaddress.IPv4Address(int(mask, 16))) if mask.startswith("0x") else mask), strict=False)
               and ip != host for ip, mask in matches):
        raise ValueError("Mac должен получить адрес в локальной подсети TeaVPN")


def read_password(card):
    if card is None:
        return getpass.getpass("Текущий пароль панели/root: ")
    if card.is_symlink() or not stat.S_ISREG(card.stat().st_mode) or card.stat().st_mode & 0o077:
        raise ValueError("Карточка доступа должна быть приватным файлом 0600")
    prefix = "Пароль панели / SSH: "
    values = [line[len(prefix):] for line in card.read_text().splitlines() if line.startswith(prefix)]
    if len(values) != 1 or not values[0]:
        raise ValueError("В карточке не найден пароль панели/root")
    return values[0]


def connect(host, pin_path, card):
    import paramiko
    # Paramiko's default stderr logger can otherwise emit connection tracebacks.
    import logging
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
    pin = json.loads(pin_path.read_text())
    if pin.get("host") != host or not pin.get("physical_factory_bytes_match_verified_backup"):
        raise ValueError("Нужен ранее проверенный SSH pin именно этого роутера")
    transport = paramiko.Transport(socket.create_connection((host, 22), timeout=8))
    try:
        transport.start_client(timeout=10)
        fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(transport.get_remote_server_key().asbytes()).digest()).decode().rstrip("=")
        if fingerprint != pin["fingerprint"]:
            raise ValueError("SSH-ключ роутера изменился; обновление остановлено")
        transport.auth_password("root", read_password(card))
        return transport
    except BaseException:
        transport.close()
        raise


def remote(transport, command, data=None):
    channel = transport.open_session(timeout=15)
    channel.settimeout(60)
    try:
        channel.exec_command(command)
        if data is not None:
            channel.sendall(data)
        channel.shutdown_write()
        output = channel.makefile("rb").read(4 * 1024 * 1024)
        errors = channel.makefile_stderr("rb").read(65536)
        if channel.recv_exit_status():
            raise ValueError("Команда роутера завершилась ошибкой; секретный вывод скрыт")
        return output
    finally:
        channel.close()


def transaction(job):
    """Standalone remote job; source is bundled with its imports by the client."""
    import base64
    import hashlib
    import json
    import os
    from pathlib import Path
    import subprocess
    import sys
    import time

    folder = Path(job)
    plan = json.loads((folder / "plan.json").read_text())
    backup = json.loads((folder / "backup.json").read_text())

    def write(path, data, mode=0o644):
        path = Path(path)
        if path.is_symlink():
            raise RuntimeError("symlink_target")
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(".network-update-" + path.name)
        with temp.open("wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)

    def run(args, check=True):
        return subprocess.run(args, check=check, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)

    def restore():
        # Stop instances while their current launchers still exist. A rollback
        # to the legacy controller must not leave a second Xray owner alive.
        for service in ("teavpn", "teavpnd", "teavpn-xray", "teavpn-fleet"):
            try:
                run(["/etc/init.d/" + service, "stop"], check=False)
            except BaseException:
                pass
        if Path("/etc/init.d/teavpnd").is_file():
            try:
                run(["/etc/init.d/teavpnd", "disable"], check=False)
            except BaseException:
                pass
        for path, record in backup.items():
            if record is None:
                Path(path).unlink(missing_ok=True)
            else:
                write(path, base64.b64decode(record["data"]), record["mode"])
        success = True
        for args in (["uci", "revert", "network"], ["uci", "revert", "wireless"], ["uci", "revert", "dhcp"],
                     ["uci", "revert", "firewall"], ["uci", "revert", "uhttpd"], ["/etc/init.d/uhttpd", "reload"],
                     ["ubus", "call", "network", "reload"],
                     ["/etc/init.d/dnsmasq", "restart"], ["/etc/init.d/firewall", "restart"],
                     ["/sbin/wifi", "reload"], ["/etc/init.d/teavpn", "restart"]):
            try:
                result = run(args, check=False)
                success = getattr(result, "returncode", 0) == 0 and success
            except BaseException:
                success = False
        if Path("/etc/teavpn/fleet.json").is_file():
            try:
                run(["/etc/init.d/teavpn-fleet", "start"])
            except BaseException:
                success = False
        if plan.get("native_enabled") and Path("/usr/sbin/teavpnd").is_file() and Path("/etc/init.d/teavpnd").is_file():
            try:
                run(["/etc/init.d/teavpnd", "enable"])
                run(["/etc/init.d/teavpnd", "start"])
            except BaseException:
                success = False
        for path, record in backup.items():
            target = Path(path)
            if record is None:
                success = not target.exists() and success
            else:
                success = (target.is_file() and target.read_bytes() == base64.b64decode(record["data"])
                           and (target.stat().st_mode & 0o777) == record["mode"] and success)
        return success

    mutated = False
    try:
        write(folder / "started.json", b'{"started":true}', 0o600)
        time.sleep(3)
        for record in plan["files"]:
            data = (folder / record["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != record["sha256"]:
                raise RuntimeError("staged_hash_mismatch")
            if record["target"].endswith(".py"):
                compile(data, record["target"], "exec")
        mutated = True
        run(["/etc/init.d/teavpn-fleet", "stop"], check=False)
        run(["/etc/init.d/teavpn", "stop"])
        if Path("/etc/init.d/teavpnd").is_file():
            run(["/etc/init.d/teavpnd", "stop"], check=False)
        run(["/etc/init.d/teavpn-xray", "stop"], check=False)
        for record in plan["files"]:
            write(record["target"], (folder / record["file"]).read_bytes(), record.get("mode", 0o644))
        if any(record["target"] == "/usr/sbin/teavpnd" for record in plan["files"]):
            run(["/etc/init.d/teavpnd", "enable"])
            run(["/etc/init.d/teavpnd", "start"])
        else:
            # A compatibility update must not silently retain an older native
            # policy while installing newer Python/controller sources.
            run(["/etc/init.d/teavpnd", "disable"], check=False)
        run(["/bin/sh", "/etc/uci-defaults/91-teavpn-portal"])
        run(["/etc/init.d/uhttpd", "reload"])
        run(["/usr/bin/python3", "/usr/lib/teavpn/networking.py", "--no-reload"])
        # Scope the old LAN-wide guard to the new bridge before any radio reload.
        run(["/usr/bin/python3", "/usr/lib/teavpn/engine.py", "--firewall"])
        for args in (["ubus", "call", "network", "reload"], ["/etc/init.d/dnsmasq", "restart"],
                     ["/etc/init.d/firewall", "restart"], ["/sbin/wifi", "reload"], ["/etc/init.d/teavpn", "restart"]):
            run(args)
        for path, expected in plan["protected"].items():
            actual = hashlib.sha256(Path(path).read_bytes()).hexdigest() if Path(path).exists() else None
            if actual != expected:
                raise RuntimeError("protected_identity_changed")
        run(["/usr/bin/python3", "-c", "import sys;sys.path.insert(0,'/usr/lib/teavpn');import api;assert {'2g','5g','Vpn5g'} <= api.wireless_config().keys()"])
        result = {"installed": True, "firmware_flashed": False, "account_unchanged": True,
                  "internet_verified": False, "vpn_verified": False, "reconnect_to": "tea_5"}
    except BaseException as exc:
        restored = False
        if mutated:
            try:
                restored = restore()
            except BaseException:
                pass
        result = {"installed": False, "rollback_completed": restored, "error_type": type(exc).__name__}
    write(folder / "result.json", json.dumps(result).encode(), 0o600)


def install(transport, bundle, files):
    import secrets
    board = json.loads(remote(transport, "ubus call system board"))
    if board.get("board_name") != "xiaomi,mi-router-ax3000t" or board.get("rootfs_type") != "squashfs":
        raise ValueError("Обновление предназначено для установленного TeaVPN/OpenWrt на AX3000T")
    if any(record["target"] == NATIVE_BINARY for record in files) and board.get("release", {}).get("version") != "25.12.6":
        raise ValueError("Native runtime собран для OpenWrt 25.12.6; версия роутера не совпадает")
    job = "/etc/teavpn/network-update-" + secrets.token_hex(8)
    paths = CONFIGS + ("/etc/teavpn/settings.json",) + tuple(r["target"] for r in files)
    snapshot_code = '''import base64,hashlib,json,stat,sys
from pathlib import Path
request=json.load(sys.stdin)
backup={}
for name in request['paths']:
 p=Path(name)
 if p.is_symlink():raise ValueError('symlink_target')
 if not p.exists():backup[name]=None;continue
 info=p.stat()
 if not stat.S_ISREG(info.st_mode) or info.st_size>4*1024*1024:raise ValueError('invalid_backup_file')
 backup[name]={'data':base64.b64encode(p.read_bytes()).decode(),'mode':stat.S_IMODE(info.st_mode)}
protected={name:hashlib.sha256(Path(name).read_bytes()).hexdigest() if Path(name).exists() else None for name in request['protected']}
print(json.dumps({'backup':backup,'protected':protected,'native_enabled':Path('/etc/rc.d/S17teavpnd').exists()}))
'''
    snapshot = json.loads(remote(transport, "/usr/bin/python3 -c " + shlex.quote(snapshot_code),
                                 json.dumps({"paths": paths, "protected": PROTECTED}).encode()))
    backup_data = json.dumps(snapshot["backup"]).encode()
    private_write(bundle / (Path(job).name + "-backup.json"), backup_data)
    staged = {record["file"]: base64.b64encode((bundle / record["file"]).read_bytes()).decode() for record in files}
    staged["backup.json"] = base64.b64encode(backup_data).decode()
    staged["plan.json"] = base64.b64encode(json.dumps({"files": files, "protected": snapshot["protected"],
                                                     "native_enabled": snapshot.get("native_enabled", False)}).encode()).decode()
    staged["apply.py"] = base64.b64encode((inspect.getsource(transaction) + "\ntransaction(" + repr(job) + ")\n").encode()).decode()
    # OpenWrt Dropbear need not have an SFTP subsystem; transfer using the
    # already installed Python interpreter over authenticated SSH stdin.
    stage_code = '''import base64,json,os,sys
from pathlib import Path
request=json.load(sys.stdin)
folder=Path(request['job']);folder.mkdir(mode=0o700)
for name,value in request['files'].items():
 if Path(name).name!=name:raise ValueError('invalid_stage_name')
 fd=os.open(folder/name,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 with os.fdopen(fd,'wb') as out:out.write(base64.b64decode(value,validate=True))
'''
    remote(transport, "/usr/bin/python3 -c " + shlex.quote(stage_code), json.dumps({"job": job, "files": staged}).encode())
    private_write(bundle / "last-job.json", json.dumps({"job": job}).encode())
    launch_code = '''import json,subprocess,sys,time
from pathlib import Path
folder=Path(sys.argv[1])
with (folder/'job.log').open('ab') as log:
 child=subprocess.Popen([sys.executable,str(folder/'apply.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,close_fds=True)
for attempt in range(30):
 if (folder/'started.json').is_file():
  print(json.dumps({'started':True}));sys.exit(0)
 if child.poll() is not None:sys.exit(1)
 time.sleep(0.1)
sys.exit(1)
'''
    launched = json.loads(remote(transport, "/usr/bin/python3 -c " + shlex.quote(launch_code) + " " + shlex.quote(job)))
    if launched != {"started": True}:
        raise ValueError("Не подтверждён запуск обновления; проверьте --status")
    return job


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--apply", action="store_true")
    action.add_argument("--status", action="store_true")
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--native-bundle", type=Path, help="Include a verified teavpnd binary during preparation")
    parser.add_argument("--host", default="192.168.32.1")
    parser.add_argument("--pin", type=Path, default=DEFAULT_PIN)
    parser.add_argument("--credentials-file", type=Path, default=DEFAULT_CARD)
    parser.add_argument("--prompt-password", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.prepare:
            files = prepare(args.bundle, args.native_bundle)
        else:
            files = load_bundle(args.bundle)
        if not args.apply and not args.status:
            print("Локальное обновление готово: " + str(len(files)) + " файлов. Интернет при установке не нужен.")
            return 0
        if sys.platform != "darwin":
            raise ValueError("Этот помощник проверяет локальное подключение macOS")
        direct_network(args.host)
        transport = connect(args.host, args.pin, None if args.prompt_password else args.credentials_file)
        try:
            if args.status:
                job = json.loads((args.bundle / "last-job.json").read_text())["job"]
                if not re.fullmatch(JOB_RE, job):
                    raise ValueError("Недопустимый идентификатор обновления")
                print(remote(transport, "cat " + shlex.quote(job + "/result.json")).decode())
            else:
                install(transport, args.bundle, files)
                print("Обновление запущено на роутере. Подождите 1–2 минуты, подключитесь к tea_5 с прежним паролем Wi-Fi.")
                print("Панель: http://192.168.32.1/teavpn/ . Статус установки: та же команда с --status вместо --apply.")
        finally:
            transport.close()
        return 0
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception:
        print("Нет подтверждённого доступа к роутеру. Проверьте подключение, SSH pin и пароль панели/root; секреты не выводятся.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
