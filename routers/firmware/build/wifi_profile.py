#!/usr/bin/env python3
"""Generate per-device secrets locally; emit no passwords or hashes to stdout.

The resulting overlay/images are private artifacts, never a public firmware.
Linux crypt in the existing pinned build container generates the root hash.
No router or production server is contacted.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import unicodedata

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent / 'artifacts/private-wifi'
DEFAULT_VPN_SSID = 'teavpn_5'
DIRECT_5G_SSID = 'tea_5'
DIRECT_2G_SSID = 'tea_2.4'
PROFILE_FIELDS = {'version', 'profile_id', 'ssid', 'psk', 'root_password_hash', 'lan_ip', 'country'}
BOOTSTRAP_FILES = {
    'etc/uci-defaults/95-teavpn-secure-wifi': 0o755,
    'usr/lib/teavpn/bootstrap.sh': 0o755,
    'etc/teavpn/bootstrap.json': 0o600,
}


def validate_ssid(value):
    """Match the 802.11 octet limit while keeping access cards unambiguous."""
    if not isinstance(value, str):
        raise ValueError('Wi-Fi name must be text')
    try:
        valid_length = 1 <= len(value.encode('utf-8')) <= 32
    except UnicodeEncodeError:
        valid_length = False
    if not valid_length or any(unicodedata.category(c) in {'Cc', 'Cs'} or c in '\u2028\u2029'
                               for c in value):
        raise ValueError('Wi-Fi name must contain 1–32 UTF-8 bytes without control characters')
    return value


def validate_psk(value):
    # Use the passphrase form shared by wpa_supplicant, hostapd and the router
    # settings API. A 64-digit raw PSK is deliberately a different, unsupported
    # input format. Internal spaces and shell metacharacters are ordinary data.
    if not isinstance(value, str) or not re.fullmatch(r'[ -~]{8,63}', value) or value != value.strip(' '):
        raise ValueError('Wi-Fi password must contain 8–63 printable ASCII characters without edge spaces')
    return value


def validate_root_password(value):
    if not isinstance(value, str) or not re.fullmatch(r'[ -~]{12,128}', value) or value != value.strip(' '):
        raise ValueError('Panel password must contain 12–128 printable ASCII characters without edge spaces')
    return value


def validate_profile(data):
    if not isinstance(data, dict) or set(data) != PROFILE_FIELDS or data.get('version') != 1:
        raise ValueError('Invalid secure Wi-Fi profile schema')
    rules = {
        'profile_id': r'[a-f0-9]{16}', 'country': r'RU',
        'root_password_hash': r'\$6\$rounds=[1-9][0-9]{3,5}\$[./A-Za-z0-9]{1,16}\$[./A-Za-z0-9]{86}',
    }
    for name, pattern in rules.items():
        if not isinstance(data.get(name), str) or not re.fullmatch(pattern, data[name]):
            raise ValueError('Invalid secure Wi-Fi field: ' + name)
    validate_ssid(data.get('ssid'))
    # The empty string is the explicit open-network representation. Missing,
    # null, malformed and short nonempty passwords never select this mode.
    if data.get('psk') != '':
        validate_psk(data.get('psk'))
    if data['lan_ip'] != '192.168.32.1':
        raise ValueError('Secure bootstrap requires its dedicated LAN subnet')
    return data


def root_hash(password):
    code = ('import crypt,sys; password=sys.stdin.read(); '
            'salt=crypt.mksalt(crypt.METHOD_SHA512,rounds=100000); '
            'print(crypt.crypt(password,salt))')
    result = subprocess.run(['docker', 'run', '--rm', '-i', '--pull=never', '--platform=linux/amd64',
                             '--entrypoint=python3', 'teavpn-openwrt-builder:25.12.6',
                             '-Wignore::DeprecationWarning', '-c', code],
                            input=password, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise ValueError('Linux password hashing unavailable; existing build container is required')
    value = result.stdout.strip()
    if not value.startswith('$6$rounds=100000$'):
        raise ValueError('Linux password hashing returned an unexpected format')
    return value


def write_private(path, text, mode=0o600):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
        stream.write(text)
    path.chmod(mode)


def overlay_directories(overlay):
    # The profile parent stays 0700 on the Mac. Inside a firmware, /etc and
    # /usr must remain searchable by dnsmasq and other unprivileged daemons.
    for directory in [Path(overlay), *(p for p in Path(overlay).rglob('*') if p.is_dir())]:
        directory.chmod(0o755)


def create_profile(root=DEFAULT_ROOT, country='RU', hasher=root_hash, *, ssid=None, psk=None,
                   root_password=None):
    os.umask(0o077)
    if country != 'RU':
        raise ValueError('This pilot profile uses the RU regulatory country')
    # Validate supplied credentials before creating artifacts or invoking Docker.
    if ssid is not None:
        validate_ssid(ssid)
    if psk is not None and psk != '':
        validate_psk(psk)
    if root_password is not None:
        validate_root_password(root_password)
    root = Path(root)
    if root.is_symlink():
        raise ValueError('Private profile root cannot be a symlink')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    identifier = secrets.token_hex(8)
    directory = root / identifier
    directory.mkdir(mode=0o700)
    password = root_password if root_password is not None else secrets.token_urlsafe(24)
    profile = validate_profile({
        'version': 1, 'profile_id': identifier,
        'ssid': ssid if ssid is not None else DEFAULT_VPN_SSID,
        'psk': psk if psk is not None else secrets.token_urlsafe(24),
        'root_password_hash': hasher(password),
        'lan_ip': '192.168.32.1', 'country': country,
    })
    overlay = directory / 'bootstrap-overlay'
    write_private(overlay / 'usr/lib/teavpn/bootstrap.sh', (HERE / 'bootstrap.sh').read_text(), 0o755)
    write_private(overlay / 'etc/teavpn/bootstrap.json', json.dumps(profile, indent=2) + '\n')
    write_private(overlay / 'etc/uci-defaults/95-teavpn-secure-wifi',
                  '#!/bin/sh\n/usr/lib/teavpn/bootstrap.sh\n', 0o755)
    write_private(directory / 'profile.json', json.dumps(profile, indent=2) + '\n')
    write_private(directory / 'ACCESS.txt',
                  'TeaVPN — личные данные первого подключения\n\n'
                  'Сеть Wi-Fi: ' + profile['ssid'] + '\n'
                  '5 ГГц с VPN: ' + profile['ssid'] + '\n'
                  '5 ГГц без VPN: ' + DIRECT_5G_SSID + '\n'
                  '2,4 ГГц без VPN: ' + DIRECT_2G_SSID + '\n'
                  'Защита Wi-Fi: ' + ('WPA2 AES' if profile['psk'] else 'открытая сеть (без пароля)') + '\n'
                  'Пароль Wi-Fi: ' + (profile['psk'] or 'не требуется') + '\n'
                  'Панель TeaVPN: http://192.168.32.1/teavpn/\n'
                  'Панель из сети с VPN: http://192.168.33.1/teavpn/\n'
                  'Для установки подключайся к ' + DIRECT_5G_SSID + ' или ' + DIRECT_2G_SSID + '.\n'
                  'Обычные сети дают интернет без подписки; VPN включается в панели.\n'
                  'Промежуточный OpenWrt (SSH): 192.168.32.1\n'
                  'Логин панели / SSH: root\n'
                  'Пароль панели / SSH: ' + password + '\n\n'
                  'Эти данные одинаковы в промежуточном и конечном образах.\n'
                  'Пароль аккаунта на сайте TeaVPN задаётся отдельно.\n'
                  'Образы персональные: они содержат настройки доступа. Не публиковать.\n'
                  'Храни этот файл отдельно: он содержит пароли от устройства.\n')
    manifest = {'version': 1, 'profile_id': identifier, 'ssid': profile['ssid'],
                'lan_ip': profile['lan_ip'], 'country': country, 'personalized_private_image': True,
                'files': {name: {'sha256': hashlib.sha256((overlay / name).read_bytes()).hexdigest(),
                                 'mode': format(mode, '04o')} for name, mode in BOOTSTRAP_FILES.items()}}
    write_private(directory / 'bootstrap-manifest.json', json.dumps(manifest, indent=2) + '\n')
    overlay_directories(overlay)
    return directory, manifest


def validate_overlay(profile_directory):
    directory = Path(profile_directory)
    if directory.is_symlink() or not directory.is_dir() or directory.stat().st_mode & 0o077:
        raise ValueError('Wi-Fi profile directory must be private and cannot be a symlink')
    for name in ('profile.json', 'ACCESS.txt', 'bootstrap-manifest.json'):
        path = directory / name
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o777 != 0o600:
            raise ValueError('Profile metadata and credentials must be private regular files')
    profile = validate_profile(json.loads((directory / 'profile.json').read_text()))
    overlay = directory / 'bootstrap-overlay'
    if overlay.is_symlink() or not overlay.is_dir():
        raise ValueError('Bootstrap overlay must be a regular directory')
    entries = {str(path.relative_to(overlay)) for path in overlay.rglob('*') if path.is_file()}
    if entries != set(BOOTSTRAP_FILES) or any(path.is_symlink() for path in overlay.rglob('*')):
        raise ValueError('Unexpected or symlinked secure bootstrap files')
    manifest = json.loads((directory / 'bootstrap-manifest.json').read_text())
    if manifest.get('profile_id') != profile['profile_id'] or set(manifest.get('files', {})) != set(BOOTSTRAP_FILES):
        raise ValueError('Secure bootstrap manifest does not match its profile')
    if json.loads((overlay / 'etc/teavpn/bootstrap.json').read_text()) != profile:
        raise ValueError('Bootstrap data differs from the private profile')
    for name, mode in BOOTSTRAP_FILES.items():
        path = overlay / name
        entry = manifest['files'][name]
        if path.stat().st_mode & 0o777 != mode or entry.get('mode') != format(mode, '04o'):
            raise ValueError('Unexpected secure bootstrap file permissions')
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry.get('sha256'):
            raise ValueError('Secure bootstrap file checksum mismatch')
    return profile, manifest


def merge_overlay(profile_directory, destination):
    profile, manifest = validate_overlay(profile_directory)
    destination = Path(destination)
    for name, mode in BOOTSTRAP_FILES.items():
        path = destination / name
        if path.exists() or path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
            raise ValueError('Secure bootstrap cannot overwrite runtime files or follow symlinks')
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(profile_directory) / 'bootstrap-overlay' / name, path)
        path.chmod(mode)
    return profile, manifest


def refresh_bootstrap(profile_directory):
    """Refresh reviewed hook code without changing the device's credentials."""
    directory = Path(profile_directory)
    _, manifest = validate_overlay(directory)
    overlay = directory / 'bootstrap-overlay'
    target = overlay / 'usr/lib/teavpn/bootstrap.sh'
    temporary = target.with_suffix('.new')
    write_private(temporary, (HERE / 'bootstrap.sh').read_text(), 0o755)
    os.replace(temporary, target)
    manifest['files']['usr/lib/teavpn/bootstrap.sh']['sha256'] = hashlib.sha256(target.read_bytes()).hexdigest()
    temporary = directory / 'bootstrap-manifest.new'
    write_private(temporary, json.dumps(manifest, indent=2) + '\n')
    os.replace(temporary, directory / 'bootstrap-manifest.json')
    overlay_directories(overlay)
    validate_overlay(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    parser.add_argument('--country', choices=['RU'], default='RU')
    parser.add_argument('--ssid', help='Custom 5 GHz VPN network name (default: teavpn_5); passwords are never command-line arguments')
    parser.add_argument('--ask-passwords', action='store_true',
                        help='Ask for the Wi-Fi and panel passwords without displaying them')
    parser.add_argument('--open-wifi', action='store_true', help='Explicitly create an open network without a Wi-Fi password')
    args = parser.parse_args()
    try:
        credentials = {'psk': ''} if args.open_wifi else {}
        if args.ask_passwords:
            if not sys.stdin.isatty():
                raise ValueError('An interactive terminal is required for password input')
            if not args.open_wifi:
                credentials['psk'] = validate_psk(getpass.getpass('New Wi-Fi password: '))
            credentials['root_password'] = getpass.getpass('New panel / SSH password: ')
        directory, metadata = create_profile(args.root, args.country, ssid=args.ssid, **credentials)
        print(json.dumps({'created': True, 'profile_directory': str(directory), 'ssid': metadata['ssid'],
                          'credentials_file': str(directory / 'ACCESS.txt'), 'passwords_logged': False}))
    except (OSError, ValueError, subprocess.SubprocessError):
        print(json.dumps({'created': False, 'error': 'Secure profile creation failed; no credentials were printed'}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
