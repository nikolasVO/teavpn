#!/usr/bin/python3
"""Interactive first-update session executed ON the router via stock macOS SSH.

No program is installed on the Mac. This process owns only the interactive
handoff; the detached, journaled migration continues if the terminal disconnects.
"""
from __future__ import annotations

import argparse
import getpass
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parent))
import installer
import legacy_runtime_migration as migration


class SessionError(Exception):
    pass


def read_enrollment_code():
    """Refuse input when the terminal cannot guarantee hidden entry."""
    try:
        if not sys.stdin.isatty():
            raise ValueError()
        import termios
        termios.tcgetattr(sys.stdin.fileno())
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            return getpass.getpass('Код подключения (ввод скрыт): ').strip()
    except Exception:
        raise SessionError('HIDDEN_INPUT_UNAVAILABLE') from None


def request_identity(target):
    migration.identity(target['device_id'])
    state = migration.status()
    if state.get('deviceId') not in (None, target['device_id']):
        raise SessionError('DEVICE_ID_MISMATCH')
    return state


def enroll_here(target, code):
    """A bounded child gets the one-use code only through its private stdin."""
    request = {key: target[key] for key in ('device_id', 'serial', 'router_id')} | {'code': code}
    try:
        result = subprocess.run(['/usr/bin/python3', '-c', installer.ENROLL_SCRIPT],
            input=json.dumps(request).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=120, check=False)
        if result.returncode or len(result.stdout) > 8192:
            raise ValueError()
        value = json.loads(result.stdout)
        if (not isinstance(value, dict) or set(value) != {'enrolled', 'confirmed', 'code'}
                or type(value['enrolled']) is not bool or type(value['confirmed']) is not bool
                or value['code'] not in ('READY', 'MANAGEMENT_CONFIRMATION_PENDING', 'ENROLLMENT_FAILED', 'ENROLLMENT_OUTCOME_UNKNOWN')):
            raise ValueError()
        return value
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {'enrolled': False, 'confirmed': False, 'code': 'ENROLLMENT_OUTCOME_UNKNOWN'}


def existing_registration(target):
    # Import the new fleet module only after the durable migration commit.
    sys.path.insert(0, '/usr/lib/teavpn')
    import fleet_agent
    try:
        value = fleet_agent.credentials()
    except Exception:
        raise SessionError('MANAGEMENT_CREDENTIALS_INVALID') from None
    if value and (value.get('router_id') != target['router_id'] or value.get('disabled')):
        raise SessionError('MANAGEMENT_ID_MISMATCH')
    return bool(value)


def install(bundle):
    bundle = Path(bundle)
    if not bundle.is_absolute():
        raise SessionError('ABSOLUTE_BUNDLE_REQUIRED')
    installer.verify_public_inventory(bundle)
    target = installer.load_target(bundle)
    state = request_identity(target)
    print('TeaVPN: нужный роутер подтверждён. Обновляю компоненты без перепрошивки OpenWrt.', flush=True)
    print('Настройки провайдера, текущие Wi-Fi-сети и пароль сохраняются.', flush=True)
    if state.get('state') != 'healthy':
        if state.get('state') not in migration.ACTIVE:
            print('Проверяю комплект и ресурсы роутера…', flush=True)
            migration.plan(bundle, target['device_id'])
        print('Сохраняю резервную копию и запускаю обновление на роутере…', flush=True)
        migration.launch(bundle, target['device_id'])
        deadline, previous = time.monotonic() + 660, None
        while time.monotonic() < deadline:
            state = migration.status()
            current = state.get('state')
            if current != previous:
                print({'installing': 'Установка…', 'awaiting_health': 'Проверка новой версии…',
                    'healthy': 'Новая версия работает.', 'rolled_back': 'Восстановлена предыдущая версия.'
                }.get(current, 'Подготовка…'), flush=True)
                previous = current
            if current == 'healthy':
                break
            if current in ('rolled_back', 'failed'):
                raise SessionError(state.get('errorCode', 'MIGRATION_ROLLED_BACK'))
            time.sleep(2)
        else:
            raise SessionError('STATUS_NOT_CONFIRMED_RERUN_TO_CHECK')
    if state.get('deviceId') != target['device_id']:
        raise SessionError('DEVICE_ID_MISMATCH')
    print('Компоненты TeaVPN установлены; подключаю дальнейшие обновления с сервера.', flush=True)
    code = ''
    if not existing_registration(target):
        print('Для подключения OTA нужен свежий одноразовый код от владельца TeaVPN.', flush=True)
        code = read_enrollment_code()
        if not re.fullmatch(r'tven_[A-Za-z0-9_-]{43}', code):
            raise SessionError('INVALID_ENROLLMENT_CODE')
    result = enroll_here(target, code)
    if result['confirmed']:
        print('ГОТОВО. Сервер подтвердил управление. Следующие обновления TeaVPN могут приходить автоматически.', flush=True)
        return 0
    print(installer.MESSAGES.get(result['code'], 'Компоненты установлены, но OTA ещё не подключено.'), flush=True)
    print('Код для оператора: ' + result['code'], flush=True)
    return 3


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        return install(args.bundle)
    except KeyboardInterrupt:
        print('\nЕсли обновление уже началось, роутер завершит его самостоятельно. Для проверки запустите этот же файл ещё раз.', flush=True)
        return 2
    except (SessionError, migration.MigrationError, installer.InstallError) as error:
        code = str(error)
        if not re.fullmatch(r'[A-Z][A-Z0-9_]{1,95}', code):
            code = 'BOOTSTRAP_NOT_CONFIRMED'
        print('Операция не подтверждена. Код для оператора: ' + code, flush=True)
        return 2
    except Exception:
        print('Операция не подтверждена. Код для оператора: BOOTSTRAP_NOT_CONFIRMED. Секретный вывод скрыт.', flush=True)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
