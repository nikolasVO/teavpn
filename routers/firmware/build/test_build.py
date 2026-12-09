import copy
import importlib.util
import json
import io
import os
from pathlib import Path
import tempfile
import tarfile
import unittest
from unittest import mock
import subprocess

SPEC = importlib.util.spec_from_file_location("firmware_build", Path(__file__).with_name("build.py"))
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)


class ProfileGuardTests(unittest.TestCase):
    def setUp(self):
        self.lock = build.read_json(build.LOCK_PATH)

    def test_stock_lock_is_accepted_and_ubootmod_cannot_be_substituted(self):
        build.validate_lock(self.lock)
        other = copy.deepcopy(self.lock)
        other["profile"] += "-ubootmod"
        with self.assertRaisesRegex(ValueError, "stock-bootloader"):
            build.validate_lock(other)

    def test_official_profile_identity_and_initial_image_are_checked(self):
        lock = self.lock
        profile = {"supported_devices": [lock["supported_device"]], "images": [copy.deepcopy(lock["initial_image"])]}
        metadata = {"target": lock["target"], "version_number": lock["release"], "arch_packages": lock["architecture"], "profiles": {lock["profile"]: profile}}
        build.validate_profile(metadata, lock)
        profile["images"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "initial installation"):
            build.validate_profile(metadata, lock)

    def test_built_metadata_must_match_device_and_platform(self):
        data = {"supported_devices": [self.lock["supported_device"]], "version": {"version": self.lock["release"], "target": self.lock["target"]}}
        build.validate_firmware_metadata(data, self.lock)
        data["supported_devices"] = ["xiaomi,mi-router-ax3000t-ubootmod"]
        with self.assertRaises(ValueError):
            build.validate_firmware_metadata(data, self.lock)

    def test_sysupgrade_archive_must_contain_the_exact_board_kernel_and_root(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "image.bin"
            for board in ("xiaomi_mi-router-ax3000t", "xiaomi_mi-router-ax3000t-ubootmod"):
                with tarfile.open(path, "w:") as archive:
                    for name in ("CONTROL", "kernel", "root"):
                        member = tarfile.TarInfo("sysupgrade-" + board + "/" + name)
                        member.size = 4
                        archive.addfile(member, io.BytesIO(b"test"))
                if board == self.lock["profile"]:
                    build.validate_sysupgrade_archive(path, self.lock)
                else:
                    with self.assertRaisesRegex(ValueError, "Unexpected entry"):
                        build.validate_sysupgrade_archive(path, self.lock)


class PackagePinningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.builder = Path(self.temp.name)
        (self.builder / 'dl').mkdir()
        (self.builder / 'packages').mkdir()
        self.archive = self.builder / 'dl/xray-core-26.10.21-r1.fixture.apk'
        self.archive.write_bytes(b'reviewed package fixture')
        self.lock = {'packages': ['xray-core', 'python3-light'],
                     'package_versions': {'xray-core': '26.10.21-r1'},
                     'package_archives': {'xray-core': {'name': self.archive.name,
                                                      'sha256': build.sha256(self.archive)}}}
        self.makefile = self.builder / 'Makefile'
        self.makefile.write_text('''define FormatPackages
$(strip $(foreach pkg,$(strip $(subst ",,$(1))),
  $(eval pkg_name:=$(firstword $(subst =, ,$(pkg))))
  $(if $(findstring =,$(pkg)),$(eval pkg_ver:==$(lastword $(subst =, ,$(pkg)))))
  $(pkg_name)$(call GetABISuffix,$(pkg_name))$(pkg_ver)
))
endef
all:
\t@echo $(call FormatPackages,$(PACKAGES))
''')

    def test_reviewed_old_package_is_selected_and_version_does_not_leak_to_next_package(self):
        packages = build.prepare_pinned_packages(self.builder, self.lock)
        self.assertEqual(packages, ['xray-core=26.10.21-r1', 'python3-light'])
        result = subprocess.check_output(['make', '-s', 'PACKAGES=' + ' '.join(packages)],
                                         cwd=self.builder, text=True).strip()
        self.assertEqual(result, 'xray-core=26.10.21-r1 python3-light')
        staged = self.builder / 'packages/xray-core-26.10.21-r1.apk'
        self.assertEqual(staged.read_bytes(), self.archive.read_bytes())
        self.assertEqual(build.prepare_pinned_packages(self.builder, self.lock), packages)

    def test_cached_rebuild_or_missing_old_archive_is_rejected_before_installation(self):
        self.archive.write_bytes(b'same version but different package')
        with self.assertRaisesRegex(ValueError, 'missing or modified'):
            build.prepare_pinned_packages(self.builder, self.lock)
        self.archive.unlink()
        with self.assertRaisesRegex(ValueError, 'missing or modified'):
            build.prepare_pinned_packages(self.builder, self.lock)
        self.assertEqual(list((self.builder / 'packages').iterdir()), [])

    def test_unrecognized_formatter_is_rejected_instead_of_silently_dropping_pin(self):
        self.makefile.write_text('unrecognized future formatter\n')
        with self.assertRaisesRegex(ValueError, 'Unrecognized ImageBuilder'):
            build.prepare_pinned_packages(self.builder, self.lock)

    def test_version_pin_requires_exact_archive_and_selected_package(self):
        del self.lock['package_archives']['xray-core']
        with self.assertRaisesRegex(ValueError, 'reviewed archive'):
            build.prepare_pinned_packages(self.builder, self.lock)
        self.lock['package_versions']['unknown'] = '1-r1'
        with self.assertRaisesRegex(ValueError, 'Invalid pinned package'):
            build.pinned_package_arguments(self.lock)


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.runtime, self.ui = self.root / "runtime", self.root / "ui"
        self.runtime.mkdir()
        self.ui.mkdir()
        for relative in build.REQUIRED_OVERLAY:
            path = self.runtime / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}" if relative.endswith(".json") else "#!/bin/sh\n")
            path.chmod(0o644 if relative.endswith(".json") else 0o755)
        module = self.runtime / "usr/lib/teavpn/runtime.py"
        module.parent.mkdir(parents=True, exist_ok=True)
        module.write_text("# runtime module\n")
        (self.ui / "index.html").write_text('<script src="./assets/app.js"></script>')
        (self.ui / "assets").mkdir()
        (self.ui / "assets/app.js").write_text("console.log('test')")

    def tearDown(self):
        self.temporary.cleanup()

    def test_staging_is_deterministic_and_preserves_executable_permissions(self):
        first, second = self.root / "first", self.root / "second"
        epoch = 1792273538
        a = build.stage_overlay(self.runtime, self.ui, first, epoch)
        os.utime(self.ui / "index.html", (1, 1))
        cache = self.runtime / "usr/lib/teavpn/__pycache__"
        cache.mkdir()
        (cache / "runtime.cpython-313.pyc").write_bytes(b"local test cache")
        b = build.stage_overlay(self.runtime, self.ui, second, epoch)
        self.assertEqual(a, b)
        self.assertEqual((first / "etc/init.d/teavpn").stat().st_mode & 0o777, 0o755)
        self.assertEqual((first / "etc/hotplug.d/iface/95-teavpn-dhcp-recheck").stat().st_mode & 0o777, 0o755)
        self.assertEqual(int((first / "www/teavpn/index.html").stat().st_mtime), epoch)
        self.assertFalse((first / "etc/config/network").exists())

    def test_factory_overlay_requires_executable_wan_dhcp_recovery_hook(self):
        hook = self.runtime / "etc/hotplug.d/iface/95-teavpn-dhcp-recheck"
        hook.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "executable"):
            build.stage_overlay(self.runtime, self.ui, self.root / "bad-mode", 1)
        hook.unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            build.stage_overlay(self.runtime, self.ui, self.root / "missing-hook", 1)

    def test_secret_files_and_symlinks_are_rejected_before_copy(self):
        for name in (".env", "private.key"):
            path = self.runtime / name
            path.write_text("secret")
            with self.assertRaisesRegex(ValueError, "secret"):
                build.stage_overlay(self.runtime, self.ui, self.root / "stage", 1)
            path.unlink()
        (self.ui / "assets/link.js").symlink_to(self.ui / "assets/app.js")
        with self.assertRaisesRegex(ValueError, "Symlinks"):
            build.stage_overlay(self.runtime, self.ui, self.root / "stage", 1)

    def test_private_key_content_and_network_configuration_are_rejected(self):
        bad = self.runtime / "credentials.txt"
        bad.write_text("-----BEGIN RSA PRIVATE KEY-----\n")
        with self.assertRaisesRegex(ValueError, "Private key"):
            build.stage_overlay(self.runtime, self.ui, self.root / "stage", 1)
        bad.unlink()
        network = self.runtime / "etc/config/network"
        network.parent.mkdir()
        network.write_text("config interface lan\n")
        with self.assertRaisesRegex(ValueError, "preserve OpenWrt"):
            build.stage_overlay(self.runtime, self.ui, self.root / "stage", 1)

    def test_personalized_wifi_credentials_cannot_enter_the_public_release(self):
        private = self.runtime / 'etc/teavpn/bootstrap.json'
        private.write_text('{"psk":"synthetic-test-only"}')
        with self.assertRaisesRegex(ValueError, 'public overlay'):
            build.stage_overlay(self.runtime, self.ui, self.root / 'stage', 1)

    def test_strict_core_requires_reviewed_arm64_bytes_and_keeps_recovery_provenance(self):
        binary = self.root / 'strict-xray'
        data = bytearray(17 * 1024 * 1024)
        data[:6] = b'\x7fELF\x02\x01'
        data[18:20] = b'\xb7\x00'
        binary.write_bytes(data)
        pin = self.root / 'core-lock.json'
        build.write_json(pin, {'artifacts': {build.STRICT_CORE_ARTIFACT: build.sha256(binary)}})
        public = subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048'],
                                capture_output=True, check=True)
        key = subprocess.run(['openssl', 'pkey', '-pubout'], input=public.stdout, capture_output=True, check=True).stdout
        anchor = self.runtime / 'etc/teavpn/policy-keys/test.pem'
        anchor.parent.mkdir(); anchor.write_bytes(key)
        for name in ('core.py', 'engine.py', 'pinned_ru.py', 'pinned_ru_domains.txt'):
            (self.runtime / 'usr/lib/teavpn' / name).write_text('# isolated runtime fixture\n')
        with mock.patch.object(build, 'STRICT_CORE_LOCK_PATH', pin):
            a = build.stage_overlay(self.runtime, self.ui, self.root / 'strict-a', 10, strict_core=binary)
            b = build.stage_overlay(self.runtime, self.ui, self.root / 'strict-b', 10, strict_core=binary)
            self.assertEqual(a, b)
            reviewed = {item['path']: item for item in a}
            self.assertEqual(reviewed['usr/bin/xray']['sha256'], build.sha256(binary))
            metadata = build.read_json(self.root / 'strict-a' / build.STRICT_CORE_METADATA)
            contract = build.read_json(self.root / 'strict-a/usr/lib/teavpn/pinned_ru_contract.json')
            self.assertEqual(contract['strict_core'], metadata)
            self.assertEqual(contract['image_files']['usr/bin/xray'], build.sha256(binary))
            self.assertEqual(metadata['policy_keys']['etc/teavpn/policy-keys/test.pem'], build.sha256(anchor))
            binary.write_bytes(b'corrupted')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                build.stage_overlay(self.runtime, self.ui, self.root / 'corrupt', 10, strict_core=binary)
            self.assertFalse((self.root / 'corrupt').exists())

    def test_large_files_and_private_keys_cannot_use_the_strict_core_exception(self):
        large = self.runtime / 'unreviewed.bin'
        with large.open('wb') as stream:
            stream.truncate(17 * 1024 * 1024)
        with self.assertRaisesRegex(ValueError, 'large overlay'):
            build.stage_overlay(self.runtime, self.ui, self.root / 'large', 1)
        large.unlink()
        fake_public = self.runtime / 'etc/teavpn/policy-keys/test.pem'
        fake_public.parent.mkdir()
        fake_public.write_text('-----BEGIN RSA PRIVATE KEY-----\n')
        with self.assertRaisesRegex(ValueError, 'public policy'):
            build.stage_overlay(self.runtime, self.ui, self.root / 'private', 1)


