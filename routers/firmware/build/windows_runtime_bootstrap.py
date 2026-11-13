#!/usr/bin/env python3
"""Build an offline Windows launcher around a reviewed, credential-free client kit.

The embedded interpreter and wheels are immutable, SHA256-pinned upstream files.
No pip, system Python, administrator permission or Windows SSH feature is needed.
The input kit is explicitly enumerated by bundle-public.json; never point this
builder at a router's private access directory.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import urllib.parse
import urllib.request
import uuid
import zipfile

PYTHON_VERSION = '3.14.10'
PACKAGE_NAME = 'TeaVPN-Update-Windows'
MAX_CLIENT_FILE = 2 * 1024 * 1024
MAX_CLIENT_TOTAL = 12 * 1024 * 1024
MAX_EXTRACTED = 100 * 1024 * 1024

# Python SHA256 is the SHA2_256 subject from the matching official .sigstore
# bundle. Wheel hashes/sizes are from the exact-version PyPI JSON endpoints.
# Refreshing these pins is an explicit source change, never a build-time lookup.
DOWNLOADS = (
    {'filename': 'python-3.14.10-embed-amd64.zip', 'kind': 'python', 'size': 12619664,
     'url': 'https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip',
     'sha256': '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159',
     'source': 'https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip.sigstore'},
    {'filename': 'paramiko-5.1.0-py3-none-any.whl', 'kind': 'wheel', 'size': 211623,
     'url': 'https://files.pythonhosted.org/packages/13/45/fa0e8d70cb25d2dae06bc238e580a84834f6ca53a4e2408cccc19a78db7b/paramiko-5.1.0-py3-none-any.whl',
     'sha256': 'd9fe6d67a9d0bbf3eb85b051d26ab850b678c02d060f32915b944e5ca6d0d9e1',
     'source': 'https://pypi.org/pypi/paramiko/5.1.0/json'},
    {'filename': 'cryptography-50.0.2-cp311-abi3-win_amd64.whl', 'kind': 'wheel', 'size': 3824692,
     'url': 'https://files.pythonhosted.org/packages/9a/4f/adfc442765721292fff86d314ce385d3249d22db42295c0dd057727b60f3/cryptography-50.0.2-cp311-abi3-win_amd64.whl',
     'sha256': '7afa5a6602a9f29af1f3a2965f831bae7c9d5d597b7cbb716d41ab3b7d89879c',
     'source': 'https://pypi.org/pypi/cryptography/50.0.2/json'},
    {'filename': 'bcrypt-5.0.0-cp39-abi3-win_amd64.whl', 'kind': 'wheel', 'size': 150912,
     'url': 'https://files.pythonhosted.org/packages/9f/b9/9d9a641194a730bda138b3dfe53f584d61c58cd5230e37566e83ec2ffa0d/bcrypt-5.0.0-cp39-abi3-win_amd64.whl',
     'sha256': '64ee8434b0da054d830fa8e89e1c8bf30061d539044a39524ff7dec90481e5c2',
     'source': 'https://pypi.org/pypi/bcrypt/5.0.0/json'},
    {'filename': 'pynacl-1.6.2-cp38-abi3-win_amd64.whl', 'kind': 'wheel', 'size': 239754,
     'url': 'https://files.pythonhosted.org/packages/41/ad/334600e8cacc7d86587fe5f565480fde569dfb487389c8e1be56ac21d8ac/pynacl-1.6.2-cp38-abi3-win_amd64.whl',
     'sha256': '62985f233210dee6548c223301b6c25440852e13d59a8b81490203c3227c5ba0',
     'source': 'https://pypi.org/pypi/pynacl/1.6.2/json'},
    {'filename': 'cffi-2.1.1-cp314-cp314-win_amd64.whl', 'kind': 'wheel', 'size': 187949,
     'url': 'https://files.pythonhosted.org/packages/a7/06/1c3e01e3ba14c39f6d10bfbac52753b7e22259e38088e5cfe1d704918690/cffi-2.1.1-cp314-cp314-win_amd64.whl',
     'sha256': '3222ba5d678f80a030e6afbcc33dc1ae5cb45facabb61cee2c7016b8432fde48',
     'source': 'https://pypi.org/pypi/cffi/2.1.1/json'},
    {'filename': 'pycparser-3.12-py3-none-any.whl', 'kind': 'wheel', 'size': 62600,
     'url': 'https://files.pythonhosted.org/packages/b6/ae/315bbeee126a769cbde43cf4908acb4b40408d8bf8bbf334dd7368d8dadf/pycparser-3.12-py3-none-any.whl',
     'sha256': 'a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e',
     'source': 'https://pypi.org/pypi/pycparser/3.12/json'},
    {'filename': 'invoke-3.0.3-py3-none-any.whl', 'kind': 'wheel', 'size': 160958,
     'url': 'https://files.pythonhosted.org/packages/5a/de/bbc12563bbf979618d17625a4e753ff7a078523e28d870d3626daa97261a/invoke-3.0.3-py3-none-any.whl',
     'sha256': 'f11327165e5cbb89b2ad1d88d3292b5113332c43b8553b494da435d6ec6f5053',
     'source': 'https://pypi.org/pypi/invoke/3.0.3/json'},
)

LAUNCHER = r'''@echo off
setlocal
chcp 65001 >nul
title TeaVPN - One-time router update
if /I "%PROCESSOR_ARCHITECTURE%"=="x86" if not defined PROCESSOR_ARCHITEW6432 (
  echo This package needs 64-bit Windows 10 or 11. See START-HERE.txt.
  pause
  exit /b 2
)
if /I "%PROCESSOR_ARCHITECTURE%"=="ARM64" (
  echo This x64 package does not support Windows ARM. See START-HERE.txt.
  pause
  exit /b 2
)
if not exist "%~dp0runtime\python.exe" (
  echo Extract ALL files from the ZIP first. See START-HERE.txt.
  pause
  exit /b 2
)
"%~dp0runtime\python.exe" -I "%~dp0app\installer.py" --bundle "%~dp0app"
set "TEAVPN_UPDATE_RESULT=%ERRORLEVEL%"
echo.
if not "%TEAVPN_UPDATE_RESULT%"=="0" echo Update did not finish. Read the message above; do not reflash the router.
pause
exit /b %TEAVPN_UPDATE_RESULT%
'''

INSTRUCTIONS = '''TeaVPN — первое обновление роутера с Windows

Этот комплект рассчитан на Windows 10/11, 64-разрядную систему x64.
Разрядность: Параметры → Система → О системе → Тип системы.
Для 32-разрядной Windows и Windows ARM нужен другой комплект.
Python, SSH, Docker и права администратора не требуются.

1. Скачайте ZIP целиком. Нажмите правой кнопкой → «Извлечь всё».
   Не запускайте программу прямо из просмотра ZIP.
2. Подключите компьютер к Wi-Fi или LAN именно обновляемого TeaVPN-роутера.
   Кабель провайдера оставьте в WAN; настройки PPPoE менять не нужно.
3. В распакованной папке откройте Run-Update.cmd двойным щелчком.
4. Программа сначала проверит ключ SSH и идентификатор именно этого роутера,
   затем попросит текущий пароль администратора/root. При вводе пароль не виден.
   Пароль вводится только в этом окне; в комплекте и журнале его нет.
5. Введите свежий одноразовый код подключения к управлению, отдельно
   выданный оператором TeaVPN. При обычном запуске этот код обязателен;
   в ZIP его нет. Если код истёк или результат регистрации неизвестен,
   оператор проверит состояние и при необходимости выдаст новый код.
6. Дождитесь итогового сообщения. При разрыве Wi-Fi заново подключитесь
   к сети этого роутера. Если программа предлагает повторить проверку,
   запустите тот же Run-Update.cmd снова. Не запускайте Reflash-Router.command.

Это обновление приложения TeaVPN и переход на поддержку OTA; ядро Linux
и OpenWrt целиком не перепрошиваются. Перед изменениями программа проверяет
модель, систему, свободное место и комплект файлов. Она сохраняет настройки
провайдера, Wi-Fi, пароль администратора и привязку устройства.
Существующие названия и схема Wi-Fi сохраняются: этот первый переход
не создаёт три новые сети teavpn_5, tea_5 и tea_2.4 на старом роутере.

Скачивать файлы во время этой установки не нужно: они уже находятся в ZIP.
После подключения управления следующие версии приложения могут приходить
с сервера автоматически. До успешного подключения управления автономная
установка приложения сама по себе ещё не включает серверное OTA.

Во время первого перехода обеспечьте постоянное питание роутера. Защита
обновлений приложения и восстановление после прерванной записи полного
образа OpenWrt — разные вещи; этот комплект полного образа не содержит.
Если питание пропало, включите роутер, дождитесь появления его Wi-Fi
и повторите проверку этим же комплектом. При ошибке сохраните её код.

Не отключайте антивирус или защиту Windows ради запуска. Если Windows
блокирует программу, передайте владельцу TeaVPN точный текст сообщения.
'''


def safe_path(value):
    if (not isinstance(value, str) or value in ('', '.') or len(value) > 180 or '\\' in value
            or not re.fullmatch(r'[A-Za-z0-9_./-]+', value)
            or str(PurePosixPath(value)) != value or '..' in PurePosixPath(value).parts
            or value.startswith('/') or ':' in value):
        raise ValueError('UNSAFE_RELATIVE_PATH')
    for part in PurePosixPath(value).parts:
        if part.endswith(('.', ' ')) or part.split('.')[0].upper() in (
                'CON', 'PRN', 'AUX', 'NUL', *('COM' + str(i) for i in range(1, 10)),
                *('LPT' + str(i) for i in range(1, 10))):
            raise ValueError('UNSAFE_WINDOWS_PATH')
    return value


def no_symlinks(path):
    path = Path(path).absolute()
    if any(value.is_symlink() for value in (path, *path.parents)):
        raise ValueError('LOCAL_SYMLINK_FORBIDDEN')
    return path


def checked_bytes(path, size, digest):
    path = no_symlinks(path)
    if (not path.is_file() or path.stat().st_size != size
            or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)):
        raise ValueError('FILE_SIZE_OR_HASH_INVALID')
    value = path.read_bytes()
    if hashlib.sha256(value).hexdigest() != digest:
        raise ValueError('FILE_HASH_MISMATCH')
    return value


def validate_target(raw):
    target = json.loads(raw)
    if (not isinstance(target, dict) or set(target) != {'format', 'device_id', 'ssh_fingerprint',
            'board_name', 'openwrt', 'hosts', 'serial', 'router_id'} or type(target['format']) is not int or target['format'] != 1
            or target['board_name'] != 'xiaomi,mi-router-ax3000t' or target['openwrt'] != '25.12.6'
            or not isinstance(target['ssh_fingerprint'], str)
            or not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}', target['ssh_fingerprint'])
            or not isinstance(target['serial'], str)
            or not re.fullmatch(r'[A-Za-z0-9/-]{1,64}', target['serial'])):
        raise ValueError('PUBLIC_TARGET_INVALID')
    try:
        if str(uuid.UUID(target['device_id'])) != target['device_id']:
            raise ValueError()
        if str(uuid.UUID(target['router_id'])) != target['router_id']:
            raise ValueError()
        hosts = target['hosts']
        if not isinstance(hosts, list) or not 1 <= len(hosts) <= 4 or len(set(hosts)) != len(hosts):
            raise ValueError()
        ranges = tuple(map(ipaddress.IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
        if any(not any(ipaddress.IPv4Address(host) in block for block in ranges) for host in hosts):
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError('PUBLIC_TARGET_INVALID') from None
    return target


def load_client(root):
    root = no_symlinks(root)
    source = root / 'bundle-public.json'
    if source.is_symlink() or source.stat().st_size > 65536:
        raise ValueError('PUBLIC_MANIFEST_INVALID')
    manifest = json.loads(source.read_bytes())
    if (not isinstance(manifest, dict) or set(manifest) != {'format', 'files'}
            or type(manifest['format']) is not int or manifest['format'] != 1 or not isinstance(manifest['files'], list)
            or not 2 <= len(manifest['files']) <= 128):
        raise ValueError('PUBLIC_MANIFEST_INVALID')
    records, seen, casefolded, total = [], set(), set(), 0
    for record in manifest['files']:
        if not isinstance(record, dict) or set(record) != {'path', 'sha256', 'size'}:
            raise ValueError('PUBLIC_MANIFEST_INVALID')
        name = safe_path(record['path'])
        if (name in seen or name.casefold() in casefolded or name == 'bundle-public.json'
                or type(record['size']) is not int or not 0 < record['size'] <= MAX_CLIENT_FILE
                or any(part.casefold() in ('private', 'credentials', 'access.txt', '.env', 'fleet.json', 'device.json')
                       for part in PurePosixPath(name).parts)
                or PurePosixPath(name).suffix.casefold() in ('.sec', '.pem', '.key', '.p12', '.pfx')):
            raise ValueError('PRIVATE_OR_INVALID_CLIENT_FILE')
        value = checked_bytes(root / name, record['size'], record['sha256'])
        if re.search(br'-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----', value):
            raise ValueError('PRIVATE_KEY_IN_CLIENT')
        if name == 'target.json':
            validate_target(value)
        records.append((name, value))
        seen.add(name)
        casefolded.add(name.casefold())
        total += len(value)
    if not {'installer.py', 'target.json'} <= seen or total > MAX_CLIENT_TOTAL:
        raise ValueError('INCOMPLETE_CLIENT')
    actual = set()
    for value in root.rglob('*'):
        no_symlinks(value)
        if value.is_file():
            actual.add(value.relative_to(root).as_posix())
    if actual != seen | {'bundle-public.json'}:
        raise ValueError('UNLISTED_CLIENT_FILE')
    records.append(('bundle-public.json', source.read_bytes()))
    return sorted(records)


def download_file(record, cache, allow_download=False):
    cache = no_symlinks(cache)
    cache.mkdir(parents=True, exist_ok=True)
    destination = cache / record['filename']
    if destination.exists():
        checked_bytes(destination, record['size'], record['sha256'])
        return destination
    if not allow_download:
        raise ValueError('DOWNLOAD_NOT_CACHED: use --download to fetch pinned upstream files')
    url = urllib.parse.urlsplit(record['url'])
    if url.scheme != 'https' or url.hostname not in ('www.python.org', 'files.pythonhosted.org'):
        raise ValueError('UNTRUSTED_DOWNLOAD_SOURCE')
    descriptor, temporary = tempfile.mkstemp(prefix='.download-', dir=cache)
    try:
        digest, size = hashlib.sha256(), 0
        with os.fdopen(descriptor, 'wb') as output, urllib.request.urlopen(record['url'], timeout=30) as response:
            final_url = urllib.parse.urlsplit(response.geturl())
            if final_url.scheme != 'https' or final_url.hostname != url.hostname:
                raise ValueError('DOWNLOAD_REDIRECT_FORBIDDEN')
            while chunk := response.read(64 * 1024):
                size += len(chunk)
                if size > record['size']:
                    raise ValueError('DOWNLOAD_SIZE_MISMATCH')
                digest.update(chunk)
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if size != record['size'] or digest.hexdigest() != record['sha256']:
            raise ValueError('DOWNLOAD_HASH_MISMATCH')
        os.replace(temporary, destination)
        return destination
    finally:
        Path(temporary).unlink(missing_ok=True)


def extract_archive(source, destination):
    """Never trust member paths, link modes, duplicate names or expansion sizes."""
    seen, total = set(), 0
    with zipfile.ZipFile(source) as archive:
        for member in archive.infolist():
            name = safe_path(member.filename.rstrip('/'))
            folded = name.casefold()
            if folded in seen or stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError('UNSAFE_ARCHIVE_MEMBER')
            seen.add(folded)
            total += member.file_size
            if total > MAX_EXTRACTED or len(seen) > 20000:
                raise ValueError('ARCHIVE_TOO_LARGE')
            if any(part.endswith('.data') for part in PurePosixPath(name).parts):
                raise ValueError('WHEEL_DATA_LAYOUT_UNSUPPORTED')
            target = destination / name
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if target.exists():
                raise ValueError('ARCHIVE_FILE_COLLISION')
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as incoming, target.open('xb') as output:
                shutil.copyfileobj(incoming, output)


def make_bundle(client, output, cache, allow_download=False):
    records = load_client(client)  # Validate public input before any networking.
    output = no_symlinks(output)
    if output.exists():
        raise ValueError('OUTPUT_ALREADY_EXISTS')
    downloads = [(record, download_file(record, cache, allow_download)) for record in DOWNLOADS]
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='teavpn-windows-') as temporary:
        root = Path(temporary) / PACKAGE_NAME
        runtime = root / 'runtime'
        runtime.mkdir(parents=True)
        for record, source in downloads:
            destination = runtime if record['kind'] == 'python' else runtime / 'Lib/site-packages'
            destination.mkdir(parents=True, exist_ok=True)
            extract_archive(source, destination)
        if not (runtime / 'python.exe').is_file() or not (runtime / 'python314.dll').is_file():
            raise ValueError('EMBEDDED_PYTHON_INCOMPLETE')
        (runtime / 'python314._pth').write_bytes(b'python314.zip\n.\nLib/site-packages\n../app\n')
        for name, value in records:
            destination = root / 'app' / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(value)
        (root / 'Run-Update.cmd').write_bytes(LAUNCHER.replace('\r\n', '\n').replace('\n', '\r\n').encode('ascii'))
        (root / 'START-HERE.txt').write_text(INSTRUCTIONS, encoding='utf-8-sig')
        lock = {'format': 1, 'python': PYTHON_VERSION, 'architecture': 'windows-x64', 'downloads': list(DOWNLOADS)}
        (root / 'upstream-lock.json').write_text(json.dumps(lock, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        descriptor, pending = tempfile.mkstemp(prefix='.windows-bundle-', dir=output.parent)
        os.close(descriptor)
        try:
            with zipfile.ZipFile(pending, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
                for source in sorted(root.rglob('*')):
                    if source.is_file():
                        name = PACKAGE_NAME + '/' + source.relative_to(root).as_posix()
                        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                        info.compress_type = zipfile.ZIP_DEFLATED
                        info.create_system = 3
                        info.external_attr = 0o100644 << 16
                        archive.writestr(info, source.read_bytes())
            os.replace(pending, output)
        finally:
            Path(pending).unlink(missing_ok=True)
    raw = output.read_bytes()
    return {'file': str(output), 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
            'python': PYTHON_VERSION, 'architecture': 'windows-x64', 'contains_credentials': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', type=Path, required=True, help='credential-free prepared client directory')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--download', action='store_true', help='download exact pinned runtime/wheels if missing')
    args = parser.parse_args(argv)
    result = make_bundle(args.client, args.output, args.cache, args.download)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
