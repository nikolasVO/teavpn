import copy
import json
import lzma
from pathlib import Path
import stat
import tempfile
import unittest
import zlib
import struct

import initial_wifi as initial


EPOCH = 1792273538


def entry(name, data=b"", mode=stat.S_IFREG | 0o644, inode=1):
    return initial.CpioEntry(name, [inode, mode, 0, 0, 1, EPOCH, len(data), 0, 0, 0, 0, len(name.encode()) + 1, 0], data)


def bootstrap_files():
    config = {"ssid": "TeaVPN-Test", "psk": "PUBLIC_TEST_ONLY_1234567890", "root_password_hash": "$6$testsalt$" + "A" * 86,
              "lan_ip": "192.168.32.1", "country": "RU", "profile_id": "test-profile"}
    return [(name, json.dumps(config).encode() if name.endswith(".json") else b"#!/bin/sh\nexit 0\n", mode) for name, mode in sorted(initial.BOOTSTRAP_FILES.items())]


def fixture():
    metadata = {"reservations": b"\0" * 16, "version": 17, "compatible": 16, "cpu": 0}
    board = initial.Node("", {"compatible": initial.DEVICE.encode() + b"\0mediatek,mt7981\0"})
    dtb = initial.pack_fdt(board, metadata)
    names = ["bin/ubus", "usr/bin/jsonfilter", "sbin/uci", "sbin/wifi", "sbin/sysupgrade", "usr/sbin/wpad",
             "lib/modules/6.12.112/mt7915e.ko", "lib/firmware/mediatek/mt7981_wm.bin"]
    entries = []
    directories = set()
    for name in names + ["etc/uci-defaults", "etc/config"]:
        for parent in Path(name).parents:
            if str(parent) != ".":
                directories.add(parent.as_posix())
    directories |= {"etc/uci-defaults", "etc/config"}
    for index, name in enumerate(sorted(directories)):
        entries.append(entry(name, mode=stat.S_IFDIR | 0o755, inode=index + 1))
    for index, name in enumerate(names):
        entries.append(entry(name, b"public-test-bytes", inode=index + 100))
    archive = initial.pack_cpio(entries, EPOCH)
    initrd = lzma.compress(archive, check=lzma.CHECK_CRC32)
    def image(name, kind, data, extra=None):
        node = initial.Node(name, {"type": kind.encode() + b"\0", "arch": b"arm64\0", "data": data, **(extra or {})})
        node.children = [initial.Node("hash-" + str(index), {"algo": algorithm.encode() + b"\0", "value": initial.image_hash(algorithm, data)}) for index, algorithm in enumerate(["crc32", "sha1"])]
        return node
    images = initial.Node("images", children=[image("kernel-1", "kernel", b"unchanged-compressed-kernel", {"compression": b"lzma\0", "load": struct.pack(">I", 0x48000000), "entry": struct.pack(">I", 0x48000000)}), image("fdt-1", "flat_dt", dtb), image("initrd-1", "ramdisk", initrd)])
    config = initial.Node("config-1", {"kernel": b"kernel-1\0", "fdt": b"fdt-1\0", "ramdisk": b"initrd-1\0"})
    root = initial.Node("", {"description": b"public-test-fit\0", "timestamp": struct.pack(">I", EPOCH)}, [images, initial.Node("configurations", {"default": b"config-1\0"}, [config])])
    return initial.pack_fdt(root, metadata), entries


class FitRepackTests(unittest.TestCase):
    def test_repack_changes_only_ramdisk_and_its_hashes_and_preserves_every_upstream_file(self):
        source, old_entries = fixture()
        result, proof = initial.repack_fit(source, bootstrap_files(), EPOCH)
        old_root, _, old_kernel, old_dtb, old_ramdisk = initial.inspect_fit(source)
        new_root, _, kernel, dtb, ramdisk = initial.inspect_fit(result)
        self.assertEqual(kernel.props, old_kernel.props)
        self.assertEqual(dtb.props, old_dtb.props)
        old_properties, new_properties = initial.fdt_properties(old_root), initial.fdt_properties(new_root)
        changed = {key for key in old_properties if old_properties[key] != new_properties[key]}
        self.assertEqual(changed, {("/images/initrd-1", "data"), ("/images/initrd-1/hash-0", "value"), ("/images/initrd-1/hash-1", "value")})
        verified = {item.name: item for item in initial.parse_cpio(lzma.decompress(ramdisk.props["data"]))}
        for item in old_entries:
            self.assertEqual(verified[item.name], item)
        for name, data, mode in bootstrap_files():
            self.assertEqual(verified[name].data, data)
            self.assertEqual(stat.S_IMODE(verified[name].fields[1]), mode)
        self.assertTrue(proof["unchanged_fit_properties_verified"])
        self.assertTrue(all(proof["requirements"].values()))

    def test_corrupt_image_hash_rejected(self):
        source, _ = fixture()
        root, metadata = initial.parse_fdt(source)
        root.child("images").child("kernel-1").props["data"] += b"corruption"
        with self.assertRaises(ValueError):
            initial.inspect_fit(initial.pack_fdt(root, metadata))

    def test_wrong_board_rejected_even_with_valid_fit_hashes(self):
        source, _ = fixture()
        root, metadata = initial.parse_fdt(source)
        dtb = root.child("images").child("fdt-1")
        board, board_metadata = initial.parse_fdt(dtb.props["data"])
        board.props["compatible"] = b"xiaomi,mi-router-ax3000t-ubootmod\0"
        dtb.props["data"] = initial.pack_fdt(board, board_metadata)
        for child in dtb.children:
            child.props["value"] = initial.image_hash(initial.cstring(child.props["algo"]), dtb.props["data"])
        with self.assertRaises(ValueError):
            initial.inspect_fit(initial.pack_fdt(root, metadata))

    def test_unsupported_signature_or_external_payload_rejected(self):
        source, _ = fixture()
        for variant in ["signature", "external"]:
            root, metadata = initial.parse_fdt(source)
            kernel = root.child("images").child("kernel-1")
            if variant == "signature":
                kernel.children.append(initial.Node("signature-1", {}))
            else:
                kernel.props["data-position"] = struct.pack(">I", 4096)
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                initial.inspect_fit(initial.pack_fdt(root, metadata))