class ReleaseVerificationTests(unittest.TestCase):
    def test_modified_firmware_bytes_are_rejected(self):
        lock = build.read_json(build.LOCK_PATH)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initial = root / lock["initial_image"]["name"]
            initial.write_bytes(b"official image fixture")
            lock["initial_image"]["sha256"] = build.sha256(initial)
            upgrade = root / "openwrt-25.12.6-mediatek-filogic-xiaomi_mi-router-ax3000t-squashfs-sysupgrade.bin"
            with tarfile.open(upgrade, "w:") as archive:
                for name in ("CONTROL", "kernel", "root"):
                    member = tarfile.TarInfo("sysupgrade-" + lock["profile"] + "/" + name)
                    member.size = 4
                    archive.addfile(member, io.BytesIO(b"test"))
            overlay = [{"path": name, "sha256": "a" * 64,
                        "mode": "0755" if name in build.REQUIRED_EXECUTABLES else "0644"}
                       for name in (*build.REQUIRED_OVERLAY, "www/teavpn/index.html")]
            build.write_json(root / "overlay-manifest.json", overlay)
            build.write_json(root / "payload-verified.json", overlay)
            build.write_json(root / "firmware-metadata.json", {"supported_devices": [lock["supported_device"]], "version": {"version": lock["release"], "target": lock["target"]}})
            packages = {name: "test" for name in build.REQUIRED_PACKAGES}
            packages.update(lock["package_versions"])
            (root / "packages.manifest").write_text("".join(name + " - " + version + "\n" for name, version in packages.items()))
            metadata = {key: lock[key] for key in ("profile", "release", "target")}
            metadata.update(bootloader="xiaomi-stock", imagebuilder_sha256=lock["imagebuilder"]["sha256"], overlay_sha256=build.sha256(root / "overlay-manifest.json"), images=[{"name": path.name, "role": role, "sha256": build.sha256(path), "size": path.stat().st_size} for path, role in ((initial, "official-initial-install"), (upgrade, "teavpn-sysupgrade"))])
            build.write_json(root / "release.json", metadata)
            # OpenWrt writes lowercase sha256sums. Our distinct filename must
            # remain separate on case-insensitive macOS destinations too.
            (root / "sha256sums").write_text("OpenWrt's independent image checksum list\n")
            build.verify_release(root, lock)
            sums = root / "TEAVPN-SHA256SUMS"
            for separator in ("  ", " *"):
                sums.write_text(build.sha256(root / "overlay-manifest.json") + separator + "overlay-manifest.json\n\n")
                build.verify_release(root, lock)
            upgrade.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "checksum or size"):
                build.verify_release(root, lock)


if __name__ == "__main__":
    unittest.main()
