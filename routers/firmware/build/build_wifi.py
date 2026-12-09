#!/usr/bin/env python3
"""Build a PRIVATE pair of secure Wi-Fi images for one RD23 profile.

The public wired release remains untouched. This tool never accesses a router.
Both initial and final images include the same private first-boot bootstrap.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

import build
import initial_wifi
import wifi_profile

HERE = Path(__file__).resolve().parent
FIRMWARE = HERE.parent
FINAL_ROLE = 'teavpn-secure-wifi-sysupgrade'


def verify(directory, lock):
    directory = Path(directory)
    if directory.is_symlink():
        raise ValueError('Secure release cannot be a symlinked directory')
    metadata = build.read_json(directory / 'release.json')
    if (metadata.get('profile'), metadata.get('release'), metadata.get('target'), metadata.get('bootloader')) != (
            lock['profile'], lock['release'], lock['target'], 'xiaomi-stock'):
        raise ValueError('Secure Wi-Fi release has the wrong hardware or bootloader')
    if not metadata.get('personalized_private_image') or not re.fullmatch(r'[a-f0-9]{16}', metadata.get('profile_id', '')):
        raise ValueError('A personalized Wi-Fi release is required')
    if metadata.get('imagebuilder_sha256') != lock['imagebuilder']['sha256']:
        raise ValueError('ImageBuilder provenance differs')
    images = metadata.get('images', [])
    if len(images) != 2 or {i.get('role') for i in images} != {'teavpn-secure-wifi-initial-install', FINAL_ROLE}:
        raise ValueError('Both secure Wi-Fi stages are required')
    for item in images:
        name = item.get('name', '')
        if not name or Path(name).name != name or 'ubootmod' in name:
            raise ValueError('Unsafe secure image name')
        path = directory / name
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            raise ValueError('Personalized firmware must be a private regular file')
        if path.stat().st_size != item['size'] or build.sha256(path) != item['sha256']:
            raise ValueError('Secure image checksum or size mismatch')
    if directory.stat().st_mode & 0o077:
        raise ValueError('Personalized release directory must be private')
    proof = build.read_json(directory / 'initial-wifi-proof.json')
    if proof.get('source_official_sha256') != lock['initial_image']['sha256'] or proof.get('profile_id') != metadata['profile_id']:
        raise ValueError('Initial Wi-Fi image has inconsistent source or profile')
    first = next(item for item in images if item['role'] == 'teavpn-secure-wifi-initial-install')
    if (first['sha256'], first['size']) != (proof.get('sha256'), proof.get('size')):
        raise ValueError('Initial image proof does not describe this image')
    fit = initial_wifi.extract_ubi((directory / first['name']).read_bytes())
    _, _, kernel, dtb, ramdisk = initial_wifi.inspect_fit(fit)
    if hashlib.sha256(kernel.props['data']).hexdigest() != proof['kernel_sha256'] or hashlib.sha256(dtb.props['data']).hexdigest() != proof['dtb_sha256']:
        raise ValueError('Initial kernel/DTB differs from its verified source')
    entries = {entry.name: entry for entry in initial_wifi.parse_cpio(lzma.decompress(ramdisk.props['data']))}
    overlay = build.read_json(directory / 'overlay-manifest.json')
    if build.sha256(directory / 'overlay-manifest.json') != metadata['overlay_sha256']:
        raise ValueError('Final overlay manifest mismatch')
    packed = {item['path']: item['sha256'] for item in build.read_json(directory / 'payload-verified.json')}
    if packed != {item['path']: item['sha256'] for item in overlay}:
        raise ValueError('Final packed payload was not fully verified')
    overlay_map = {item['path']: item for item in overlay}
    # Old releases can have entirely self-consistent hashes while predating
    # the current runtime. The manual pilot reflash also uses this verifier.
    if not set(build.REQUIRED_OVERLAY).issubset(overlay_map):
        raise ValueError('Secure final image lacks current required runtime files')
    for name in build.REQUIRED_EXECUTABLES:
        try:
            mode = int(overlay_map[name]['mode'], 8)
        except (KeyError, TypeError, ValueError):
            raise ValueError('Secure runtime entry point has invalid permissions: ' + name) from None
        if mode != 0o755:
            raise ValueError('Secure runtime entry point must be executable: ' + name)
    bootstrap = {item['path']: item for item in proof['bootstrap_manifest']}
    if set(bootstrap) != set(wifi_profile.BOOTSTRAP_FILES):
        raise ValueError('Initial bootstrap is incomplete')
    for name, mode in wifi_profile.BOOTSTRAP_FILES.items():
        entry = entries[name]
        digest = hashlib.sha256(entry.data).hexdigest()
        if digest != bootstrap[name]['sha256'] or digest != overlay_map[name]['sha256'] or stat.S_IMODE(entry.fields[1]) != mode or overlay_map[name]['mode'] != format(mode, '04o'):
            raise ValueError('Initial/final bootstrap bytes or permissions differ')
    profile = wifi_profile.validate_profile(json.loads(entries['etc/teavpn/bootstrap.json'].data))
    if (profile['profile_id'] != metadata['profile_id'] or profile['lan_ip'] != metadata.get('lan_ip')
            or profile['ssid'] != metadata.get('ssid')):
        raise ValueError('Bootstrap identity differs from the release')
    final = next(item for item in images if item['role'] == FINAL_ROLE)
    permissions_file = directory / 'final-wifi-proof.json'
    if (permissions_file.is_symlink() or not permissions_file.is_file()
            or permissions_file.stat().st_mode & 0o077
            or build.sha256(permissions_file) != metadata.get('final_payload_proof_sha256')):
        raise ValueError('Final filesystem permissions proof is missing, public or inconsistent')
    permissions = build.read_json(permissions_file)
    if (permissions.get('sysupgrade_sha256') != final['sha256'] or permissions.get('sysupgrade_size') != final['size']
            or permissions.get('keep_d_retains_bootstrap') is not True or permissions.get('markers_absent') is not True):
        raise ValueError('Final filesystem proof does not describe the image or upgrade behavior')
    native_files = {item['path']: item for item in permissions.get('files', [])}
    if len(permissions.get('files', [])) != 3 or set(native_files) != set(wifi_profile.BOOTSTRAP_FILES):
        raise ValueError('Final filesystem bootstrap permissions proof is incomplete')
    for name, mode in wifi_profile.BOOTSTRAP_FILES.items():
        record = native_files[name]
        if (record.get('sha256') != overlay_map[name]['sha256'] or record.get('size') != overlay_map[name]['size']
                or record.get('mode') != format(mode, '04o') or record.get('uid') != 0 or record.get('gid') != 0
                or record.get('type') != 'regular'):
            raise ValueError('Actual final bootstrap bytes/permissions differ from the initial stage')
    keep = overlay_map.get('lib/upgrade/keep.d/teavpn', {})
    if keep.get('sha256') != permissions.get('keep_d_sha256'):
        raise ValueError('Actual final upgrade retention differs from the reviewed overlay')
    build.validate_sysupgrade_archive(directory / final['name'], lock)
    build.validate_firmware_metadata(build.read_json(directory / 'firmware-metadata.json'), lock)
    versions = dict(line.split(' - ', 1) for line in (directory / 'packages.manifest').read_text().splitlines() if ' - ' in line)
    if not build.REQUIRED_PACKAGES.issubset(versions):
        raise ValueError('Secure final image lacks required runtime packages')
    if any(versions.get(name) != version for name, version in lock['package_versions'].items()):
        raise ValueError('Secure final image has an unexpected pinned package version')
    sums = directory / 'TEAVPN-SHA256SUMS'
    if sums.exists():
        for line in sums.read_text().splitlines():
            match = re.fullmatch(r'([0-9a-f]{64})  ([^/]+)', line)
            if not match or build.sha256(directory / match[2]) != match[1]:
                raise ValueError('Secure release metadata checksum mismatch')
    return metadata


def build_pair(args, lock):
    profile, _ = wifi_profile.validate_overlay(args.profile)
    os.umask(0o077)
    artifacts = FIRMWARE / 'artifacts'
    cache = artifacts / 'cache'
    cache.mkdir(exist_ok=True)
    for name in ('profiles', 'initial_image', 'imagebuilder'):
        build.download_verified(lock, name, cache)
    build.validate_profile(build.read_json(cache / lock['profiles']['name']), lock)
    directory = Path(args.profile).resolve()
    final = directory / 'release'
    if final.exists():
        raise ValueError('Private release already exists; retain it and use a new output/profile for rebuilding')
    candidate = Path(tempfile.mkdtemp(prefix='candidate-', dir=directory))
    inputs, output = candidate / 'inputs', candidate / 'release'
    inputs.mkdir()
    output.mkdir()
    staged = inputs / 'staged-overlay'
    build.stage_overlay(FIRMWARE / 'package/files', FIRMWARE / 'ui/dist', staged, lock['source_date_epoch'], getattr(args, 'native_bundle', None))
    wifi_profile.merge_overlay(directory, staged)
    wifi_profile.overlay_directories(staged)
    manifest = [{'path': str(path), 'sha256': build.sha256(staged / path),
                 'mode': format((staged / path).stat().st_mode & 0o777, '04o'), 'size': (staged / path).stat().st_size}
                for path in build.check_tree(staged)]
    input_cache = inputs / 'cache'
    input_cache.mkdir()
    for name in ('profiles', 'initial_image', 'imagebuilder'):
        source = cache / lock[name]['name']
        os.link(source, input_cache / source.name)
    old_cache = artifacts / 'imagebuilder-work' / lock['imagebuilder']['name'].removesuffix('.tar.zst') / 'dl'
    for item in lock.get('package_archives', {}).values():
        source = old_cache / item['name']
        if source.is_file() and not source.is_symlink():
            if build.sha256(source) != item['sha256']:
                raise ValueError('Reviewed pinned package archive checksum mismatch')
            package_cache = inputs / 'package-cache'
            package_cache.mkdir(exist_ok=True)
            os.link(source, package_cache / source.name)
    volume = args.work_volume
    if not re.fullmatch(r'teavpn-[a-zA-Z0-9_.-]+', volume):
        raise ValueError('Invalid build volume')
    image = 'teavpn-openwrt-builder:25.12.6'
    # Existing native ImageBuilder user owns the case-sensitive work volume.
    # macOS Docker Desktop grants that user access to owner-private bind files.
    build.run(['docker', 'run', '--rm', '--platform', 'linux/amd64', '--cap-drop=ALL',
               '--security-opt=no-new-privileges', '-v', str(HERE) + ':/tools:ro', '-v', str(inputs) + ':/inputs:ro',
               '-v', str(output) + ':/output', '--mount', 'type=volume,source=' + volume + ',target=/work',
               image, 'sh', '/tools/in-container.sh'])
    upgrades = list(output.glob('*-xiaomi_mi-router-ax3000t-squashfs-sysupgrade.bin'))
    if len(upgrades) != 1:
        raise ValueError('Expected exactly one stock-layout final image')
    # Keep private firmware visually distinct from public/wired OpenWrt files.
    upgrade = upgrades[0].with_name('teavpn-wifi-' + upgrades[0].name)
    upgrades[0].rename(upgrade)
    upgrade.chmod(0o600)
    manifests = list(output.glob('*.manifest'))
    if len(manifests) != 1:
        raise ValueError('Expected one final installed package manifest')
    shutil.copyfile(manifests[0], output / 'packages.manifest')
    initial = initial_wifi.build_initial(cache / lock['initial_image']['name'], directory / 'bootstrap-overlay', output, volume)
    from verify_wifi_payload import verify_final_payload
    final_proof = verify_final_payload(upgrade, initial['bootstrap_manifest'], volume)
    build.write_json(output / 'final-wifi-proof.json', final_proof)
    build.write_json(output / 'overlay-manifest.json', manifest)
    shutil.copyfile(build.LOCK_PATH, output / 'release-lock.json')
    images = [{key: initial[key] for key in ('name', 'role', 'sha256', 'size')},
              {'name': upgrade.name, 'role': FINAL_ROLE, 'sha256': build.sha256(upgrade), 'size': upgrade.stat().st_size}]
    metadata = {key: lock[key] for key in ('release', 'target', 'profile', 'hardware')}
    metadata.update(product='TeaVPN private secure Wi-Fi prototype', bootloader='xiaomi-stock',
                    personalized_private_image=True, profile_id=profile['profile_id'], ssid=profile['ssid'],
                    lan_ip=profile['lan_ip'], hardware_tested=False, imagebuilder_sha256=lock['imagebuilder']['sha256'],
                    overlay_sha256=build.sha256(output / 'overlay-manifest.json'),
                    final_payload_proof_sha256=build.sha256(output / 'final-wifi-proof.json'), images=images)
    build.write_json(output / 'release.json', metadata)
    (output / 'INSTALL.txt').write_text(
        'PRIVATE device-specific firmware: contains personal access settings. Do not publish.\n'
        + ('Both images: same protected WPA2-AES Wi-Fi and separate root/admin password.\n' if profile['psk'] else
           'Both images: same explicitly selected open Wi-Fi; root/admin login still requires its password.\n') +
        'Local LAN: 192.168.32.1. Credentials: ../ACCESS.txt on your Mac, never in this report.\n'
        'Initial custom UBI: stock-loader first installation over unlocked SSH.\n'
        'Final sysupgrade: from a compatible running OpenWrt. No Xiaomi web update.\n'
        'No bootloader replacement. No physical device or recovery test has been performed.\n'
        'Read routers/firmware/FIRST_TEST_WIFI.md before installing.\n')
    # Directory and image permissions protect both PSK and the personalized ROM.
    for path in output.rglob('*'):
        path.chmod(0o700 if path.is_dir() else 0o600)
    output.chmod(0o700)
    verify(output, lock)
    files = sorted(path for path in output.iterdir() if path.is_file() and path.name != 'TEAVPN-SHA256SUMS')
    (output / 'TEAVPN-SHA256SUMS').write_text(''.join(build.sha256(path) + '  ' + path.name + '\n' for path in files))
    verify(output, lock)
    shutil.move(str(output), final)
    shutil.rmtree(candidate)
    print(json.dumps({'built': True, 'private_release': str(final), 'ssid': profile['ssid'],
                      'lan_ip': profile['lan_ip'], 'hardware_tested': False, 'credentials_logged': False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path)
    parser.add_argument('--verify-release', type=Path)
    parser.add_argument('--work-volume', default='teavpn-openwrt-25.12.6-filogic')
    parser.add_argument('--native-bundle', type=Path, help='Verified teavpnd bundle for this build')
    args = parser.parse_args()
    try:
        lock = build.validate_lock(build.read_json(build.LOCK_PATH))
        if args.verify_release:
            result = verify(args.verify_release, lock)
            print(json.dumps({'verified': True, 'profile_id': result['profile_id'], 'hardware_tested': False}))
        elif args.profile:
            build_pair(args, lock)
        else:
            parser.error('--profile or --verify-release is required')
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
        print(json.dumps({'built': False, 'error': 'Private secure Wi-Fi build/verification failed; private diagnostic files retained'}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
