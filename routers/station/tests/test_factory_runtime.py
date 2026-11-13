"""Resumed releases must retain current protections despite valid old hashes."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError, factory

HOOK = "etc/hotplug.d/iface/95-teavpn-dhcp-recheck"


class CachedRuntimeProofTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.root.chmod(0o700)
        self.release = self.root / "release"
        self.release.mkdir(mode=0o700)
        self.cache = self.root / "cache"
        self.cache.mkdir(mode=0o700)
        self.unit = {"router_id": "unit-one", "factory_fingerprint": "own-factory-pin", "profile_id": "0123456789abcdef"}
        self.profile = {"profile_id": self.unit["profile_id"], "ssid": "teavpn_5", "lan_ip": "192.168.32.1"}
        self.write(self.root / "station-owner.json", {**self.unit, "created_by": "station-new-profile-v1"})
        self.initial_data = b"I" * 1048576
        self.official_data = b"O" * 1048576
        self.write(self.release / "initial.bin", self.initial_data)
        self.write(self.release / "final.bin", b"synthetic-final")
        self.write(self.cache / "official.ubi", self.official_data)
        self.lock = {"release": "25.12.6", "target": "mediatek/filogic", "profile": "xiaomi_mi-router-ax3000t",
                     "initial_image": {"name": "official.ubi", "sha256": self.sha(self.official_data)}, "package_versions": {"runtime": "1"}}
        self.write(self.release / "release-lock.json", self.lock)
        verifier = factory.source_module("build")
        self.build = SimpleNamespace(validate_lock=lambda value: self.lock, read_json=lambda path: json.loads(Path(path).read_text()),
            sha256=lambda path: self.sha(Path(path).read_bytes()), REQUIRED_OVERLAY=verifier.REQUIRED_OVERLAY,
            REQUIRED_EXECUTABLES=verifier.REQUIRED_EXECUTABLES,
            REQUIRED_PACKAGES={"runtime"}, validate_sysupgrade_archive=Mock(), validate_firmware_metadata=Mock())
        self.bootstrap_modes = {"etc/teavpn/bootstrap.json": 0o600, "etc/uci-defaults/95-teavpn-secure-wifi": 0o755,
                                "usr/lib/teavpn/bootstrap.sh": 0o755}
        self.bootstrap_data = {name: json.dumps(self.profile).encode() if name.endswith(".json") else b"# synthetic bootstrap\n"
                               for name in self.bootstrap_modes}
        original = SimpleNamespace(name="init", data=b"original", fields=[0, 0o100755])
        added = [SimpleNamespace(name=name, data=self.bootstrap_data[name], fields=[0, 0o100000 | mode])
                 for name, mode in self.bootstrap_modes.items()]
        kernel, dtb = SimpleNamespace(props={"data": b"kernel"}), SimpleNamespace(props={"data": b"dtb"})
        def fit(data):
            ramdisk = SimpleNamespace(props={"data": b"personal" if data == self.initial_data else b"official"})
            return None, None, kernel, dtb, ramdisk
        initial = SimpleNamespace(extract_ubi=lambda value: value, inspect_fit=fit,
                                  parse_cpio=lambda value: [original] + added if value == b"personal" else [original])
        profile_tools = SimpleNamespace(BOOTSTRAP_FILES=self.bootstrap_modes, validate_profile=lambda value: value)
        modules = {"build": self.build, "initial_wifi": initial, "wifi_profile": profile_tools}
        for context in (patch.object(factory, "source_module", side_effect=modules.__getitem__),
                        patch.object(factory.lzma, "decompress", side_effect=lambda value: value)):
            context.start()
            self.addCleanup(context.stop)

    @staticmethod
    def sha(data):
        return hashlib.sha256(data).hexdigest()

    def write(self, path, value):
        path.write_bytes(value if isinstance(value, bytes) else (value if isinstance(value, str) else json.dumps(value)).encode())
        path.chmod(0o600)

    def release_proofs(self, *, include_hook=True, hook_mode="0755", include_runtime=True, omit=(), modes=None):
        images = [{"name": name, "role": role, "sha256": self.sha((self.release / name).read_bytes()), "size": (self.release / name).stat().st_size}
                  for name, role in (("initial.bin", "teavpn-secure-wifi-initial-install"), ("final.bin", "teavpn-secure-wifi-sysupgrade"))]
        overlay = [{"path": name, "sha256": self.sha(data), "size": len(data), "mode": format(self.bootstrap_modes[name], "04o")}
                   for name, data in self.bootstrap_data.items()]
        if include_runtime:
            for name in self.build.REQUIRED_OVERLAY:
                if name not in (HOOK, "lib/upgrade/keep.d/teavpn"):
                    overlay.append({"path": name, "sha256": self.sha(name.encode()), "size": len(name),
                                    "mode": "0755" if name in self.build.REQUIRED_EXECUTABLES else "0644"})
        if include_hook:
            overlay.append({"path": HOOK, "sha256": self.sha(b"hook"), "size": 4, "mode": hook_mode})
        overlay.append({"path": "lib/upgrade/keep.d/teavpn", "sha256": self.sha(b"keep"), "size": 4, "mode": "0644"})
        overlay = [item for item in overlay if item["path"] not in omit]
        for item in overlay:
            if item["path"] in (modes or {}):
                item["mode"] = modes[item["path"]]
        self.write(self.release / "overlay-manifest.json", overlay)
        self.write(self.release / "payload-verified.json", [{"path": item["path"], "sha256": item["sha256"]} for item in overlay])
        self.write(self.release / "initial-wifi-proof.json", {"source_official_sha256": self.lock["initial_image"]["sha256"],
            "profile_id": self.unit["profile_id"], "sha256": images[0]["sha256"], "size": images[0]["size"],
            "bootstrap_manifest": [{"path": name, "sha256": self.sha(data)} for name, data in self.bootstrap_data.items()]})
        proof = {"sysupgrade_sha256": images[1]["sha256"], "sysupgrade_size": images[1]["size"],
                 "keep_d_retains_bootstrap": True, "markers_absent": True, "keep_d_sha256": self.sha(b"keep"),
                 "files": [{"path": name, "sha256": self.sha(data), "size": len(data), "mode": format(self.bootstrap_modes[name], "04o"),
                            "uid": 0, "gid": 0, "type": "regular"} for name, data in self.bootstrap_data.items()]}
        self.write(self.release / "final-wifi-proof.json", proof)
        self.write(self.release / "firmware-metadata.json", {})
        self.write(self.release / "packages.manifest", "runtime - 1\n")
        self.write(self.release / "release.json", {**{key: self.lock[key] for key in ("release", "target", "profile")},
            "bootloader": "xiaomi-stock", "personalized_private_image": True, **self.profile, "images": images,
            "overlay_sha256": self.sha((self.release / "overlay-manifest.json").read_bytes()),
            "final_payload_proof_sha256": self.sha((self.release / "final-wifi-proof.json").read_bytes())})

    def test_self_consistent_old_release_missing_hook_is_rejected(self):
        self.release_proofs(include_hook=False)
        with self.assertRaisesRegex(StationError, "CURRENT_RUNTIME_OVERLAY_REQUIRED"):
            factory.verify_release(self.release, self.unit, self.cache)
        self.build.validate_sysupgrade_archive.assert_not_called()

    def test_current_packed_hook_and_runtime_are_accepted(self):
        self.release_proofs()
        result = factory.verify_release(self.release, self.unit, self.cache)
        self.assertEqual(result["profile_id"], self.unit["profile_id"])
        self.build.validate_sysupgrade_archive.assert_called_once()

    def test_hook_without_execute_permission_and_missing_required_runtime_are_rejected(self):
        self.release_proofs(hook_mode="0644")
        with self.assertRaisesRegex(StationError, "WAN_DHCP_HOOK_EXECUTABLE_REQUIRED"):
            factory.verify_release(self.release, self.unit, self.cache)
        self.release_proofs(include_runtime=False)
        with self.assertRaisesRegex(StationError, "CURRENT_RUNTIME_OVERLAY_REQUIRED"):
            factory.verify_release(self.release, self.unit, self.cache)

    def test_each_current_entrypoint_must_exist_in_consistent_cached_release(self):
        for name in self.build.REQUIRED_EXECUTABLES:
            with self.subTest(missing=name):
                self.release_proofs(omit={name})
                with self.assertRaisesRegex(StationError, "CURRENT_RUNTIME_OVERLAY_REQUIRED"):
                    factory.verify_release(self.release, self.unit, self.cache)
        self.build.validate_sysupgrade_archive.assert_not_called()

    def test_each_current_entrypoint_requires_exact_executable_mode(self):
        for name in self.build.REQUIRED_EXECUTABLES:
            for mode in ("0644", "0700", "0777", "invalid", None):
                with self.subTest(entrypoint=name, mode=mode):
                    self.release_proofs(modes={name: mode})
                    code = "WAN_DHCP_HOOK_EXECUTABLE_REQUIRED" if name == HOOK else "CURRENT_RUNTIME_EXECUTABLE_REQUIRED"
                    with self.assertRaisesRegex(StationError, code):
                        factory.verify_release(self.release, self.unit, self.cache)
        self.build.validate_sysupgrade_archive.assert_not_called()


if __name__ == "__main__":
    unittest.main()
