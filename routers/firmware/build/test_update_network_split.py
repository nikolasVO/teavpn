"""Offline update validation and detached transaction rollback regressions."""
import hashlib
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import update_network_split as update


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.bundle = self.root / "bundle"
        self.files = []
        for name in update.MODULES:
            source = self.root / name
            source.write_text("# synthetic module\n")
            self.files.append(("/usr/lib/teavpn/" + name, source))
        hook = self.root / "dhcp-hook"
        hook.write_text("#!/bin/sh\n# synthetic DHCP recovery hook\n")
        self.files.append((update.DHCP_RECHECK_HOOK, hook))
        service = self.root / "teavpn-service"
        service.write_text("#!/bin/sh\n# synthetic supervised VPN service\n")
        self.files.append((update.VPN_SERVICE, service))
        for index, target in enumerate(target for target in update.RUNTIME_SUPPORT
                                       if target not in (update.DHCP_RECHECK_HOOK, update.VPN_SERVICE)):
            source = self.root / ("runtime-support-" + str(index))
            if target == update.OTA_PUBLIC_KEY:
                source.write_bytes(b"untrusted comment: fixture public key\n" + base64.b64encode(b"Ed" + b"fixture1" + b"P" * 32) + b"\n")
            else:
                source.write_text("#!/bin/sh\n# synthetic owned hook\n" if target in update.EXECUTABLES else "/etc/teavpn/devices.json\n")
            self.files.append((target, source))
        for target, name in (("/www/teavpn/index.html", "index.html"), ("/www/teavpn/assets/index-fixture.js", "index-fixture.js")):
            source = self.root / name
            source.write_text('<script src="./assets/index-fixture.js"></script>' if name == "index.html" else "synthetic fixture")
            self.files.append((target, source))
        with patch.object(update, "source_files", return_value=self.files):
            update.prepare(self.bundle)

    def test_preparation_is_offline_and_files_private(self):
        files = update.load_bundle(self.bundle)
        self.assertEqual(len(files), len(update.MODULES) + len(update.RUNTIME_SUPPORT) + 2)
        self.assertEqual(next(r for r in files if r["target"] == update.DHCP_RECHECK_HOOK)["mode"], 0o755)
        self.assertEqual(next(r for r in files if r["target"] == update.VPN_SERVICE)["mode"], 0o755)
        self.assertEqual(next(r for r in files if r["target"] == update.DEVICE_HOOK)["mode"], 0o755)
        self.assertEqual(next(r for r in files if r["target"] == update.RETAIN_LIST)["mode"], 0o644)
        for path in self.bundle.iterdir():
            self.assertFalse(path.stat().st_mode & 0o077)
        with patch.object(update, "connect") as connect, patch.object(update, "direct_network") as route:
            self.assertEqual(update.main(["--bundle", str(self.bundle)]), 0)
            connect.assert_not_called()
            route.assert_not_called()

    def test_tampered_payload_and_traversal_targets_rejected(self):
        path = self.bundle / "payload-0"
        original = path.read_bytes()
        path.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "сумма"):
            update.load_bundle(self.bundle)
        path.write_bytes(original)
        manifest = self.bundle / "manifest.json"
        value = json.loads(manifest.read_text())
        value["files"][0]["target"] = "/etc/shadow"
        manifest.write_text(json.dumps(value))
        with self.assertRaises(ValueError):
            update.load_bundle(self.bundle)

    def test_native_payload_requires_matching_manifest_and_target_abi(self):
        path = self.bundle / "manifest.json"
        manifest = json.loads(path.read_text())
        for target, name, data, mode in (
                (update.NATIVE_BINARY, "payload-60", b"not an ARM64 executable", 0o755),
                (update.NATIVE_MANIFEST, "payload-61", b"{}", 0o644)):
            (self.bundle / name).write_bytes(data)
            manifest["files"].append({"target": target, "file": name,
                "sha256": hashlib.sha256(data).hexdigest(), "mode": mode})
            path.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                update.load_bundle(self.bundle)

    def test_symlinks_and_missing_module_rejected(self):
        path = self.bundle / "payload-0"
        path.unlink()
        path.symlink_to(self.files[0][1])
        with self.assertRaises(ValueError):
            update.load_bundle(self.bundle)
        path.unlink()
        path.write_bytes(self.files[0][1].read_bytes())
        manifest = self.bundle / "manifest.json"
        value = json.loads(manifest.read_text())
        value["files"] = value["files"][1:]
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "не все"):
            update.load_bundle(self.bundle)

    def test_index_asset_reference_must_be_in_bundle(self):
        record = next(r for r in update.load_bundle(self.bundle) if r["target"] == "/www/teavpn/index.html")
        path = self.bundle / record["file"]
        path.write_text('<script src="./assets/index-missing.js"></script>')
        manifest = self.bundle / "manifest.json"
        value = json.loads(manifest.read_text())
        next(r for r in value["files"] if r["target"] == "/www/teavpn/index.html")["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "отсутствующий файл"):
            update.load_bundle(self.bundle)

    def test_old_bundle_missing_dhcp_recovery_or_nonexecutable_hook_is_rejected(self):
        manifest = self.bundle / "manifest.json"
        value = json.loads(manifest.read_text())
        hook = next(r for r in value["files"] if r["target"] == update.DHCP_RECHECK_HOOK)
        hook["mode"] = 0o644
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "путь"):
            update.load_bundle(self.bundle)
        value["files"].remove(hook)
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "восстановление DHCP"):
            update.load_bundle(self.bundle)

    def test_bundle_without_supervised_vpn_service_is_rejected(self):
        manifest = self.bundle / "manifest.json"
        value = json.loads(manifest.read_text())
        value["files"] = [r for r in value["files"] if r["target"] != update.VPN_SERVICE]
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "службу VPN"):
            update.load_bundle(self.bundle)

    def test_bundle_without_device_rule_restore_hook_is_rejected(self):
        manifest = self.bundle / "manifest.json"
        value = json.loads(manifest.read_text())
        value["files"] = [r for r in value["files"] if r["target"] != update.DEVICE_HOOK]
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "правил устройств"):
            update.load_bundle(self.bundle)

    def test_ota_dispatcher_cannot_travel_without_recovery_supervisor_or_public_key(self):
        manifest = self.bundle / "manifest.json"
        original = json.loads(manifest.read_text())
        for required in (update.OTA_UPDATER, update.OTA_LAUNCH, update.OTA_SERVICE, update.OTA_PUBLIC_KEY):
            with self.subTest(required=required):
                value = {**original, "files": [record for record in original["files"] if record["target"] != required]}
                manifest.write_text(json.dumps(value))
                with self.assertRaises(ValueError):
                    update.load_bundle(self.bundle)
        manifest.write_text(json.dumps(original))
        for target in (update.OTA_UPDATER, update.OTA_LAUNCH, update.OTA_SERVICE):
            self.assertEqual(next(record for record in update.load_bundle(self.bundle) if record["target"] == target)["mode"], 0o755)
        self.assertLessEqual(len(original["files"]), 64)

    def test_private_or_invalid_ota_signing_key_cannot_enter_local_update(self):
        manifest = self.bundle / "manifest.json"
        value = json.loads(manifest.read_text())
        key = next(record for record in value["files"] if record["target"] == update.OTA_PUBLIC_KEY)
        raw = b"-----BEGIN PRIVATE KEY-----\nprivate fixture must never deploy"
        (self.bundle / key["file"]).write_bytes(raw)
        key["sha256"] = hashlib.sha256(raw).hexdigest()
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "публичный ключ OTA"):
            update.load_bundle(self.bundle)

    def test_vpn_route_rejected_before_credentials(self):
        result = subprocess.CompletedProcess([], 0, "interface: utun225\nflags: <UP,GATEWAY>\n", "")
        with patch.object(update.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(ValueError, "прямой локальный маршрут"):
                update.direct_network("192.168.32.1")


class RemoteTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.job = self.root / "job"
        self.job.mkdir()
        self.target = self.root / "api.py"
        self.target.write_bytes(b"# old\n")
        self.payload = b"# updated\n"
        (self.job / "payload-0").write_bytes(self.payload)
        self.plan = {"files": [{"target": str(self.target), "file": "payload-0", "sha256": hashlib.sha256(self.payload).hexdigest()}], "protected": {}}
        import base64
        self.backup = {str(self.target): {"data": base64.b64encode(self.target.read_bytes()).decode(), "mode": 0o640}}
        self.save()

    def save(self):
        (self.job / "plan.json").write_text(json.dumps(self.plan))
        (self.job / "backup.json").write_text(json.dumps(self.backup))

    def run_transaction(self, runner):
        # No real service, network or radio commands may run from these tests.
        with patch("subprocess.run", side_effect=runner), patch("time.sleep"):
            update.transaction(str(self.job))
        return json.loads((self.job / "result.json").read_text())

    def test_disconnect_independent_success_does_not_claim_internet_verification(self):
        calls = []
        result = self.run_transaction(lambda args, **kwargs: calls.append(args))
        self.assertTrue(result["installed"])
        self.assertFalse(result["internet_verified"])
        self.assertFalse(result["vpn_verified"])
        self.assertEqual(self.target.read_bytes(), self.payload)
        self.assertLess(calls.index(["/usr/bin/python3", "/usr/lib/teavpn/engine.py", "--firewall"]), calls.index(["/sbin/wifi", "reload"]))

    def test_reload_failure_restores_original_config_and_code(self):
        calls = []
        def runner(args, **kwargs):
            calls.append(args)
            if args == ["/sbin/wifi", "reload"] and kwargs.get("check"):
                raise subprocess.CalledProcessError(1, args)
        result = self.run_transaction(runner)
        self.assertFalse(result["installed"])
        self.assertTrue(result["rollback_completed"])
        self.assertEqual(self.target.read_bytes(), b"# old\n")
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o640)
        self.assertEqual(calls[-1], ["/etc/init.d/teavpn", "restart"])

    def test_recovery_hook_is_executable_and_removed_if_transaction_rolls_back(self):
        hook = self.root / "95-teavpn-dhcp-recheck"
        self.backup[str(hook)] = None
        self.plan["files"].append({"target": str(hook), "file": "payload-0",
                                   "sha256": hashlib.sha256(self.payload).hexdigest(), "mode": 0o755})
        self.save()
        self.assertTrue(self.run_transaction(lambda args, **kwargs: None)["installed"])
        self.assertEqual(hook.stat().st_mode & 0o777, 0o755)
        hook.unlink()
        def fail_reload(args, **kwargs):
            if args == ["/sbin/wifi", "reload"] and kwargs.get("check"):
                raise subprocess.CalledProcessError(1, args)
        result = self.run_transaction(fail_reload)
        self.assertFalse(result["installed"])
        self.assertTrue(result["rollback_completed"])
        self.assertFalse(hook.exists())

    def test_staged_tampering_never_stops_services(self):
        (self.job / "payload-0").write_bytes(b"tampered")
        calls = []
        result = self.run_transaction(lambda args, **kwargs: calls.append(args))
        self.assertFalse(result["installed"])
        self.assertEqual(calls, [])
        self.assertEqual(self.target.read_bytes(), b"# old\n")

    def test_identity_change_causes_rollback(self):
        protected = self.root / "device.json"
        protected.write_text("synthetic-original")
        self.plan["protected"][str(protected)] = "0" * 64
        self.save()
        result = self.run_transaction(lambda args, **kwargs: None)
        self.assertFalse(result["installed"])
        self.assertTrue(result["rollback_completed"])

    def test_failed_service_restore_does_not_claim_successful_rollback(self):
        def runner(args, **kwargs):
            if args == ["/sbin/wifi", "reload"] and kwargs.get("check"):
                raise subprocess.CalledProcessError(1, args)
            return subprocess.CompletedProcess(args, 1 if args == ["/etc/init.d/teavpn", "restart"] else 0)
        result = self.run_transaction(runner)
        self.assertFalse(result["installed"])
        self.assertFalse(result["rollback_completed"])
        self.assertEqual(self.target.read_bytes(), b"# old\n")


if __name__ == "__main__":
    unittest.main()
