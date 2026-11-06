import copy
import hashlib
import io
import os
from pathlib import Path
import stat
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import build
import verify_wifi_payload as verifier
import wifi_profile


class PackedPermissionsTests(unittest.TestCase):
    def setUp(self):
        self.old_umask = os.umask(0o077)
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        self.image = self.root / 'private-sysupgrade.bin'
        self.squashfs = b'hsqs' + b'fixture filesystem bytes'
        self.lock = build.read_json(build.LOCK_PATH)
        self.archive()
        self.data = {name: b'private fixture: ' + name.encode() for name in wifi_profile.BOOTSTRAP_FILES}
        self.keep = ('\n'.join(sorted(verifier.KEPT_PATHS)) + '\n').encode()
        self.manifest = [{'path': name, 'sha256': hashlib.sha256(data).hexdigest(),
                          'size': len(data), 'mode': format(wifi_profile.BOOTSTRAP_FILES[name], '04o')}
                         for name, data in self.data.items()]
        self.metadata = {name: {'mode': stat.filemode(stat.S_IFREG | wifi_profile.BOOTSTRAP_FILES[name]),
                                'uid': 0, 'gid': 0, 'size': len(data)}
                         for name, data in self.data.items()}
        self.metadata[verifier.KEEP_D] = {'mode': '-rw-r--r--', 'uid': 0, 'gid': 0, 'size': len(self.keep)}
        self.job_paths = []

    def tearDown(self):
        self.temporary.cleanup()
        os.umask(self.old_umask)

    def archive(self, kind='regular', duplicate=False, board=None):
        with tarfile.open(self.image, 'w:') as archive:
            base = 'sysupgrade-' + (board or self.lock['profile']) + '/'
            for name in ('CONTROL', 'kernel', 'root'):
                member = tarfile.TarInfo(base + name)
                data = self.squashfs if name == 'root' else b'fixture'
                if kind == 'symlink' and name == 'root':
                    member.type = tarfile.SYMTYPE
                    member.linkname = '/outside-must-not-be-read'
                    archive.addfile(member)
                else:
                    member.size = len(data)
                    archive.addfile(member, io.BytesIO(data))
                    if duplicate and name == 'root':
                        archive.addfile(member, io.BytesIO(data))
        self.image.chmod(0o600)

    def docker(self, command, **kwargs):
        self.assertEqual(command[:3], ['docker', 'run', '--rm'])
        self.assertIn('--pull=never', command)
        self.assertIn('--network=none', command)
        self.assertIn('--read-only', command)
        self.assertIn('--cap-drop=ALL', command)
        self.assertIn('--security-opt=no-new-privileges', command)
        self.assertEqual(command[command.index('--user') + 1], str(os.getuid()) + ':' + str(os.getgid()))
        self.assertIn('type=volume,source=teavpn-test-volume,target=/work,readonly', command)
        mount = next(value for value in command if value.startswith('type=bind,source='))
        self.assertTrue(mount.endswith(',target=/job,readonly'))
        job = Path(mount[len('type=bind,source='):].split(',target=', 1)[0])
        self.job_paths.append(job)
        self.assertEqual(stat.S_IMODE(job.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((job / 'root.squashfs').stat().st_mode), 0o600)
        self.assertEqual((job / 'root.squashfs').read_bytes(), self.squashfs)
        self.assertEqual(kwargs['stdout'], verifier.subprocess.PIPE)
        self.assertEqual(kwargs['stderr'], verifier.subprocess.PIPE)
        self.assertEqual(kwargs['timeout'], 90)
        if '-lln' in command:
            lines = ['drwxr-xr-x 0/0 100 2026-11-06 00:00 squashfs-root']
            for name, item in self.metadata.items():
                lines.append(f"{item['mode']} {item['uid']}/{item['gid']} {item['size']} 2026-11-06 00:00 squashfs-root/{name}")
            return SimpleNamespace(returncode=0, stdout=('\n'.join(lines) + '\n').encode(), stderr=b'')
        self.assertIn('-cat', command)
        name = command[-1]
        data = self.keep if name == verifier.KEEP_D else self.data[name]
        return SimpleNamespace(returncode=0, stdout=data, stderr=b'')

    def verify(self):
        with patch.object(verifier.subprocess, 'run', side_effect=self.docker):
            return verifier.verify_final_payload(self.image, self.manifest, 'teavpn-test-volume')

    def test_real_archive_boundary_and_mocked_offline_inspection_produce_only_public_proof(self):
        with patch('sys.stdout', new=io.StringIO()) as output:
            proof = self.verify()
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(proof['sysupgrade_sha256'], build.sha256(self.image))
        self.assertEqual(proof['root_squashfs_sha256'], hashlib.sha256(self.squashfs).hexdigest())
        self.assertTrue(proof['keep_d_retains_bootstrap'])
        self.assertTrue(proof['markers_absent'])
        self.assertFalse(proof['network_used'])
        self.assertEqual(len(proof['files']), 3)
        for item in proof['files']:
            self.assertEqual((item['uid'], item['gid'], item['type']), (0, 0, 'regular'))
        self.assertTrue(self.job_paths)
        self.assertTrue(all(not path.exists() for path in self.job_paths))
        self.assertEqual(self.image.stat().st_mode & 0o777, 0o600)

    def test_actual_type_permissions_and_numeric_ownership_must_match(self):
        name = 'etc/teavpn/bootstrap.json'
        original = dict(self.metadata[name])
        for field, value in (('mode', '-rw-r--r--'), ('mode', 'lrw-------'), ('uid', 1), ('gid', 1), ('size', 999)):
            with self.subTest(field=field, value=value):
                self.metadata[name] = dict(original, **{field: value})
                with self.assertRaisesRegex(ValueError, 'type, permissions, ownership or size'):
                    self.verify()

    def test_hash_is_checked_from_actual_packed_bytes(self):
        name = 'usr/lib/teavpn/bootstrap.sh'
        self.data[name] = b'X' * len(self.data[name])
        with self.assertRaisesRegex(ValueError, 'bytes differ'):
            self.verify()

    def test_keep_list_must_retain_both_markers_and_private_bootstrap(self):
        for omitted in ('/etc/teavpn/bootstrap.json', '/' + verifier.MARKERS[0], '/' + verifier.MARKERS[1]):
            with self.subTest(path=omitted):
                self.keep = ('\n'.join(sorted(verifier.KEPT_PATHS - {omitted})) + '\n').encode()
                with self.assertRaisesRegex(ValueError, 'retain bootstrap state'):
                    self.verify()

    def test_keep_list_itself_must_be_a_root_owned_regular_file(self):
        self.metadata[verifier.KEEP_D]['uid'] = 501
        with self.assertRaisesRegex(ValueError, 'keep-list is missing or unsafe'):
            self.verify()

    def test_applied_markers_must_be_absent_from_pristine_firmware(self):
        for name in verifier.MARKERS:
            with self.subTest(marker=name):
                self.metadata[name] = {'mode': '-rw-------', 'uid': 0, 'gid': 0, 'size': 16}
                with self.assertRaisesRegex(ValueError, 'applied bootstrap markers'):
                    self.verify()
                del self.metadata[name]

    def test_no_docker_runs_for_unsafe_manifest_or_work_volume(self):
        bad = copy.deepcopy(self.manifest)
        bad[0]['path'] = '../../outside'
        duplicate = [self.manifest[0], self.manifest[0], self.manifest[1]]
        bad_mode = copy.deepcopy(self.manifest)
        bad_mode[0]['mode'] = '0777'
        with patch.object(verifier.subprocess, 'run') as docker:
            for manifest in (bad, duplicate, bad_mode, []):
                with self.subTest(manifest=manifest), self.assertRaises(ValueError):
                    verifier.verify_final_payload(self.image, manifest, 'teavpn-test-volume')
            with self.assertRaises(ValueError):
                verifier.verify_final_payload(self.image, self.manifest, 'arbitrary/host/path')
        docker.assert_not_called()

    def test_private_image_cannot_be_public_or_a_symlink(self):
        with patch.object(verifier.subprocess, 'run') as docker:
            self.image.chmod(0o644)
            with self.assertRaises(ValueError):
                verifier.verify_final_payload(self.image, self.manifest, 'teavpn-test-volume')
            self.image.chmod(0o600)
            link = self.root / 'image-link.bin'
            link.symlink_to(self.image)
            with self.assertRaises(ValueError):
                verifier.verify_final_payload(link, self.manifest, 'teavpn-test-volume')
        docker.assert_not_called()

    def test_tar_symlinks_duplicate_root_and_wrong_board_are_rejected_without_extraction(self):
        with patch.object(verifier.subprocess, 'run') as docker:
            for options in ({'kind': 'symlink'}, {'duplicate': True}, {'board': self.lock['profile'] + '-ubootmod'}):
                with self.subTest(options=options):
                    self.archive(**options)
                    with self.assertRaises(ValueError):
                        verifier.verify_final_payload(self.image, self.manifest, 'teavpn-test-volume')
        docker.assert_not_called()
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), [self.image.name])

    def test_docker_failure_hides_private_diagnostics_and_cleans_temporary_file(self):
        def failed(command, **kwargs):
            self.docker(command, **kwargs)
            return SimpleNamespace(returncode=1, stdout=b'PRIVATE_CONFIGURATION', stderr=b'PRIVATE_PASSWORD')
        with patch.object(verifier.subprocess, 'run', side_effect=failed):
            with self.assertRaisesRegex(ValueError, 'private diagnostics withheld') as caught:
                verifier.verify_final_payload(self.image, self.manifest, 'teavpn-test-volume')
        self.assertNotIn('PRIVATE_', str(caught.exception))
        self.assertTrue(all(not path.exists() for path in self.job_paths))

    def test_image_changed_during_verification_is_rejected(self):
        def changed(command, **kwargs):
            result = self.docker(command, **kwargs)
            if '-lln' in command:
                with self.image.open('ab') as stream:
                    stream.write(b'changed-after-extraction')
            return result
        with patch.object(verifier.subprocess, 'run', side_effect=changed):
            with self.assertRaisesRegex(ValueError, 'changed during'):
                verifier.verify_final_payload(self.image, self.manifest, 'teavpn-test-volume')


if __name__ == '__main__':
    unittest.main()
