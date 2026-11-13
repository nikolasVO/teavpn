import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import stat
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import build
import build_wifi
import initial_wifi
import wifi_profile
import verify_wifi_payload


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def fit_image(bootstrap, modes=None):
    """Tiny real FIT/CPIO fixture; no Docker, vendor image or router needed."""
    modes = modes or wifi_profile.BOOTSTRAP_FILES
    cpio = [initial_wifi.CpioEntry(
        name, [index, stat.S_IFREG | modes[name], 0, 0, 1, 1700000000,
               len(data), 0, 0, 0, 0, 0, 0], data)
        for index, (name, data) in enumerate(bootstrap.items(), 1)]
    fdt_metadata = {'reservations': b'\0' * 16, 'version': 17, 'compatible': 16, 'cpu': 0}
    dtb = initial_wifi.pack_fdt(initial_wifi.Node('', {
        'compatible': initial_wifi.DEVICE.encode() + b'\0'}), fdt_metadata)
    kernel = b'pinned upstream kernel fixture'
    compressed = lzma.compress(initial_wifi.pack_cpio(cpio, 1700000000))

    def image(name, kind, data, compression):
        return initial_wifi.Node(name, {
            'type': kind.encode() + b'\0', 'arch': b'arm64\0',
            'compression': compression.encode() + b'\0', 'data': data,
        }, [initial_wifi.Node('hash-1', {'algo': b'sha256\0', 'value': hashlib.sha256(data).digest()})])

    images = initial_wifi.Node('images', children=[
        image('kernel-1', 'kernel', kernel, 'lzma'),
        image('fdt-1', 'flat_dt', dtb, 'none'),
        image('ramdisk-1', 'ramdisk', compressed, 'none')])
    configurations = initial_wifi.Node('configurations', {'default': b'conf-1\0'}, [
        initial_wifi.Node('conf-1', {'kernel': b'kernel-1\0', 'fdt': b'fdt-1\0', 'ramdisk': b'ramdisk-1\0'})])
    return initial_wifi.pack_fdt(initial_wifi.Node('', children=[images, configurations]), fdt_metadata), kernel, dtb


