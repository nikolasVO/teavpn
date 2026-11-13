#!/usr/bin/env python3
"""Prepare a private-data-free baseline kit and inspect an explicitly pinned router.

This helper deliberately has no install action: legacy Python-only firmware
requires a separately reviewed network/runtime migration before OTA enrollment.
Both preparation and --check leave routers, server enrollment and settings intact.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import inspect
import ipaddress
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import socket
import stat
import sys
import tempfile
import uuid

FIRMWARE = Path(__file__).resolve().parents[1]
MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 8 * 1024 * 1024
LIB_FILES = frozenset(('core.py', 'engine.py', 'api.py', 'networking.py', 'devices.py', 'worker.py', 'cgi.py',
    'fleet_agent.py', 'controller.uc', 'state.uc', 'read-api.uc', 'xray-gate.uc', 'portal.py', 'portal-api.uc',
    'firewall-hook', 'xray-launch'))
SUPPORT = frozenset(('/etc/init.d/teavpn', '/etc/init.d/teavpnd', '/etc/init.d/teavpn-xray',
    '/etc/init.d/teavpn-fleet', '/etc/init.d/teavpn-ota', '/etc/hotplug.d/iface/95-teavpn-dhcp-recheck',
    '/etc/hotplug.d/iface/96-teavpn-devices', '/etc/hotplug.d/iface/97-teavpn-controller',
    '/etc/uci-defaults/91-teavpn-portal', '/lib/upgrade/keep.d/teavpn', '/www/cgi-bin/teavpn',
    '/www/teavpn-portal/cgi-bin/teavpn-portal', '/www/teavpn-portal/cgi-bin/teavpn-captive-redirect',
    '/www/teavpn-portal/index.html', '/usr/libexec/teavpn-ota/updater.py', '/usr/libexec/teavpn-ota/launch',
    '/usr/sbin/teavpnd', '/usr/share/teavpn/native.json'))


def private_write(path, data):
    path = Path(path).absolute()
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError('LOCAL_SYMLINK_FORBIDDEN')
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    descriptor, temporary = tempfile.mkstemp(prefix='.bootstrap-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def public_key_bytes(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
        raise ValueError('INVALID_PUBLIC_KEY')
    raw = path.read_bytes()
    try:
        lines = raw.decode('ascii').strip().splitlines()
        value = base64.b64decode(lines[1], validate=True)
        if len(lines) != 2 or not lines[0].startswith('untrusted comment: ') or len(value) != 42 or value[:2] != b'Ed':
            raise ValueError()
    except (ValueError, UnicodeError, IndexError):
        raise ValueError('INVALID_PUBLIC_KEY') from None
    return raw


def allowed_target(target, key_id):
    if not isinstance(target, str) or str(PurePosixPath(target)) != target or '..' in PurePosixPath(target).parts:
        return False
    return (target in SUPPORT or target == '/etc/teavpn/ota-keys/' + key_id + '.pub'
        or target.removeprefix('/usr/lib/teavpn/') in LIB_FILES and target.startswith('/usr/lib/teavpn/')
        or target == '/www/teavpn/index.html'
        or bool(re.fullmatch(r'/www/teavpn/assets/index-[A-Za-z0-9_-]+\.(?:js|css)', target)))


def source_files(native_bundle=None):
    # Imported only for preparation inside the repository. Its personalized
    # connection defaults are never copied, read or used by this helper.
    import update_network_split
    records = {target: source for target, source in update_network_split.source_files(native_bundle)
               if not target.startswith('/etc/teavpn/ota-keys/')}
    for relative in ('etc/init.d/teavpn-ota', 'usr/libexec/teavpn-ota/updater.py', 'usr/libexec/teavpn-ota/launch'):
        records['/' + relative] = FIRMWARE / 'package/files' / relative
    return sorted(records.items())


def prepare(bundle, public_key, key_id, native_bundle=None):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,31}', key_id):
        raise ValueError('INVALID_KEY_ID')
    key = public_key_bytes(public_key)
    records = []
    sources = source_files(native_bundle)
    for target, source in sources:
        if not allowed_target(target, key_id) or source.is_symlink() or not source.is_file():
            raise ValueError('UNSAFE_BOOTSTRAP_SOURCE')
        raw = source.read_bytes()
        if not 0 < len(raw) <= MAX_FILE:
            raise ValueError('BOOTSTRAP_SOURCE_TOO_LARGE')
        if target.endswith('.py'):
            compile(raw, target, 'exec')
        executable = (target.startswith(('/etc/init.d/', '/etc/hotplug.d/', '/etc/uci-defaults/'))
            or '/cgi-bin/' in target or target in ('/usr/lib/teavpn/firewall-hook', '/usr/lib/teavpn/xray-launch', '/usr/sbin/teavpnd', '/usr/libexec/teavpn-ota/updater.py', '/usr/libexec/teavpn-ota/launch'))
        name = 'payload-' + str(len(records))
        private_write(bundle / name, raw)
        records.append({'target': target, 'file': name, 'sha256': hashlib.sha256(raw).hexdigest(),
                        'size': len(raw), 'mode': 0o755 if executable else 0o644})
    name = 'payload-' + str(len(records))
    private_write(bundle / name, key)
    records.append({'target': '/etc/teavpn/ota-keys/' + key_id + '.pub', 'file': name,
                    'sha256': hashlib.sha256(key).hexdigest(), 'size': len(key), 'mode': 0o644})
    private_write(bundle / 'manifest.json', json.dumps({'format': 1, 'kind': 'trusted-baseline-review',
        'board': 'xiaomi,mi-router-ax3000t', 'openwrt': '25.12.6', 'key_id': key_id,
        'installation_supported': False, 'files': records}, sort_keys=True).encode())
    private_write(bundle / 'bootstrap_runtime_ota.py', Path(__file__).read_bytes())
    private_write(bundle / 'READ-ME.txt', INSTRUCTIONS.encode())
    return load_bundle(bundle)


def load_bundle(bundle):
    bundle = Path(bundle).absolute()
    if any(path.is_symlink() for path in (bundle, *bundle.parents)):
        raise ValueError('LOCAL_SYMLINK_FORBIDDEN')
    manifest = bundle / 'manifest.json'
    if manifest.is_symlink() or manifest.stat().st_size > 65536:
        raise ValueError('INVALID_BASELINE_MANIFEST')
    plan = json.loads(manifest.read_bytes())
    if (plan.get('format') != 1 or plan.get('kind') != 'trusted-baseline-review'
            or plan.get('installation_supported') is not False or plan.get('board') != 'xiaomi,mi-router-ax3000t'
            or plan.get('openwrt') != '25.12.6' or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,31}', plan.get('key_id', ''))):
        raise ValueError('INVALID_BASELINE_MANIFEST')
    files = plan.get('files')
    if not isinstance(files, list) or not 5 <= len(files) <= 64:
        raise ValueError('INVALID_BASELINE_MANIFEST')
    seen, total = set(), 0
    for record in files:
        target, name = record.get('target', ''), record.get('file', '')
        if (not allowed_target(target, plan['key_id']) or target in seen or not re.fullmatch(r'payload-[0-9]+', name)
                or type(record.get('size')) is not int or not 0 < record['size'] <= MAX_FILE
                or record.get('mode') not in (0o644, 0o755)):
            raise ValueError('INVALID_BASELINE_FILE')
        source = bundle / name
        if source.is_symlink() or not source.is_file() or source.stat().st_size != record['size']:
            raise ValueError('INVALID_BASELINE_FILE')
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != record.get('sha256'):
            raise ValueError('BASELINE_HASH_MISMATCH')
        seen.add(target)
        total += len(raw)
    required = {'/usr/libexec/teavpn-ota/updater.py', '/usr/libexec/teavpn-ota/launch', '/etc/init.d/teavpn-ota', '/etc/init.d/teavpn',
                '/usr/lib/teavpn/controller.uc', '/www/cgi-bin/teavpn', '/etc/teavpn/ota-keys/' + plan['key_id'] + '.pub'}
    if not required <= seen or total > MAX_TOTAL or (('/usr/sbin/teavpnd' in seen) != ('/usr/share/teavpn/native.json' in seen)):
        raise ValueError('INCOMPLETE_BASELINE')
    return plan


def validate_target(host, fingerprint, device_id):
    try:
        address = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        raise ValueError('PRIVATE_IPV4_REQUIRED') from None
    if not any(address in block for block in (ipaddress.IPv4Network('10.0.0.0/8'),
            ipaddress.IPv4Network('172.16.0.0/12'), ipaddress.IPv4Network('192.168.0.0/16'))):
        raise ValueError('PRIVATE_IPV4_REQUIRED')
    if not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}', fingerprint or ''):
        raise ValueError('TRUSTED_FINGERPRINT_REQUIRED')
    try:
        if str(uuid.UUID(device_id)) != device_id:
            raise ValueError()
    except (ValueError, AttributeError, TypeError):
        raise ValueError('EXPECTED_DEVICE_UUID_REQUIRED') from None


def password_from(card=None):
    if card is None:
        return getpass.getpass('Текущий пароль панели/root: ')
    card = Path(card)
    if (any(path.is_symlink() for path in (card, *card.absolute().parents))
            or not stat.S_ISREG(card.stat().st_mode) or card.stat().st_mode & 0o077):
        raise ValueError('PRIVATE_ACCESS_CARD_REQUIRED')
    prefix = 'Пароль панели / SSH: '
    values = [line[len(prefix):] for line in card.read_text().splitlines() if line.startswith(prefix)]
    if len(values) != 1 or not values[0]:
        raise ValueError('INVALID_ACCESS_CARD')
    return values[0]


def connect(host, fingerprint, device_id, card=None):
    validate_target(host, fingerprint, device_id)
    try:
        import paramiko
    except ImportError:
        raise ValueError('PARAMIKO_REQUIRED: используйте Python из quick-installer-venv или заранее установите paramiko на компьютере') from None
    logging.getLogger('paramiko').setLevel(logging.CRITICAL)
    transport = paramiko.Transport(socket.create_connection((host, 22), timeout=8))
    try:
        transport.start_client(timeout=10)
        actual = 'SHA256:' + base64.b64encode(hashlib.sha256(transport.get_remote_server_key().asbytes()).digest()).decode().rstrip('=')
        if actual != fingerprint:
            raise ValueError('SSH_HOSTKEY_MISMATCH')
        # The password is read only after verifying the operator's trusted pin.
        transport.auth_password('root', password_from(card))
        return transport
    except BaseException:
        transport.close()
        raise


def remote_preflight(expected_device_id):
    """Runs on the router; deliberately read-only and emits no credentials."""
    import json
    from pathlib import Path
    import shutil
    import subprocess

    def result(code, **fields):
        return {'ready_for_ota_bootstrap': code == 'CURRENT_BASELINE_READY', 'code': code,
                'router_modified': False, **fields}
    try:
        request = subprocess.run(['ubus', 'call', 'system', 'board'], capture_output=True, timeout=8)
        board = json.loads(request.stdout)
        if (request.returncode or board.get('board_name') != 'xiaomi,mi-router-ax3000t'
                or board.get('rootfs_type') != 'squashfs' or board.get('release', {}).get('version') != '25.12.6'):
            return result('UNSUPPORTED_BOARD_OR_OPENWRT')
        device = json.loads(Path('/etc/teavpn/device.json').read_text())
        if device.get('id') != expected_device_id:
            return result('DEVICE_ID_MISMATCH')
        missing = [name for name in ('python3', 'ucode', 'usign', 'ubus', 'uci', 'nft', 'uhttpd') if not shutil.which(name)]
        if missing:
            return result('BASELINE_PACKAGES_MISSING', missing_tools=missing)
        modules = ('fs', 'ubus', 'uloop', 'rtnl', 'digest', 'math')
        code = ''.join("import * as m%d from '%s';" % (i, name) for i, name in enumerate(modules))
        probe = subprocess.run(['ucode', '-e', code], capture_output=True, timeout=8)
        if probe.returncode:
            return result('BASELINE_UCODE_MODULES_MISSING', required_modules=list(modules))
        controller = Path('/usr/lib/teavpn/controller.uc')
        init = Path('/etc/init.d/teavpn')
        paths = ('/usr/lib/teavpn/state.uc', '/usr/lib/teavpn/read-api.uc', '/usr/lib/teavpn/worker.py', '/etc/init.d/teavpn-xray')
        if (not controller.is_file() or controller.is_symlink() or not init.is_file()
                or '/usr/bin/ucode' not in init.read_text() or not all(Path(path).is_file() for path in paths)):
            return result('LEGACY_BASELINE_MIGRATION_REQUIRED', preserves_network_until_manual_migration=True)
        fleet_path = Path('/etc/teavpn/fleet.json')
        fleet = json.loads(fleet_path.read_text()) if fleet_path.exists() else {}
        enrolled = bool(fleet.get('agent_id') and fleet.get('router_id') and fleet.get('agent_token') and not fleet.get('disabled'))
        return result('CURRENT_BASELINE_READY', fleet_enrolled=enrolled,
                      one_time_admin_enrollment_required=not enrolled, automatic_installation_started=False)
    except Exception:
        return result('PREFLIGHT_FAILED')


def check(transport, device_id):
    source = inspect.getsource(remote_preflight) + '\nimport json,sys\nprint(json.dumps(remote_preflight(json.load(sys.stdin)["device_id"])))\n'
    channel = transport.open_session(timeout=10)
    channel.settimeout(30)
    try:
        channel.exec_command('/usr/bin/python3 -c ' + shlex.quote(source))
        channel.sendall(json.dumps({'device_id': device_id}).encode())
        channel.shutdown_write()
        raw = channel.makefile('rb').read(32769)
        if channel.recv_exit_status() or len(raw) > 32768:
            raise ValueError('PREFLIGHT_FAILED')
        return json.loads(raw)
    finally:
        channel.close()


INSTRUCTIONS = '''TeaVPN — комплект для проверки и подготовки однократного перехода на OTA

Это комплект для проверки и технической подготовки, не автоматический установщик.
Он не содержит паролей, приватных ключей или привязки конкретного покупателя.
manifest.json: installation_supported=false. Файлы payload нельзя копировать на роутер вручную по одному.

1. На компьютере заранее подготовьте Python3 и paramiko. На исходном Mac можно использовать
   routers/firmware/artifacts/tools/quick-installer-venv/bin/python.
2. Подключитесь к Wi-Fi/LAN нужного роутера. Интернет для проверки не требуется.
3. Возьмите проверенный ранее SSH fingerprint и UUID устройства из приватного отчёта
   подготовки именно этого экземпляра. Не принимайте новый неизвестный ключ автоматически.
4. Запустите из каталога комплекта:
   python3 bootstrap_runtime_ota.py --check --bundle . --host <локальный_IP> --fingerprint <SHA256:...> --device-id <UUID>
   Пароль панели/root вводится скрыто. Можно указать --credentials-file с личной карточкой 0600.

LEGACY_BASELINE_MIGRATION_REQUIRED: старая Python-прошивка. Требуется однократная
проверенная миграция сетей и служб с резервной копией и восстановлением при сбое.
Этот комплект её не выполняет: она меняет сетевую схему и может прервать Wi-Fi.
Не запускайте персональный пилотный установщик и не используйте чужой образ/карточку.

CURRENT_BASELINE_READY означает только прохождение предварительной проверки.
Установка доверенного обновлятора и публичного ключа ещё не выполнена этим инструментом.
При fleet_enrolled=false администратор также должен создать запись именно этого
роутера и выдать одноразовый код регистрации; подписка VPN регистрацию управления не заменяет.

BASELINE_PACKAGES_MISSING / BASELINE_UCODE_MODULES_MISSING: сначала требуется подготовка
совместимой базовой системы. Этот инструмент не устанавливает APK и не перепрошивает устройство.

Проверка ничего не меняет на роутере и сервере. Полный sysupgrade не запускается.
Защита от отключения питания при обновлении компонентов TeaVPN не является
гарантией восстановления полного системного образа при записи NAND.
'''


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--prepare', action='store_true')
    actions.add_argument('--check', action='store_true')
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--public-key', type=Path)
    parser.add_argument('--key-id')
    parser.add_argument('--native-bundle', type=Path)
    parser.add_argument('--host')
    parser.add_argument('--fingerprint')
    parser.add_argument('--device-id')
    parser.add_argument('--credentials-file', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.prepare:
            if args.public_key is None or args.key_id is None:
                raise ValueError('PUBLIC_KEY_AND_KEY_ID_REQUIRED')
            plan = prepare(args.bundle, args.public_key, args.key_id, args.native_bundle)
            print(json.dumps({'prepared': True, 'files': len(plan['files']), 'installation_supported': False,
                              'contains_private_credentials': False}))
            return 0
        load_bundle(args.bundle)
        validate_target(args.host, args.fingerprint, args.device_id)
        transport = connect(args.host, args.fingerprint, args.device_id, args.credentials_file)
        try:
            value = check(transport, args.device_id)
        finally:
            transport.close()
        print(json.dumps(value, ensure_ascii=False))
        return 0 if value.get('ready_for_ota_bootstrap') else 2
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    except Exception:
        print('BOOTSTRAP_CHECK_FAILED: проверьте подключение и личные реквизиты; секретный вывод скрыт', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
