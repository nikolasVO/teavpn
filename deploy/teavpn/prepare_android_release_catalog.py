#!/usr/bin/env python3
"""Prepare a signed Android release and preserve the other published app builds.

Only the new APK is copied. The publisher must verify and link the six unchanged
artifacts from the previous immutable release before exposing the new catalog.
"""
import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / 'frontend/src/config/app-releases.json'
SIGNING_LOCK = ROOT / 'mobile/android/docs/native/android-signing-lock.json'
PACKAGE = 'app.teavpn.android'
VERSION = '0.2.8'
VERSION_CODE = 10


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            value.update(block)
    return value.hexdigest()


def tool(name, directory):
    result = directory / name
    if not result.is_file() or not os.access(result, os.X_OK):
        raise ValueError('Missing Android build tool: ' + name)
    return result


def run(command):
    result = subprocess.run(list(map(str, command)), capture_output=True, text=True, timeout=90)
    if result.returncode or len(result.stdout) > 65536:
        raise ValueError('Android artifact verification failed: ' + Path(command[0]).name)
    return result.stdout


def verify(apk, tools, lock):
    if apk.is_symlink() or not apk.is_file() or not 1000000 < apk.stat().st_size < 500000000:
        raise ValueError('Expected a regular release APK')
    fingerprint = lock.get('certificate_sha256', '')
    if lock.get('application_id') != PACKAGE or not re.fullmatch('[0-9a-f]{64}', fingerprint):
        raise ValueError('Invalid owner signing lock')
    signature = run([tool('apksigner', tools), 'verify', '--verbose', '--print-certs', apk])
    certificates = [value.lower() for value in re.findall(r'Signer #\d+ certificate SHA-256 digest: ([0-9a-fA-F]{64})', signature)]
    if certificates != [fingerprint] or 'Verified using v2 scheme (APK Signature Scheme v2): true' not in signature:
        raise ValueError('APK signer differs from the pinned release certificate')
    badging = run([tool('aapt', tools), 'dump', 'badging', apk])
    identity = re.search(r"^package: name='([^']+)' versionCode='([^']+)' versionName='([^']+)'", badging, re.M)
    minimum = re.search(r"^sdkVersion:'(\d+)'", badging, re.M)
    if not identity or identity.groups() != (PACKAGE, str(VERSION_CODE), VERSION) or not minimum or minimum[1] != '26':
        raise ValueError('Unexpected release package, version or minimum Android SDK')
    if "application-debuggable" in badging:
        raise ValueError('Public release must not be debuggable')
    run([tool('zipalign', tools), '-c', '-P', '16', '4', apk])
    return fingerprint


def prepare(output, apk, tools, release, *, catalog=CATALOG, signing_lock=SIGNING_LOCK):
    if not re.fullmatch(r'20\d{6}(?:-[1-9][0-9]*)?', release):
        raise ValueError('Release must be YYYYMMDD or YYYYMMDD-revision')
    if output.exists() and (output.is_symlink() or any(output.iterdir())):
        raise ValueError('Output directory must be new or empty')
    lock = json.loads(signing_lock.read_text())
    fingerprint = verify(apk, tools, lock)
    previous = json.loads(catalog.read_text())
    if set(previous['artifacts']) != {'android', 'windows', 'macIntel', 'macArm', 'linux', 'androidTv', 'webos'}:
        raise ValueError('Unexpected previous app catalog')
    if previous['release'] >= release:
        raise ValueError('Use a new immutable release identifier')
    manifest = deepcopy(previous)
    manifest.update(release=release, updated=f'{release[:4]}-{release[4:6]}-{release[6:8]}',
                    baseUrl=f'https://teavpn.cc/downloads/apps/{release}/')
    filename = f'TeaVPN-Android-{VERSION}.apk'
    manifest['artifacts']['android'] = {
        'file': filename, 'version': VERSION, 'bytes': apk.stat().st_size,
        'sha256': digest(apk), 'mode': 'beta', 'application_id': PACKAGE,
        'version_code': VERSION_CODE, 'certificate_sha256': fingerprint,
        'installation': 'update', 'minimum_android_api': 26,
    }
    output.mkdir(parents=True, exist_ok=True)
    output.chmod(0o755)
    shutil.copyfile(apk, output / filename)
    (output / filename).chmod(0o644)
    readme = (
        'TeaVPN — приложения\n\n'
        f'Android {VERSION}: подписанная бета, Android 8+. Настоящий VPN и аккаунт teavpn.cc.\n'
        'Обновление устанавливается поверх прежней подписанной версии TeaVPN.\n'
        'Добавлена поддержка VLESS внутри ГОСТ TLS для профилей, выданных сервером.\n'
        'Старая demo-версия сохраняется отдельно; удаляйте её после проверки новой установки.\n'
        'Для строгой защиты Android нужны Always-on VPN и блокировка соединений без VPN.\n'
        'Включение Strict выполняется для проверенных пилотных профилей.\n'
        'Физические телефоны ещё не прошли приёмку; магазины не являются каналом этого выпуска.\n'
        'Windows/macOS/Linux/TV: прежние демонстрационные сборки без системного VPN.\n'
        'iOS/tvOS: установочных релизов пока нет.\n'
        'Инструкции: https://teavpn.cc/apps\n'
    )
    (output / 'README.txt').write_text(readme)
    checksums = ''.join(f'{item["sha256"]}  {item["file"]}\n' for item in manifest['artifacts'].values())
    checksums += f'{digest(output / "README.txt")}  README.txt\n'
    (output / 'SHA256SUMS').write_text(checksums)
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    plan = {'schema': 1, 'previous': previous, 'catalog': manifest,
            'copied': [filename], 'reuse_verified': [key for key in manifest['artifacts'] if key != 'android']}
    (output / 'publication-plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n')
    for file in output.iterdir():
        file.chmod(0o644)
    return plan


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--android-apk', type=Path, required=True)
    parser.add_argument('--build-tools', type=Path, required=True)
    parser.add_argument('--release', required=True)
    args = parser.parse_args()
    result = prepare(args.output.absolute(), args.android_apk.absolute(), args.build_tools.absolute(), args.release)
    print(json.dumps({'release': result['catalog']['release'], 'android': result['catalog']['artifacts']['android']}))