class CpioAndOverlayTests(unittest.TestCase):
    def test_cpio_preserves_symlink_and_private_file_modes(self):
        entries = [entry("etc/secret", b"PUBLIC_TEST", stat.S_IFREG | 0o600), entry("bin/tool", b"busybox", stat.S_IFLNK | 0o777, 2)]
        self.assertEqual(initial.parse_cpio(initial.pack_cpio(entries, EPOCH)), entries)

    def test_unsafe_or_truncated_archive_rejected(self):
        invalid = initial.pack_cpio([entry("../escape", b"x")], EPOCH)
        with self.assertRaises(ValueError):
            initial.parse_cpio(invalid)
        with self.assertRaises(ValueError):
            initial.parse_cpio(initial.pack_cpio([entry("file", b"test")], EPOCH)[:115])

    def test_bootstrap_cannot_replace_upstream_file_or_follow_parent_symlink(self):
        files = bootstrap_files()
        with self.assertRaises(ValueError):
            initial.add_overlay([entry(files[0][0], b"existing")], files, EPOCH)
        with self.assertRaises(ValueError):
            initial.add_overlay([entry("etc", b"/tmp", stat.S_IFLNK | 0o777)], files, EPOCH)

    def test_overlay_exact_modes_paths_lan_and_credentials_required(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data, mode in bootstrap_files():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                path.chmod(mode)
            files, profile = initial.overlay_files(root)
            self.assertEqual(profile, "test-profile")
            config_path = root / "etc/teavpn/bootstrap.json"
            config_path.chmod(0o644)
            with self.assertRaises(ValueError):
                initial.overlay_files(root)
            config_path.chmod(0o600)
            config = json.loads(config_path.read_text())
            for key, value in [("lan_ip", "192.168.1.1"), ("psk", "short"), ("root_password_hash", "plaintext")]:
                wrong = dict(config, **{key: value})
                config_path.write_text(json.dumps(wrong))
                with self.subTest(key=key), self.assertRaises(ValueError):
                    initial.overlay_files(root)

    def test_custom_wifi_overlay_supports_short_passphrases_and_utf8_with_strict_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data, mode in bootstrap_files():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                path.chmod(mode)
            config_path = root / 'etc/teavpn/bootstrap.json'
            base = json.loads(config_path.read_text())
            for ssid, psk in [('Я' * 16, '12345678'), ('Open Wi-Fi', ''), ('Дом TeaVPN', 'safe inner space'),
                              ('quotes \'"`$()', 'quotes \'"`$()'), ('A' * 32, 'B' * 63)]:
                config_path.write_text(json.dumps(dict(base, ssid=ssid, psk=psk)))
                files, _ = initial.overlay_files(root)
                payload = dict((name, data) for name, data, _ in files)
                self.assertEqual(json.loads(payload['etc/teavpn/bootstrap.json'])['ssid'], ssid)
                self.assertEqual(json.loads(payload['etc/teavpn/bootstrap.json'])['psk'], psk)
            for patch in [{'ssid': 'Я' * 17}, {'ssid': 'bad\nname'}, {'ssid': 'bad\x7fname'},
                          {'ssid': 'bad\x85name'}, {'ssid': 'bad\u2028name'},
                          {'psk': '1234567'}, {'psk': 'B' * 64}, {'psk': ' leading'},
                          {'psk': 'trailing '}, {'psk': 'пароль123'}, {'psk': None},
                          {'psk': '', 'root_password_hash': ''}]:
                config_path.write_text(json.dumps(dict(base, **patch)))
                with self.subTest(field=next(iter(patch))), self.assertRaises(ValueError):
                    initial.overlay_files(root)


class PinnedUbiTests(unittest.TestCase):
    def test_pinned_official_ubi_crc_profile_and_corruption_guard(self):
        path = Path(__file__).resolve().parent.parent / "artifacts/cache/openwrt-25.12.6-mediatek-filogic-xiaomi_mi-router-ax3000t-initramfs-factory.ubi"
        if not path.exists():
            self.skipTest("Official initial image not downloaded")
        source = path.read_bytes()
        self.assertEqual(initial.digest(source), initial.EXPECTED_SOURCE_SHA256)
        fit = initial.extract_ubi(source)
        initial.inspect_fit(fit)
        damaged = bytearray(source)
        damaged[20] ^= 1
        with self.assertRaises(ValueError):
            initial.extract_ubi(bytes(damaged))
