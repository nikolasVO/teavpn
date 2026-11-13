#!/usr/bin/env python3
"""Pinned, local bootstrap client; no firmware flash and no bundled credentials.

The distributed copy is named installer.py. It runs from an offline Windows
bundle and speaks only to the explicitly pinned router over SSH. The detached
router transaction owns backup, crash recovery and health checks.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shlex
import socket
import stat
import sys
import tempfile
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bootstrap_runtime_ota as baseline

MAX_OUTPUT = 65536
MIGRATION_ROOT = '/etc/teavpn/bootstrap-migration'
TARGET_KEYS = {'format', 'device_id', 'ssh_fingerprint', 'board_name', 'openwrt', 'hosts', 'serial', 'router_id'}


class InstallError(Exception):
    """Fixed public error code; never a remote exception or HTTP body."""


def regular(path, limit):
    path = Path(path)
    if any(part.is_symlink() for part in (path, *path.absolute().parents)):
        raise InstallError('UNSAFE_BUNDLE_PATH')
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise InstallError('INVALID_BUNDLE_FILE')
    return path.read_bytes()


def load_target(bundle):
    target = json.loads(regular(bundle / 'target.json', 8192))
    if (not isinstance(target, dict) or set(target) != TARGET_KEYS or target.get('format') != 1
            or target.get('board_name') != 'xiaomi,mi-router-ax3000t' or target.get('openwrt') != '25.12.6'
            or not isinstance(target.get('hosts'), list) or not 1 <= len(target['hosts']) <= 4
            or not re.fullmatch(r'[A-Za-z0-9_./-]{1,96}', target.get('serial', ''))):
        raise InstallError('INVALID_TARGET')
    for host in target['hosts']:
        baseline.validate_target(host, target.get('ssh_fingerprint'), target.get('device_id'))
    if str(uuid.UUID(target['router_id'])) != target['router_id']:
        raise InstallError('INVALID_TARGET')
    return target


def verify_public_inventory(bundle):
    value = json.loads(regular(bundle / 'bundle-public.json', 65536))
    if not isinstance(value, dict) or set(value) != {'format', 'files'} or value.get('format') != 1:
        raise InstallError('INVALID_BUNDLE_INVENTORY')
    entries = value.get('files')
    if not isinstance(entries, list) or not 8 <= len(entries) <= 80:
        raise InstallError('INVALID_BUNDLE_INVENTORY')
    seen = set()
    for entry in entries:
        name = entry.get('path', '')
        if (set(entry) != {'path', 'size', 'sha256'} or not re.fullmatch(
                r'(?:installer\.py|target\.json|bootstrap_runtime_ota\.py|legacy_runtime_migration\.py|router_bootstrap_session\.py|manifest\.json|payload-[0-9]+)', name)
                or name in seen or type(entry.get('size')) is not int or not 0 < entry['size'] <= 2 * 1024 * 1024):
            raise InstallError('INVALID_BUNDLE_INVENTORY')
        data = regular(bundle / name, entry['size'])
        if len(data) != entry['size'] or hashlib.sha256(data).hexdigest() != entry.get('sha256'):
            raise InstallError('BUNDLE_HASH_MISMATCH')
        seen.add(name)
    if not {'installer.py', 'target.json', 'bootstrap_runtime_ota.py', 'legacy_runtime_migration.py', 'manifest.json'} <= seen:
        raise InstallError('INCOMPLETE_BUNDLE')
    plan = baseline.load_bundle(bundle)
    if any(record['file'] not in seen for record in plan['files']):
        raise InstallError('INCOMPLETE_BUNDLE')
    return plan


def public_report(bundle, value):
    """Only fixed public fields are written; no SSH/HTTP response or credentials."""
    allowed = {'state', 'code', 'baseline_healthy', 'management_enrolled', 'management_confirmed', 'firmware_flashed'}
    if set(value) - allowed:
        raise InstallError('INVALID_PUBLIC_REPORT')
    target = bundle / 'result.json'
    descriptor, temporary = tempfile.mkstemp(prefix='.result-', dir=bundle)
    try:
        with os.fdopen(descriptor, 'wb') as output:
            if hasattr(os, 'fchmod'):
                os.fchmod(output.fileno(), 0o600)
            output.write((json.dumps(value, ensure_ascii=False) + '\n').encode())
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def pinned_transport(target, password=None):
    import paramiko
    logging.getLogger('paramiko').setLevel(logging.CRITICAL)
    mismatch = False
    for host in target['hosts']:
        transport = None
        try:
            transport = paramiko.Transport(socket.create_connection((host, 22), timeout=4))
            transport.start_client(timeout=10)
            actual = 'SHA256:' + base64.b64encode(hashlib.sha256(
                transport.get_remote_server_key().asbytes()).digest()).decode().rstrip('=')
            if actual != target['ssh_fingerprint']:
                mismatch = True
                transport.close()
                continue
            # Never read or send the password before checking the factory pin.
            if password is None:
                password = getpass.getpass('Пароль панели / SSH этого роутера (ввод скрыт): ')
            transport.auth_password('root', password)
            return transport, password
        except paramiko.AuthenticationException:
            if transport:
                transport.close()
            raise InstallError('WRONG_ADMIN_PASSWORD') from None
        except (OSError, EOFError, paramiko.SSHException):
            if transport:
                transport.close()
    raise InstallError('SSH_HOSTKEY_MISMATCH' if mismatch else 'ROUTER_NOT_REACHABLE')


def remote(transport, command, data=None, timeout=60, allow_failure=False):
    channel = transport.open_session(timeout=10)
    channel.settimeout(timeout)
    try:
        channel.exec_command(command)
        if data is not None:
            channel.sendall(json.dumps(data, separators=(',', ':')).encode())
        channel.shutdown_write()
        deadline = time.monotonic() + timeout
        output, errors = bytearray(), 0
        while True:
            if channel.recv_ready():
                output.extend(channel.recv(8192))
                if len(output) > MAX_OUTPUT:
                    raise InstallError('REMOTE_REPLY_TOO_LARGE')
            if channel.recv_stderr_ready():
                errors += len(channel.recv_stderr(8192))
                if errors > MAX_OUTPUT:
                    raise InstallError('REMOTE_COMMAND_FAILED')
            if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                break
            if time.monotonic() >= deadline:
                raise InstallError('REMOTE_COMMAND_TIMEOUT')
            time.sleep(0.02)
        exit_code = channel.recv_exit_status()
        if exit_code and not allow_failure:
            raise InstallError('REMOTE_COMMAND_FAILED')
        value = json.loads(output)
        if not isinstance(value, dict):
            raise InstallError('INVALID_REMOTE_REPLY')
        return value
    finally:
        channel.close()


IDENTITY_SCRIPT = r'''
import json,sys,subprocess,stat
from pathlib import Path
request=json.load(sys.stdin)
try:
    board=json.loads(subprocess.check_output(['ubus','call','system','board'],timeout=10))
    path=Path('/etc/teavpn/device.json')
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode):raise ValueError()
    device=json.loads(path.read_text())
    ok=(device.get('id')==request['device_id'] and board.get('board_name')==request['board_name']
        and board.get('rootfs_type')=='squashfs' and board.get('release',{}).get('version')==request['openwrt'])
    state='new'
    journal=Path('/etc/teavpn/bootstrap-migration/journal.json')
    if journal.exists():
        saved=json.loads(journal.read_text())
        if saved.get('deviceId')!=request['device_id'] and not (saved.get('state')=='failed' and not saved.get('deviceId')):raise ValueError()
        state=saved.get('state')
        if state not in ('healthy','installing','awaiting_health','rolled_back','failed'):raise ValueError()
    fleet_path=Path('/etc/teavpn/fleet.json')
    enrolled=False
    if fleet_path.exists():
        saved=json.loads(fleet_path.read_text())
        if (saved.get('version')!=1 or saved.get('router_id')!=request['router_id']
                or saved.get('disabled') or not saved.get('agent_id') or not saved.get('agent_token')):raise ValueError()
        enrolled=True
    print(json.dumps({'identity_matches':ok,'migration_state':state,'management_enrolled':enrolled}))
except BaseException:
    print(json.dumps({'identity_matches':False}))
'''


def assert_identity(transport, target):
    value = remote(transport, '/usr/bin/python3 -c ' + shlex.quote(IDENTITY_SCRIPT),
              {key: target[key] for key in ('device_id', 'board_name', 'openwrt', 'router_id')})
    if value.get('identity_matches') is not True:
        raise InstallError('DEVICE_ID_OR_SYSTEM_MISMATCH')
    return value


STAGE_SCRIPT = r'''
import base64,hashlib,json,os,re,sys,tempfile
from pathlib import Path
request=json.load(sys.stdin)
try:
    folder=Path(request['job'])
    if not re.fullmatch(r'/etc/teavpn/bootstrap-incoming-[0-9a-f]{16}',str(folder)):raise ValueError()
    if any(p.is_symlink() for p in (folder,*folder.parents)):raise ValueError()
    folder.mkdir(mode=0o700,exist_ok=True)
    folder.chmod(0o700)
    name=request['name']
    if not re.fullmatch(r'(?:legacy_runtime_migration\.py|bootstrap_runtime_ota\.py|manifest\.json|payload-[0-9]+)',name):raise ValueError()
    raw=base64.b64decode(request['data'],validate=True)
    if len(raw)>2*1024*1024 or hashlib.sha256(raw).hexdigest()!=request['sha256']:raise ValueError()
    target=folder/name
    if target.is_symlink():raise ValueError()
    fd,tmp=tempfile.mkstemp(prefix='.upload-',dir=folder)
    try:
        with os.fdopen(fd,'wb') as output:
            os.fchmod(output.fileno(),0o600);output.write(raw);output.flush();os.fsync(output.fileno())
        os.replace(tmp,target)
        directory=os.open(folder,os.O_RDONLY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:Path(tmp).unlink(missing_ok=True)
    print(json.dumps({'staged':True}))
except BaseException:
    print(json.dumps({'staged':False}))
'''


def stage(transport, bundle, plan, target):
    key = hashlib.sha256(regular(bundle / 'manifest.json', 65536) + target['device_id'].encode()).hexdigest()[:16]
    job = '/etc/teavpn/bootstrap-incoming-' + key
    names = ['bootstrap_runtime_ota.py', 'legacy_runtime_migration.py', 'manifest.json']
    names.extend(record['file'] for record in plan['files'])
    command = '/usr/bin/python3 -c ' + shlex.quote(STAGE_SCRIPT)
    for name in names:
        data = regular(bundle / name, 2 * 1024 * 1024)
        result = remote(transport, command, {'job': job, 'name': name,
            'data': base64.b64encode(data).decode(), 'sha256': hashlib.sha256(data).hexdigest()})
        if result != {'staged': True}:
            raise InstallError('STAGING_FAILED')
    return job


def migration(transport, job, action, target=None):
    if action not in ('plan', 'launch', 'status') or action != 'status' and not re.fullmatch(r'/etc/teavpn/bootstrap-incoming-[0-9a-f]{16}', job):
        raise InstallError('INVALID_MIGRATION_COMMAND')
    path = MIGRATION_ROOT + '/migration.py' if action == 'status' else job + '/legacy_runtime_migration.py'
    command = '/usr/bin/python3 ' + shlex.quote(path) + ' ' + action
    if action in ('plan', 'launch'):
        command += ' --bundle ' + shlex.quote(job) + ' --expected-device-id ' + shlex.quote(target['device_id'])
    return remote(transport, command, timeout=90, allow_failure=True)


ENROLL_SCRIPT = r'''
import json,os,re,sys,tempfile,subprocess,time,uuid
from pathlib import Path
sys.path.insert(0,'/usr/lib/teavpn')
request=json.load(sys.stdin)
sent=False
try:
    import core,fleet_agent as fleet
    if core.read_json(core.CONFIG/'device.json',{}).get('id')!=request['device_id']:raise ValueError()
    state=json.loads(Path('/etc/teavpn/bootstrap-migration/journal.json').read_text())
    if state.get('state')!='healthy':raise ValueError()
    with core.lock('fleet-enrollment'):
        registration=fleet.credentials()
        if registration:
            if registration.get('router_id')!=request['router_id'] or registration.get('disabled'):raise ValueError()
        else:
            code=request['code']
            if not re.fullmatch(r'tven_[A-Za-z0-9_-]{43}',code):raise ValueError()
            identity=fleet.identity()
            serial=request['serial']
            if not re.fullmatch(r'[A-Za-z0-9_./-]{1,96}',serial):raise ValueError()
            if identity.get('serial') and identity['serial']!=serial:raise ValueError()
            identity['serial']=serial
            # The serial is a factory attestation from the public target card,
            # bound to the verified SSH host key and paired UUID before entry.
            try:
                sent=True
                reply=fleet.cloud('/enroll',{'enrollment_code':code,'kind':'router','identity':identity})
            except BaseException:
                print(json.dumps({'enrolled':False,'confirmed':False,'code':'ENROLLMENT_OUTCOME_UNKNOWN'}));sys.exit(0)
            if (reply.get('router_id')!=request['router_id'] or reply.get('kind')!='router'
                    or not re.fullmatch(r'tvfm_r_[A-Za-z0-9_-]{43}',reply.get('agent_token',''))
                    or str(uuid.UUID(reply.get('agent_id','')))!=reply['agent_id']):raise ValueError()
            registration={'version':1,**{k:reply[k] for k in ('agent_id','agent_token','router_id')}}
            path=core.CONFIG/'fleet.json'
            fd,tmp=tempfile.mkstemp(prefix='.fleet-',dir=core.CONFIG)
            try:
                with os.fdopen(fd,'wb') as output:
                    os.fchmod(output.fileno(),0o600)
                    output.write(json.dumps(registration).encode());output.flush();os.fsync(output.fileno())
                os.replace(tmp,path)
                directory=os.open(core.CONFIG,os.O_RDONLY)
                try:os.fsync(directory)
                finally:os.close(directory)
            finally:Path(tmp).unlink(missing_ok=True)
        confirmed=False
        try:
            fleet.cloud('/heartbeat',{'boot_id':fleet.boot_id(),'identity':fleet.identity(),
                'capabilities':fleet.capabilities()},registration['agent_token'])
            core.write_json(core.RUN/'fleet-status.json',{'last_contact_at':time.time(),'error_code':None})
            confirmed=True
        except BaseException:pass
    subprocess.run(['/etc/init.d/teavpn-fleet','enable'],check=True,capture_output=True,timeout=15)
    subprocess.run(['/etc/init.d/teavpn-fleet','start'],check=True,capture_output=True,timeout=15)
    print(json.dumps({'enrolled':True,'confirmed':confirmed,'code':'READY' if confirmed else 'MANAGEMENT_CONFIRMATION_PENDING'}))
except SystemExit:raise
except BaseException:
    print(json.dumps({'enrolled':False,'confirmed':False,'code':'ENROLLMENT_OUTCOME_UNKNOWN' if sent else 'ENROLLMENT_FAILED'}))
'''


def enroll(transport, target, code):
    if code and not re.fullmatch(r'tven_[A-Za-z0-9_-]{43}', code):
        raise InstallError('INVALID_ENROLLMENT_CODE')
    try:
        return remote(transport, '/usr/bin/python3 -c ' + shlex.quote(ENROLL_SCRIPT),
            {key: target[key] for key in ('device_id', 'serial', 'router_id')} | {'code': code}, timeout=120)
    except Exception:
        return {'enrolled': False, 'confirmed': False, 'code': 'ENROLLMENT_OUTCOME_UNKNOWN'}


MESSAGES = {
    'ROUTER_NOT_REACHABLE': 'Роутер недоступен. Подключите компьютер к его Wi-Fi или LAN и запустите файл снова.',
    'SSH_HOSTKEY_MISMATCH': 'SSH-ключ не совпал с заводской карточкой этого роутера. Установка остановлена.',
    'WRONG_ADMIN_PASSWORD': 'Пароль панели / SSH не подошёл. Запустите файл снова с верным паролем.',
    'DEVICE_ID_OR_SYSTEM_MISMATCH': 'Устройство или версия OpenWrt не совпали с комплектом. Установка остановлена.',
    'ENROLLMENT_OUTCOME_UNKNOWN': 'Результат регистрации не подтверждён. Перед повтором оператору нужно проверить подключение в панели TeaVPN и при необходимости перевыпустить код. Установленная система сохранена.',
    'MANAGEMENT_CONFIRMATION_PENDING': 'Ключ управления сохранён, но ответ сервера пока не подтверждён. Роутер продолжит попытки самостоятельно.',
}


def run(bundle, install_only=False):
    plan = verify_public_inventory(bundle)
    target = load_target(bundle)
    print('TeaVPN: обновление компонентов без перепрошивки OpenWrt.')
    print('Существующие Wi-Fi-сети, пароль и настройки провайдера сохраняются.')
    transport, password = pinned_transport(target)
    try:
        inspected = assert_identity(transport, target)
        print('Нужный роутер найден; заводской SSH-ключ и привязка устройства подтверждены.')
        code = ''
        if not install_only and not inspected.get('management_enrolled'):
            code = getpass.getpass('Свежий одноразовый код OTA от оператора TeaVPN (ввод скрыт): ').strip()
            if not re.fullmatch(r'tven_[A-Za-z0-9_-]{43}', code):
                raise InstallError('INVALID_ENROLLMENT_CODE')
        job = None
        if inspected.get('migration_state') not in ('healthy', 'installing', 'awaiting_health'):
            print('Передаю проверенный комплект на роутер…')
            job = stage(transport, bundle, plan, target)
            result = migration(transport, job, 'plan', target)
            if result.get('state') not in ('ready', 'healthy'):
                raise InstallError('MIGRATION_PREFLIGHT_FAILED')
            print('Роутер сохранит резервную копию и выполнит обновление самостоятельно.')
            launched = migration(transport, job, 'launch', target)
            if not launched.get('started') and launched.get('state') != 'healthy':
                raise InstallError('MIGRATION_START_NOT_CONFIRMED')
        deadline, last_state = time.monotonic() + 600, None
        while time.monotonic() < deadline:
            try:
                value = migration(transport, job, 'status')
            except Exception:
                transport.close()
                time.sleep(3)
                try:
                    transport, _ = pinned_transport(target, password)
                    assert_identity(transport, target)
                except Exception:
                    continue
                continue
            state = value.get('state')
            if state != last_state:
                print('Обновление: ' + {'installing': 'установка', 'awaiting_health': 'проверка',
                    'healthy': 'готово', 'rolled_back': 'восстановлена прежняя версия'}.get(state, 'подготовка'))
                last_state = state
            if state == 'healthy':
                break
            if state in ('rolled_back', 'failed', 'recovery_blocked'):
                raise InstallError('MIGRATION_ROLLED_BACK' if state == 'rolled_back' else 'MIGRATION_FAILED')
            time.sleep(3)
        else:
            raise InstallError('STATUS_NOT_CONFIRMED_RERUN_TO_CHECK')
        if install_only:
            report = {'state': 'installed', 'baseline_healthy': True, 'management_enrolled': False,
                'management_confirmed': False, 'firmware_flashed': False, 'code': 'ENROLLMENT_REQUIRED'}
            print('Компоненты обновлены. OTA ещё не подключено: запустите снова со свежим кодом оператора.')
        else:
            registered = enroll(transport, target, code)
            report = {'state': 'ready' if registered.get('confirmed') else 'enrollment_pending',
                'baseline_healthy': True, 'management_enrolled': bool(registered.get('enrolled')),
                'management_confirmed': bool(registered.get('confirmed')), 'firmware_flashed': False,
                'code': registered.get('code', 'ENROLLMENT_FAILED')}
            if registered.get('confirmed'):
                print('Готово: компоненты обновлены, управление подтверждено сервером. Следующие обновления TeaVPN могут приходить автоматически.')
            else:
                print(MESSAGES.get(report['code'], 'Компоненты установлены, но OTA пока не подключено. Сообщите оператору код ENROLLMENT_FAILED.'))
        public_report(bundle, report)
        return 0 if report['management_confirmed'] else 3
    finally:
        password = None
        transport.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--install-only', action='store_true', help='Explicitly defer separate management enrollment')
    args = parser.parse_args(argv)
    try:
        return run(args.bundle.resolve(), args.install_only)
    except KeyboardInterrupt:
        print('\nОкно закрыто. Если установка уже началась, роутер завершит её самостоятельно; для проверки запустите файл снова.')
        return 2
    except InstallError as error:
        code = str(error)
        print(MESSAGES.get(code, 'Операция не подтверждена. Код для оператора: ' + code))
        return 2
    except Exception:
        print('Операция не подтверждена. Код для оператора: LOCAL_BOOTSTRAP_FAILED. Секретные данные не выводятся.')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