class SecurePairVerificationTests(unittest.TestCase):
    def setUp(self):
        self.old_umask = os.umask(0o077)
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        self.directory = self.root / 'release'
        self.directory.mkdir(mode=0o700)
        self.lock = build.read_json(build.LOCK_PATH)
        self.profile = {
            'version': 1, 'profile_id': '0123456789abcdef',
            'ssid': 'TeaVPN-Setup-01234567', 'psk': 'A' * 32,
            'root_password_hash': '$6$rounds=100000$testsalt$' + 'B' * 86,
            'lan_ip': '192.168.32.1', 'country': 'RU',
        }
        self.bootstrap = {
            'etc/uci-defaults/95-teavpn-secure-wifi': b'#!/bin/sh\n/usr/lib/teavpn/bootstrap.sh\n',
            'usr/lib/teavpn/bootstrap.sh': b'#!/bin/sh\n# fixture reviewed secure first boot\nexit 0\n',
            'etc/teavpn/bootstrap.json': json.dumps(self.profile).encode(),
        }
        self.initial = self.directory / 'teavpn-private-initial.ubi'
        self.final = self.directory / 'teavpn-private-sysupgrade.bin'
        self.write_initial()
        with tarfile.open(self.final, 'w:') as archive:
            for name in ('CONTROL', 'kernel', 'root'):
                member = tarfile.TarInfo('sysupgrade-' + self.lock['profile'] + '/' + name)
                member.size = 4
                archive.addfile(member, io.BytesIO(b'test'))
        self.final.chmod(0o600)
        overlay = [dict(path=name, sha256=checksum(data), size=len(data),
                        mode=format(wifi_profile.BOOTSTRAP_FILES[name], '04o'))
                   for name, data in self.bootstrap.items()]
        overlay.append(dict(path='usr/lib/teavpn/core.py', sha256='c' * 64, size=10, mode='0644'))
        overlay.append(dict(path='lib/upgrade/keep.d/teavpn', sha256='d' * 64, size=100, mode='0644'))
        existing = {item['path'] for item in overlay}
        for name in build.REQUIRED_OVERLAY:
            if name not in existing:
                overlay.append(dict(path=name, sha256=checksum(name.encode()), size=10,
                                    mode='0755' if name in build.REQUIRED_EXECUTABLES else '0644'))
        self.write_json('overlay-manifest.json', overlay)
        self.write_json('payload-verified.json', [{'path': item['path'], 'sha256': item['sha256']} for item in overlay])
        self.write_json('firmware-metadata.json', {
            'supported_devices': [self.lock['supported_device']],
            'version': {'version': self.lock['release'], 'target': self.lock['target']}})
        versions = {name: 'fixture' for name in build.REQUIRED_PACKAGES}
        versions.update(self.lock['package_versions'])
        self.write('packages.manifest', ''.join(name + ' - ' + version + '\n' for name, version in versions.items()).encode())
        self.write_json('final-wifi-proof.json', {
            'version': 1, 'sysupgrade_sha256': build.sha256(self.final),
            'sysupgrade_size': self.final.stat().st_size, 'root_squashfs_sha256': 'e' * 64,
            'files': [dict(item, uid=0, gid=0, type='regular') for item in overlay
                      if item['path'] in wifi_profile.BOOTSTRAP_FILES],
            'keep_d_retains_bootstrap': True, 'markers_absent': True,
            'keep_d_sha256': 'd' * 64, 'network_used': False, 'hardware_tested': False})
        metadata = {key: self.lock[key] for key in ('profile', 'release', 'target')}
        metadata.update(
            bootloader='xiaomi-stock', personalized_private_image=True,
            profile_id=self.profile['profile_id'], ssid=self.profile['ssid'], lan_ip=self.profile['lan_ip'],
            imagebuilder_sha256=self.lock['imagebuilder']['sha256'],
            overlay_sha256=build.sha256(self.directory / 'overlay-manifest.json'),
            final_payload_proof_sha256=build.sha256(self.directory / 'final-wifi-proof.json'),
            images=[self.image_record(self.initial, 'teavpn-secure-wifi-initial-install'),
                    self.image_record(self.final, build_wifi.FINAL_ROLE)])
        self.write_json('release.json', metadata)
        # FIT/CPIO parsing is real. UBI block framing is independently exercised
        # by initial_wifi's tests; this fixture deliberately replaces only it.
        self.extract = patch.object(initial_wifi, 'extract_ubi', side_effect=lambda data: data)
        self.extract.start()

    def tearDown(self):
        self.extract.stop()
        self.temporary.cleanup()
        os.umask(self.old_umask)

    def write(self, name, data):
        path = self.directory / name
        path.write_bytes(data)
        path.chmod(0o600)
        return path

    def write_json(self, name, value):
        return self.write(name, (json.dumps(value, sort_keys=True) + '\n').encode())

    def read_json(self, name):
        return json.loads((self.directory / name).read_text())

    def image_record(self, path, role):
        return dict(name=path.name, role=role, sha256=build.sha256(path), size=path.stat().st_size)

    def write_initial(self, bootstrap=None, modes=None):
        bootstrap = self.bootstrap if bootstrap is None else bootstrap
        fit, kernel, dtb = fit_image(bootstrap, modes)
        self.write(self.initial.name, fit)
        proof = dict(
            profile_id=self.profile['profile_id'], source_official_sha256=self.lock['initial_image']['sha256'],
            sha256=build.sha256(self.initial), size=self.initial.stat().st_size,
            kernel_sha256=checksum(kernel), dtb_sha256=checksum(dtb),
            bootstrap_manifest=[dict(path=name, sha256=checksum(data), size=len(data),
                                     mode=format((modes or wifi_profile.BOOTSTRAP_FILES)[name], '04o'))
                                for name, data in bootstrap.items()])
        self.write_json('initial-wifi-proof.json', proof)
        if (self.directory / 'release.json').exists():
            metadata = self.read_json('release.json')
            metadata['images'][0] = self.image_record(self.initial, 'teavpn-secure-wifi-initial-install')
            self.write_json('release.json', metadata)

    def update_overlay(self, callback):
        overlay = self.read_json('overlay-manifest.json')
        callback(overlay)
        self.write_json('overlay-manifest.json', overlay)
        self.write_json('payload-verified.json', [{'path': item['path'], 'sha256': item['sha256']} for item in overlay])
        metadata = self.read_json('release.json')
        metadata['overlay_sha256'] = build.sha256(self.directory / 'overlay-manifest.json')
        self.write_json('release.json', metadata)

    def replace_personalized_profile(self, **changes):
        """Repack real FIT/CPIO and update every hash-bound final proof fixture."""
        self.profile.update(changes)
        self.bootstrap['etc/teavpn/bootstrap.json'] = json.dumps(self.profile).encode()
        self.write_initial()
        for filename in ('overlay-manifest.json', 'final-wifi-proof.json'):
            data = self.read_json(filename)
            entries = data if isinstance(data, list) else data['files']
            for item in entries:
                if item['path'] == 'etc/teavpn/bootstrap.json':
                    item.update(sha256=checksum(self.bootstrap[item['path']]), size=len(self.bootstrap[item['path']]))
            self.write_json(filename, data)
        overlay = self.read_json('overlay-manifest.json')
        self.write_json('payload-verified.json', [{'path': entry['path'], 'sha256': entry['sha256']} for entry in overlay])
        metadata = self.read_json('release.json')
        metadata.update(overlay_sha256=build.sha256(self.directory / 'overlay-manifest.json'),
                        final_payload_proof_sha256=build.sha256(self.directory / 'final-wifi-proof.json'))
        self.write_json('release.json', metadata)

    def test_a_matching_private_pair_passes_real_fit_cpio_and_sysupgrade_validation(self):
        metadata = build_wifi.verify(self.directory, self.lock)
        self.assertEqual(metadata['profile_id'], self.profile['profile_id'])
        self.assertEqual(metadata['ssid'], self.profile['ssid'])
        self.assertFalse(metadata.get('hardware_tested', False))

    def test_open_and_eight_character_wpa_profiles_pass_complete_pair_proof_validation(self):
        for psk in ('', '12345678'):
            with self.subTest(open_network=not bool(psk)):
                self.replace_personalized_profile(psk=psk)
                metadata = build_wifi.verify(self.directory, self.lock)
                self.assertEqual(metadata['profile_id'], self.profile['profile_id'])
                entries = {entry.name: entry for entry in initial_wifi.parse_cpio(
                    lzma.decompress(initial_wifi.inspect_fit(self.initial.read_bytes())[-1].props['data']))}
                embedded = json.loads(entries['etc/teavpn/bootstrap.json'].data)
                self.assertEqual(embedded['psk'], psk)
                self.assertEqual(embedded['root_password_hash'], self.profile['root_password_hash'])

    def test_open_network_cannot_bypass_admin_hash_or_cross_stage_wifi_mode_matching(self):
        self.replace_personalized_profile(psk='', root_password_hash='')
        with self.assertRaises(ValueError):
            build_wifi.verify(self.directory, self.lock)
        self.replace_personalized_profile(root_password_hash='$6$rounds=100000$testsalt$' + 'B' * 86)
        build_wifi.verify(self.directory, self.lock)
        altered = dict(self.bootstrap, **{'etc/teavpn/bootstrap.json': json.dumps(dict(self.profile, psk='12345678')).encode()})
        self.write_initial(bootstrap=altered)
        with self.assertRaisesRegex(ValueError, 'bootstrap bytes or permissions'):
            build_wifi.verify(self.directory, self.lock)

    def test_both_installation_stages_are_required(self):
        metadata = self.read_json('release.json')
        for images in ([metadata['images'][0]], [metadata['images'][1]],
                       [metadata['images'][0], metadata['images'][0]]):
            with self.subTest(roles=[item['role'] for item in images]):
                self.write_json('release.json', dict(metadata, images=images))
                with self.assertRaisesRegex(ValueError, 'Both secure Wi-Fi stages'):
                    build_wifi.verify(self.directory, self.lock)

    def test_changed_firmware_bytes_are_rejected_for_each_stage(self):
        for path in (self.initial, self.final):
            with self.subTest(stage=path.suffix):
                original = path.read_bytes()
                path.write_bytes(original + b'changed')
                try:
                    with self.assertRaisesRegex(ValueError, 'checksum or size'):
                        build_wifi.verify(self.directory, self.lock)
                finally:
                    path.write_bytes(original)

    def test_each_image_and_release_directory_must_remain_private(self):
        for path in (self.initial, self.final, self.directory, self.directory / 'final-wifi-proof.json'):
            with self.subTest(path=path.name):
                mode = stat.S_IMODE(path.stat().st_mode)
                path.chmod(0o755 if path.is_dir() else 0o644)
                try:
                    with self.assertRaisesRegex(ValueError, 'private|public'):
                        build_wifi.verify(self.directory, self.lock)
                finally:
                    path.chmod(mode)

    def test_image_symlink_and_release_directory_symlink_are_rejected(self):
        external = self.root / 'external-initial.ubi'
        self.initial.rename(external)
        self.initial.symlink_to(external)
        with self.assertRaises(ValueError):
            build_wifi.verify(self.directory, self.lock)
        self.initial.unlink()
        external.rename(self.initial)
        alias = self.root / 'release-alias'
        alias.symlink_to(self.directory, target_is_directory=True)
        with self.assertRaises(ValueError):
            build_wifi.verify(alias, self.lock)

    def test_wrong_hardware_bootloader_and_unpersonalized_release_are_rejected(self):
        metadata = self.read_json('release.json')
        for field, value in (('profile', self.lock['profile'] + '-ubootmod'),
                             ('bootloader', 'ubootmod'), ('release', 'old'),
                             ('personalized_private_image', False),
                             ('imagebuilder_sha256', '0' * 64)):
            with self.subTest(field=field):
                self.write_json('release.json', dict(metadata, **{field: value}))
                with self.assertRaises(ValueError):
                    build_wifi.verify(self.directory, self.lock)

    def test_initial_stage_must_match_official_source_and_release_profile(self):
        proof = self.read_json('initial-wifi-proof.json')
        for field, value in (('source_official_sha256', '0' * 64),
                             ('profile_id', 'f' * 16), ('sha256', '1' * 64),
                             ('kernel_sha256', '2' * 64), ('dtb_sha256', '3' * 64)):
            with self.subTest(field=field):
                self.write_json('initial-wifi-proof.json', dict(proof, **{field: value}))
                with self.assertRaises(ValueError):
                    build_wifi.verify(self.directory, self.lock)

    def test_initial_and_final_must_contain_identical_bootstrap_credentials(self):
        altered = dict(self.bootstrap)
        altered['etc/teavpn/bootstrap.json'] = json.dumps(dict(self.profile, psk='Z' * 32)).encode()
        self.write_initial(altered)
        with self.assertRaisesRegex(ValueError, 'bootstrap bytes or permissions'):
            build_wifi.verify(self.directory, self.lock)

    def test_consistent_sidecars_cannot_hide_a_different_profile_in_bootstrap(self):
        other = dict(self.profile, profile_id='fedcba9876543210', ssid='TeaVPN-Setup-fedcba98')
        altered = dict(self.bootstrap, **{'etc/teavpn/bootstrap.json': json.dumps(other).encode()})
        self.write_initial(altered)
        self.update_overlay(lambda overlay: next(item for item in overlay if item['path'] == 'etc/teavpn/bootstrap.json').update(sha256=checksum(altered['etc/teavpn/bootstrap.json'])))
        with self.assertRaisesRegex(ValueError, 'identity differs'):
            build_wifi.verify(self.directory, self.lock)

    def test_release_ssid_cannot_claim_a_different_network(self):
        metadata = self.read_json('release.json')
        self.write_json('release.json', dict(metadata, ssid='TeaVPN-Setup-ffffffff'))
        with self.assertRaises(ValueError):
            build_wifi.verify(self.directory, self.lock)

    def test_initial_bootstrap_mode_must_protect_credentials(self):
        modes = dict(wifi_profile.BOOTSTRAP_FILES, **{'etc/teavpn/bootstrap.json': 0o644})
        self.write_initial(modes=modes)
        with self.assertRaisesRegex(ValueError, 'permissions'):
            build_wifi.verify(self.directory, self.lock)

    def test_final_overlay_mode_cannot_make_credentials_world_readable(self):
        self.update_overlay(lambda overlay: next(item for item in overlay if item['path'] == 'etc/teavpn/bootstrap.json').update(mode='0644'))
        with self.assertRaisesRegex(ValueError, 'permissions'):
            build_wifi.verify(self.directory, self.lock)

    def test_manifest_tampering_and_unverified_packed_payload_are_rejected(self):
        path = self.directory / 'overlay-manifest.json'
        original = path.read_bytes()
        path.write_bytes(original + b' ')
        with self.assertRaisesRegex(ValueError, 'overlay manifest'):
            build_wifi.verify(self.directory, self.lock)
        path.write_bytes(original)
        self.write_json('payload-verified.json', [])
        with self.assertRaisesRegex(ValueError, 'packed payload'):
            build_wifi.verify(self.directory, self.lock)

    def test_consistent_old_image_cannot_omit_a_current_runtime_component(self):
        original = self.read_json('overlay-manifest.json')
        for name in build.REQUIRED_OVERLAY:
            with self.subTest(missing=name):
                def omit(overlay):
                    overlay[:] = [dict(item) for item in original if item['path'] != name]
                self.update_overlay(omit)
                with self.assertRaisesRegex(ValueError, 'current required runtime'):
                    build_wifi.verify(self.directory, self.lock)

    def test_consistent_image_cannot_install_nonexecutable_runtime_entrypoints(self):
        original = self.read_json('overlay-manifest.json')
        for name in build.REQUIRED_EXECUTABLES:
            with self.subTest(entrypoint=name):
                def alter(overlay):
                    overlay[:] = [dict(item) for item in original]
                    next(item for item in overlay if item['path'] == name)['mode'] = '0644'
                self.update_overlay(alter)
                with self.assertRaisesRegex(ValueError, 'must be executable'):
                    build_wifi.verify(self.directory, self.lock)

    def test_initial_bootstrap_proof_cannot_omit_a_required_file(self):
        proof = self.read_json('initial-wifi-proof.json')
        proof['bootstrap_manifest'] = proof['bootstrap_manifest'][1:]
        self.write_json('initial-wifi-proof.json', proof)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            build_wifi.verify(self.directory, self.lock)

    def test_wrong_board_in_final_sysupgrade_is_rejected_even_with_updated_image_hash(self):
        with tarfile.open(self.final, 'w:') as archive:
            for name in ('CONTROL', 'kernel', 'root'):
                member = tarfile.TarInfo('sysupgrade-' + self.lock['profile'] + '-ubootmod/' + name)
                member.size = 4
                archive.addfile(member, io.BytesIO(b'test'))
        metadata = self.read_json('release.json')
        metadata['images'][1] = self.image_record(self.final, build_wifi.FINAL_ROLE)
        proof = self.read_json('final-wifi-proof.json')
        proof.update(sysupgrade_sha256=build.sha256(self.final), sysupgrade_size=self.final.stat().st_size)
        self.write_json('final-wifi-proof.json', proof)
        metadata['final_payload_proof_sha256'] = build.sha256(self.directory / 'final-wifi-proof.json')
        self.write_json('release.json', metadata)
        with self.assertRaisesRegex(ValueError, 'Unexpected entry'):
            build_wifi.verify(self.directory, self.lock)

    def test_pinned_xray_version_is_required(self):
        path = self.directory / 'packages.manifest'
        original = path.read_text()
        expected = self.lock['package_versions']['xray-core']
        path.write_text(original.replace('xray-core - ' + expected, 'xray-core - old'))
        with self.assertRaisesRegex(ValueError, 'pinned package'):
            build_wifi.verify(self.directory, self.lock)

    def test_final_payload_proof_is_required_and_bound_to_release_and_image(self):
        metadata = self.read_json('release.json')
        proof = self.read_json('final-wifi-proof.json')
        for altered in (dict(proof, sysupgrade_sha256='0' * 64),
                        dict(proof, keep_d_retains_bootstrap=False),
                        dict(proof, markers_absent=False),
                        dict(proof, keep_d_sha256='0' * 64),
                        dict(proof, files=proof['files'][:2])):
            with self.subTest(fields=list(altered)):
                self.write_json('final-wifi-proof.json', altered)
                self.write_json('release.json', dict(metadata, final_payload_proof_sha256=build.sha256(self.directory / 'final-wifi-proof.json')))
                with self.assertRaises(ValueError):
                    build_wifi.verify(self.directory, self.lock)
        self.write_json('final-wifi-proof.json', proof)
        self.write_json('release.json', dict(metadata, final_payload_proof_sha256='0' * 64))
        with self.assertRaises(ValueError):
            build_wifi.verify(self.directory, self.lock)

    def test_checksum_file_detects_changed_release_metadata(self):
        name = 'firmware-metadata.json'
        self.write('TEAVPN-SHA256SUMS', (build.sha256(self.directory / name) + '  ' + name + '\n').encode())
        build_wifi.verify(self.directory, self.lock)
        with (self.directory / name).open('a') as stream:
            stream.write(' ')
        with self.assertRaisesRegex(ValueError, 'metadata checksum'):
            build_wifi.verify(self.directory, self.lock)


