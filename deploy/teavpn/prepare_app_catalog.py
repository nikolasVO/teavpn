#!/usr/bin/env python3
"""Stage only named public application builds; never scan firmware/private files."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
RELEASE = '20261113'
SOURCES = {
    'android': ('mobile/android/artifacts/teavpn-0.2.3-website-debug.apk', 'TeaVPN-Android-0.2.3.apk', '0.2.3'),
    'windows': ('desktop/release/TEA-VPN-0.2.1-Windows-x64.zip', 'TeaVPN-Windows-0.2.1-x64.zip', '0.2.1'),
    'macIntel': ('desktop/release/TEA-VPN-0.2.1-macOS-Intel.zip', 'TeaVPN-macOS-0.2.1-Intel.zip', '0.2.1'),
    'macArm': ('desktop/release/TEA-VPN-0.2.1-macOS-AppleSilicon.zip', 'TeaVPN-macOS-0.2.1-AppleSilicon.zip', '0.2.1'),
    'linux': ('desktop/release/TEA-VPN-0.2.1-Linux-x64.tar.gz', 'TeaVPN-Linux-0.2.1-x64.tar.gz', '0.2.1'),
    'androidTv': ('tv/release/TEA-VPN-TV-0.1.0-Android-demo.apk', 'TeaVPN-Android-TV-0.1.0-demo.apk', '0.1.0'),
    'webos': ('tv/release/app.teavpn.tv.demo_0.1.0_all.ipk', 'TeaVPN-LG-webOS-0.1.0-demo.ipk', '0.1.0'),
}


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''): h.update(chunk)
    return h.hexdigest()


def prepare(output):
    output.mkdir(parents=True, exist_ok=True)
    artifacts = {}
    checksums = []
    for key, (source, name, version) in SOURCES.items():
        path = ROOT / source
        if path.is_symlink() or not path.is_file(): raise ValueError('Missing regular artifact: ' + source)
        checksum = digest(path)
        destination = output / name
        if not destination.exists() or digest(destination) != checksum: shutil.copyfile(path, destination)
        artifacts[key] = {'file': name, 'version': version, 'bytes': path.stat().st_size, 'sha256': checksum,
                          'mode': 'beta' if key == 'android' else 'demo'}
        checksums.append(f'{checksum}  {name}\n')
    licenses = output / 'licenses'
    licenses.mkdir(exist_ok=True)
    sources = list((ROOT / 'mobile/android/app/src/main/assets/licenses').glob('*-LICENSE.txt'))
    sources += list((ROOT / 'mobile/android/docs/native').glob('*-source-lock.json'))
    for source in sources:
        shutil.copyfile(source, licenses / source.name)
        checksums.append(f'{digest(source)}  licenses/{source.name}\n')
    readme = ('TEA VPN · Android обновлён 13 ноября 2026; остальные сборки от 8 ноября 2026\n\n'
              'Android 0.2.3: тестовая сборка, VPN и единый аккаунт на teavpn.cc. Ключ разработки. Android 8+.\n'
              'Windows, macOS, Linux, Android TV и LG webOS: демоверсии интерфейса, без VPN-туннеля.\n'
              'macOS: 13+. Windows/Linux: x64. Android TV: Android 8+. LG: Developer Mode, целевая webOS 6+.\n'
              'Пакеты desktop не подписаны релизным сертификатом. Физические ТВ не проверялись.\n'
              'iOS/tvOS: установочных пакетов нет. Роутер: готовое устройство или настройка совместимой модели.\n'
              'Лицензии и сведения об исходниках Android: licenses/. Desktop содержит лицензии внутри архивов.\n'
              'Инструкции и доступные способы подключения: https://teavpn.cc/apps\n')
    (output / 'README.txt').write_text(readme)
    checksums.append(f'{digest(output / "README.txt")}  README.txt\n')
    manifest = {'release': RELEASE, 'updated': '2026-11-13',
                'baseUrl': f'https://teavpn.cc/downloads/apps/{RELEASE}/', 'artifacts': artifacts}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    (output / 'SHA256SUMS').write_text(''.join(checksums))
    (ROOT / 'frontend/src/config/app-releases.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'artifacts': len(artifacts), 'directory': str(output), 'bytes': sum(a['bytes'] for a in artifacts.values())}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    prepare(parser.parse_args().output.resolve())