class FutureBuildPrivacyTests(unittest.TestCase):
    def test_imagebuilder_output_is_made_private_before_payload_inspection(self):
        old_umask = os.umask(0o077)
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary).resolve()
                firmware = root / 'firmware'
                (firmware / 'artifacts').mkdir(parents=True)
                profile, _ = wifi_profile.create_profile(root / 'profiles', hasher=lambda _: '$6$rounds=100000$salt$' + 'A' * 86)
                lock = build.read_json(build.LOCK_PATH)
                bootstrap = [{'path': 'fixture-only'}]

                def download(lock, name, cache):
                    path = cache / lock[name]['name']
                    path.write_text('{}' if name == 'profiles' else 'cached fixture')
                    return path

                def stage(runtime, ui, destination, epoch, native_bundle=None):
                    destination.mkdir()
                    return []

                def builder(command):
                    output = next(profile.glob('candidate-*/release'))
                    image = output / 'fixture-xiaomi_mi-router-ax3000t-squashfs-sysupgrade.bin'
                    image.write_bytes(b'ImageBuilder output')
                    image.chmod(0o644)
                    (output / 'fixture.manifest').write_text('xray-core - fixture\n')

                def initial(official, overlay, output, volume):
                    image = output / 'fixture-initial.ubi'
                    image.write_bytes(b'initial fixture')
                    return dict(name=image.name, role='teavpn-secure-wifi-initial-install',
                                sha256=build.sha256(image), size=image.stat().st_size,
                                bootstrap_manifest=bootstrap)

                def inspect(image, manifest, volume):
                    self.assertEqual(image.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(image.parent.stat().st_mode & 0o777, 0o700)
                    self.assertEqual(manifest, bootstrap)
                    self.assertEqual(volume, 'teavpn-test-volume')
                    return {'version': 1, 'private_mode_was_verified': True}

                with patch.object(build_wifi, 'FIRMWARE', firmware), \
                        patch.object(build, 'download_verified', side_effect=download), \
                        patch.object(build, 'validate_profile'), \
                        patch.object(build, 'stage_overlay', side_effect=stage), \
                        patch.object(build, 'run', side_effect=builder), \
                        patch.object(initial_wifi, 'build_initial', side_effect=initial), \
                        patch.object(verify_wifi_payload, 'verify_final_payload', side_effect=inspect) as inspection, \
                        patch.object(build_wifi, 'verify', return_value={}), \
                        patch('sys.stdout', new=io.StringIO()):
                    build_wifi.build_pair(SimpleNamespace(profile=profile, work_volume='teavpn-test-volume'), lock)
                inspection.assert_called_once()
                release = profile / 'release'
                metadata = build.read_json(release / 'release.json')
                self.assertEqual(metadata['final_payload_proof_sha256'], build.sha256(release / 'final-wifi-proof.json'))
                self.assertEqual((release / 'final-wifi-proof.json').stat().st_mode & 0o777, 0o600)
        finally:
            os.umask(old_umask)


if __name__ == '__main__':
    unittest.main()
