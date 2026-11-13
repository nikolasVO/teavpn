"""OTA verifies untrusted input and survives interruption at every WAL boundary.

These tests use real temporary files, atomic renames and fsync. PowerLoss skips
normal exception recovery so the next call represents a fresh boot. They test
application file replacement, not NAND/firmware power-loss recovery guarantees.
"""
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "package/files/usr/libexec/teavpn-ota/updater.py"
spec = importlib.util.spec_from_file_location("teavpn_stable_ota", SOURCE)
ota = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ota)
REAL_FETCH = ota.fetch
REAL_LOCAL_HEALTH = ota.local_health


class PowerLoss(BaseException):
    pass


class RuntimeOTATests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.object(ota, "ROOT", self.root))
        self.stack.enter_context(patch.object(ota.time, "time", return_value=1800000000))
        self.stack.enter_context(patch.object(ota.shutil, "disk_usage", return_value=type("Disk", (), {"free": 128 * 1024 * 1024})()))
        self.run = self.stack.enter_context(patch.object(ota, "run", side_effect=self.command))
        self.health = self.stack.enter_context(patch.object(ota, "local_health", return_value=True))
        self.fetch = self.stack.enter_context(patch.object(ota, "fetch", side_effect=self.cloud))
        self.write("etc/board.json", json.dumps({"model": {"id": "xiaomi,mi-router-ax3000t"}}).encode())
        self.write("etc/openwrt_release", b"DISTRIB_RELEASE='25.12.6'\n")
        self.write("proc/meminfo", b"MemAvailable: 48000 kB\n")
        self.write("etc/teavpn/ota-keys/test.pub", b"untrusted comment: fixture\nfixturepublic\n")
        self.write("etc/teavpn/defaults.json", b'{"website_url":"https://vpntea.store"}')
        self.write("etc/teavpn/fleet.json", b'{"agent_token":"test_private_agent_credential"}', 0o600)
        os.chmod(self.root / "etc/teavpn", 0o700)
        self.old = {"usr/lib/teavpn/core.py": (b"GENERATION = 'old'\n", 0o644),
                    "usr/lib/teavpn/api.py": (b"GENERATION = 'old-api'\n", 0o755)}
        self.new = {"usr/lib/teavpn/core.py": (b"GENERATION = 'new'\n", 0o755),
                    "usr/lib/teavpn/api.py": (b"GENERATION = 'new-api'\n", 0o644),
                    "www/teavpn/new.js": (b"console.log('new');\n", 0o644)}
        for path, (raw, mode) in self.old.items():
            self.write(path, raw, mode)
        self.protected = {"etc/config/network": b"PPPoE private fixture\n", "etc/config/wireless": b"private Wifi fixture\n",
                          "etc/teavpn/settings.json": b'{"enabled":true}', "etc/teavpn/device.json": b"private pairing fixture"}
        for path, raw in self.protected.items():
            self.write(path, raw, 0o600)
        self.manifest = self.make_manifest()

    def write(self, path, raw, mode=0o644):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        target.chmod(mode)

    def make_manifest(self, release_id="release_2", sequence=2):
        files = [{"path": path, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "mode": mode}
                 for path, (raw, mode) in self.new.items()]
        return {"format": 1, "kind": "teavpn-runtime", "release_id": release_id, "sequence": sequence,
                "version": "0.2.0", "board": "xiaomi,mi-router-ax3000t", "openwrt": "25.12.6",
                "created_at": 1799999900, "expires_at": 1800003600, "min_updater": 1,
                "key_id": "test", "files": files, "total_bytes": sum(item["size"] for item in files)}

    def command(self, argv, timeout=10):
        self.assertNotIn("sysupgrade", " ".join(argv))
        self.assertNotIn("teavpn-xray", " ".join(argv))
        self.assertNotIn("network", argv)
        self.assertNotIn("wifi", argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    def cloud(self, path, maximum, sink=None):
        if path == self.manifest["release_id"] + "/manifest":
            return json.dumps({"manifest": base64.b64encode(json.dumps(self.manifest).encode()).decode(),
                               "signature": base64.b64encode(b"test detached signature").decode()}).encode()
        index = int(path.rsplit("/", 1)[1])
        raw = self.new[self.manifest["files"][index]["path"]][0]
        if sink:
            sink.write(raw)
            return b""
        return raw

    def assert_generation(self, generation):
        expected = self.old if generation == "old" else self.new
        for path, (raw, mode) in expected.items():
            target = self.root / path
            self.assertEqual(target.read_bytes(), raw, path)
            self.assertEqual(target.stat().st_mode & 0o777, mode, path)
        if generation == "old":
            self.assertFalse((self.root / "www/teavpn/new.js").exists())
        for path, raw in self.protected.items():
            self.assertEqual((self.root / path).read_bytes(), raw, path)
            self.assertEqual((self.root / path).stat().st_mode & 0o777, 0o600)

    def test_verified_install_commits_and_preserves_credentials_and_network(self):
        result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["state"], "healthy")
        self.assertEqual(result["installed_sequence"], 2)
        self.assert_generation("new")
        self.assertFalse((ota.data_dir() / "maintenance").exists())
        self.assertEqual(ota.data_dir().stat().st_mode & 0o777, 0o700)
        self.assertTrue(all(path.stat().st_mode & 0o077 == 0 for path in ota.data_dir().rglob("*") if path.is_file()))
        self.fetch.reset_mock()
        self.assertEqual(ota.install("release_2", "campaign_2")["state"], "healthy")
        self.fetch.assert_not_called()

    def test_all_install_durable_boundaries_are_old_or_committed_new_after_boot(self):
        labels = []
        with patch.object(ota, "boundary", side_effect=labels.append):
            ota.install("release_2", "campaign_2")
        for required in ("transaction-installing:durable", "install-0:durable", "install-1:durable",
                         "install-2:durable", "transaction-awaiting-health:durable", "transaction-healthy:durable",
                         "installed-sequence:durable", "state-healthy:durable"):
            self.assertIn(required, labels)
        for crash_index, label in enumerate(labels):
            with self.subTest(boundary=label, index=crash_index):
                self.reset_runtime()
                count = -1
                def crash(_):
                    nonlocal count
                    count += 1
                    if count == crash_index:
                        raise PowerLoss()
                with patch.object(ota, "boundary", side_effect=crash):
                    with self.assertRaises(PowerLoss):
                        ota.install("release_2", "campaign_2")
                transaction = ota.read_json(ota.data_dir() / "transaction.json", {})
                committed = transaction.get("phase") == "healthy"
                ota.recover()
                ota.recover()
                self.assert_generation("new" if committed else "old")
                self.assertFalse((ota.data_dir() / "maintenance").exists())
                self.assertFalse((ota.data_dir() / "recovery-blocked").exists())
                if committed:
                    self.assertEqual(ota.status()["state"], "healthy")
                    self.assertEqual(ota.read_json(ota.data_dir() / "installed.json")["sequence"], 2)

    def reset_runtime(self):
        import shutil
        shutil.rmtree(self.root / "etc/teavpn/ota", ignore_errors=True)
        for path, (raw, mode) in self.old.items():
            self.write(path, raw, mode)
        (self.root / "www/teavpn/new.js").unlink(missing_ok=True)
        self.fetch.side_effect = self.cloud
        self.health.return_value = True

    def stage_interrupted_apply(self):
        def cut(label):
            if label == "install-1:durable":
                raise PowerLoss()
        with patch.object(ota, "boundary", side_effect=cut):
            with self.assertRaises(PowerLoss):
                ota.install("release_2", "campaign_2")

    def test_recovery_itself_is_idempotent_at_every_durable_boundary(self):
        self.stage_interrupted_apply()
        labels = []
        with patch.object(ota, "boundary", side_effect=labels.append):
            ota.recover()
        for crash_index, label in enumerate(labels):
            with self.subTest(boundary=label):
                self.reset_runtime()
                self.stage_interrupted_apply()
                count = -1
                def crash(_):
                    nonlocal count
                    count += 1
                    if count == crash_index:
                        raise PowerLoss()
                with patch.object(ota, "boundary", side_effect=crash):
                    with self.assertRaises(PowerLoss):
                        ota.recover()
                ota.recover()
                self.assert_generation("old")
                self.assertEqual(ota.status()["state"], "rolled_back")

    def test_failed_health_rolls_back_once_and_suppresses_reinstall(self):
        self.health.return_value = False
        result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["state"], "rolled_back")
        self.assertEqual(result["error_code"], "OTA_LOCAL_HEALTH_FAILED")
        self.assert_generation("old")
        self.assertFalse((ota.data_dir() / "installed.json").exists())
        self.fetch.reset_mock()
        ota.install("release_2", "campaign_3")
        self.fetch.assert_not_called()

    def test_partial_download_retries_only_incomplete_file_and_never_applies(self):
        def partial(path, maximum, sink=None):
            if path.endswith("/files/1"):
                sink.write(b"short")
                return b""
            return self.cloud(path, maximum, sink)
        self.fetch.side_effect = partial
        result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["state"], "deferred")
        self.assertEqual(result["error_code"], "OTA_DOWNLOAD_INCOMPLETE")
        self.assertTrue((ota.data_dir() / "payload/0").exists())
        self.assertFalse((ota.data_dir() / "payload/1").exists())
        self.assert_generation("old")
        self.run.reset_mock()
        self.fetch.reset_mock()
        ota.install("release_2", "campaign_2")
        self.fetch.assert_not_called()
        with patch.object(ota.time, "time", return_value=1800000061):
            self.fetch.side_effect = self.cloud
            self.assertEqual(ota.install("release_2", "campaign_2")["state"], "healthy")
        self.assertFalse(any(call.args[0].endswith("/files/0") for call in self.fetch.call_args_list))
        self.assert_generation("new")

    def test_connectivity_retry_backoff_is_bounded_and_resumes_after_long_outage(self):
        self.fetch.side_effect = ota.OTAError("OTA_DOWNLOAD_UNAVAILABLE", True)
        now = 1800000000
        for attempt in range(1, 10):
            with patch.object(ota.time, "time", return_value=now):
                result = ota.install("release_2", "campaign_2")
                ota.recover()
            self.assertEqual(result["attempts"], attempt)
            self.assertEqual(result["state"], "deferred")
            self.assertLessEqual(result["next_attempt_at"] - now, 3600)
            now = result["next_attempt_at"] + 1
        self.assertFalse((ota.data_dir() / "rejected.json").exists())
        # Same signed release remains within its validity period after WAN returns.
        self.manifest["expires_at"] = now + 3600
        self.fetch.side_effect = self.cloud
        with patch.object(ota.time, "time", return_value=now):
            self.assertEqual(ota.install("release_2", "campaign_2")["state"], "healthy")
        self.assert_generation("new")

    def test_hash_mismatch_never_pauses_or_executes_payload(self):
        original = self.new["usr/lib/teavpn/core.py"][0]
        self.new["usr/lib/teavpn/core.py"] = (b"!" * len(original), 0o755)
        result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["error_code"], "OTA_FILE_HASH_INVALID")
        self.assertEqual(result["state"], "failed")
        self.assert_generation("old")
        self.assertFalse(any("/etc/init.d/" in call.args[0][0] for call in self.run.call_args_list))

    def test_signature_rejected_before_download_or_service_changes(self):
        self.run.side_effect = lambda argv, timeout=10: subprocess.CompletedProcess(argv, 1, b"", b"")
        result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["error_code"], "OTA_SIGNATURE_INVALID")
        self.assertEqual(len(self.fetch.call_args_list), 1)
        self.assert_generation("old")

    def test_unknown_key_rejected_without_invoking_verifier(self):
        self.manifest["key_id"] = "other"
        self.assertEqual(ota.install("release_2", "campaign_2")["error_code"], "OTA_SIGNING_KEY_UNKNOWN")
        self.run.assert_not_called()

    def test_release_path_allowlist_excludes_traversal_config_and_recovery(self):
        for path in ("/etc/passwd", "etc/config/network", "usr/libexec/teavpn-ota/updater.py", "etc/init.d/teavpn-ota",
                     "usr/lib/teavpn/bootstrap.sh", "usr/lib/teavpn/../../sbin/reboot", "www/cgi-bin/teavpn",
                     "www/teavpn/.hidden.js", "www/teavpn/../cgi-bin/a.js", "www/teavpn/evil.sh", "www/teavpn/x\\y.js"):
            with self.subTest(path=path):
                self.assertFalse(ota.validate_path(path))
        for path in ("usr/lib/teavpn/core.py", "www/teavpn/assets/app.js", "www/teavpn-portal/index.html"):
            self.assertTrue(ota.validate_path(path))

    def test_invalid_manifest_variants_are_not_applied(self):
        mutations = (("board", "wrong-board"), ("openwrt", "99.1"), ("expires_at", 1799999999),
                     ("created_at", 1800003601), ("sequence", True), ("min_updater", 2), ("total_bytes", 99999999))
        for field, value in mutations:
            with self.subTest(field=field):
                self.reset_runtime()
                self.manifest = self.make_manifest()
                self.manifest[field] = value
                result = ota.install("release_2", "campaign_2")
                self.assertEqual(result["state"], "failed")
                self.assert_generation("old")

    def test_expired_or_older_sequence_cannot_replace_committed_release(self):
        ota.prepare()
        ota.atomic_json(ota.data_dir() / "installed.json", {"sequence": 3, "release_id": "current"})
        self.assertEqual(ota.install("release_2", "campaign_2")["error_code"], "OTA_ROLLBACK_REJECTED")
        self.assert_generation("old")

    def test_native_binary_and_metadata_must_be_paired(self):
        self.manifest["files"][0]["path"] = "usr/sbin/teavpnd"
        with self.assertRaisesRegex(ota.OTAError, "OTA_MANIFEST_INVALID"):
            ota.validate_manifest(json.dumps(self.manifest).encode(), "release_2")

    def test_ucode_preflight_uses_complete_named_candidate_modules(self):
        self.write("usr/lib/teavpn/controller.uc", b"#!/usr/bin/ucode -S\nimport { value } from './state.uc';\nprint(value);\n")
        self.write("usr/lib/teavpn/state.uc", b"export const value = 'old';\n")
        self.new = {"usr/lib/teavpn/state.uc": (b"export const value = 'new';\n", 0o644)}
        self.manifest = self.make_manifest()
        compiled = []
        def command(argv, timeout=10):
            if argv[0].endswith("/ucode"):
                path = Path(argv[-1])
                self.assertEqual(argv[1:4], ["-c", "-o", "/dev/null"])
                self.assertEqual(path.parent, ota.data_dir() / "check")
                self.assertEqual((path.parent / "state.uc").read_bytes(), b"export const value = 'new';\n")
                self.assertTrue((path.parent / "controller.uc").exists())
                self.assertEqual((path.parent / "controller.uc").read_bytes(),
                                 b"\nimport { value } from './state.uc';\nprint(value);\n")
                compiled.append(path.name)
            return self.command(argv, timeout)
        self.run.side_effect = command
        self.assertEqual(ota.install("release_2", "campaign_2")["state"], "healthy")
        self.assertEqual(compiled, ["_verify.uc"])
        wrapper = (ota.data_dir() / "check/_verify.uc").read_text()
        self.assertIn("from './controller.uc'", wrapper)
        self.assertIn("from './state.uc'", wrapper)
        self.assertTrue((self.root / "usr/lib/teavpn/controller.uc").read_bytes().startswith(b"#!"))

    def test_ucode_preflight_does_not_reuse_removed_candidate_module(self):
        self.write("etc/teavpn/ota/check/state.uc", b"export const value = 'stale';\n", 0o600)
        self.new = {"usr/lib/teavpn/controller.uc": (b"import { value } from './state.uc';\n", 0o644)}
        self.manifest = self.make_manifest()
        def command(argv, timeout=10):
            if argv[0].endswith("/ucode"):
                self.assertFalse((Path(argv[-1]).parent / "state.uc").exists())
                return subprocess.CompletedProcess(argv, 1, b"", b"")
            return self.command(argv, timeout)
        self.run.side_effect = command
        self.assertEqual(ota.install("release_2", "campaign_2")["error_code"], "OTA_UCODE_INVALID")
        self.assertFalse((self.root / "usr/lib/teavpn/controller.uc").exists())

    def test_malformed_native_metadata_is_terminal_and_never_executed(self):
        binary = bytearray(64)
        binary[:6], binary[18:20] = b"\x7fELF\x02\x01", b"\xb7\x00"
        for metadata in ([], None, {"platform": []}, {"platform": None}):
            with self.subTest(metadata=metadata):
                self.reset_runtime()
                self.new = {"usr/sbin/teavpnd": (bytes(binary), 0o755),
                            "usr/share/teavpn/native.json": (json.dumps(metadata).encode(), 0o644)}
                self.manifest = self.make_manifest()
                result = ota.install("release_2", "campaign_2")
                self.assertEqual(result["state"], "failed")
                self.assertEqual(result["error_code"], "OTA_NATIVE_INVALID")
                self.assertFalse((self.root / "usr/sbin/teavpnd").exists())

    def test_insufficient_memory_defers_without_touching_runtime(self):
        self.write("proc/meminfo", b"MemAvailable: 5000 kB\n")
        result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["state"], "deferred")
        self.assertEqual(result["error_code"], "OTA_MEMORY_LOW")
        self.assert_generation("old")

    def test_insufficient_overlay_space_defers_without_touching_runtime(self):
        with patch.object(ota.shutil, "disk_usage", return_value=type("Disk", (), {"free": 100})()):
            result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["state"], "deferred")
        self.assertEqual(result["error_code"], "OTA_STORAGE_LOW")
        self.assert_generation("old")

    def test_public_status_never_exports_private_fields(self):
        ota.prepare()
        ota.atomic_json(ota.data_dir() / "state.json", {"release_id": "release_2", "state": "deferred",
                        "agent_token": "secret", "password": "secret", "manifest": "private", "attempts": 1})
        self.assertEqual(ota.status(), {"release_id": "release_2", "state": "deferred", "attempts": 1})

    def test_fetch_is_fixed_https_direct_without_redirects_and_size_bounded(self):
        class Response:
            status = 200
            headers = {}
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def read(self, maximum):
                return b"1234"
        class Opener:
            requests = []
            def open(self, request, timeout):
                self.requests.append((request, timeout))
                return Response()
        opener = Opener()
        with patch.object(ota.urllib.request, "build_opener", return_value=opener) as build:
            with self.assertRaisesRegex(ota.OTAError, "OTA_DOWNLOAD_TOO_LARGE"):
                REAL_FETCH("release_2/files/0", 3)
        request, timeout = opener.requests[0]
        self.assertEqual(request.full_url, "https://vpntea.store/api/router/fleet/v1/agent/ota/releases/release_2/files/0")
        self.assertEqual(request.get_header("Authorization"), "Bearer test_private_agent_credential")
        self.assertEqual(timeout, 20)
        self.assertEqual(build.call_args.args[0].proxies, {})
        self.assertIsInstance(build.call_args.args[1], ota.NoRedirect)
        self.assertIsNone(build.call_args.args[1].redirect_request(None, None, 302, "", {}, "https://evil.invalid/"))

    def test_payload_destination_symlink_cannot_escape_root(self):
        target = self.root / "usr/lib/teavpn/core.py"
        target.unlink()
        target.symlink_to(self.root / "etc/config/network")
        result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["error_code"], "OTA_UNSAFE_PATH")
        self.assertEqual((self.root / "etc/config/network").read_bytes(), self.protected["etc/config/network"])
        self.assertFalse((ota.data_dir() / "transaction.json").exists())

    def test_pre_wal_failure_can_resume_unchanged_runtime_through_init_guard(self):
        target = self.root / "usr/lib/teavpn/core.py"
        target.unlink()
        target.symlink_to(self.root / "etc/config/network")
        starts = []
        def command(argv, timeout=10):
            if argv[0].endswith("/etc/init.d/teavpn") and argv[-1] == "start":
                self.assertFalse((ota.data_dir() / "maintenance").exists())
                ota.recover()
                starts.append(True)
            return self.command(argv, timeout)
        self.run.side_effect = command
        result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["state"], "failed")
        self.assertEqual(starts, [True])
        self.assertFalse((ota.data_dir() / "maintenance").exists())

    def test_wal_rename_succeeded_but_fsync_error_still_rolls_back_safely(self):
        original = ota.atomic_json
        def fail_after_wal(path, value, label="journal"):
            original(path, value, label)
            if label == "transaction-installing":
                raise OSError("simulated directory fsync failure")
        with patch.object(ota, "atomic_json", side_effect=fail_after_wal):
            result = ota.install("release_2", "campaign_2")
        self.assertEqual(result["state"], "rolled_back")
        self.assert_generation("old")

    def test_corrupt_recovery_backup_blocks_control_plane_instead_of_partial_restore(self):
        self.stage_interrupted_apply()
        self.write("etc/teavpn/ota/backup/1", b"corrupted", 0o600)
        before = (self.root / "usr/lib/teavpn/core.py").read_bytes()
        with self.assertRaisesRegex(ota.OTAError, "OTA_RECOVERY_REQUIRED"):
            ota.recover()
        self.assertTrue((ota.data_dir() / "recovery-blocked").exists())
        self.assertEqual((self.root / "usr/lib/teavpn/core.py").read_bytes(), before)

    def test_service_start_recovery_during_health_does_not_deadlock_or_rollback(self):
        def health():
            result = ota.recover()
            self.assertEqual(result["state"], "awaiting_health")
            self.assert_generation("new")
            return True
        self.health.side_effect = health
        self.assertEqual(ota.install("release_2", "campaign_2")["state"], "healthy")

    def test_service_start_is_blocked_during_partial_apply(self):
        ota.prepare()
        ota.atomic_json(ota.data_dir() / "transaction.json", {"phase": "installing"})
        with ota.lock(ota.data_dir() / "updater.lock"):
            with self.assertRaisesRegex(ota.OTAError, "OTA_BUSY"):
                ota.recover()

    def test_no_cloud_or_vpn_subscription_dependency_for_boot_recovery(self):
        self.stage_interrupted_apply()
        self.fetch.side_effect = AssertionError("Boot must not contact server")
        ota.recover()
        self.assert_generation("old")
        self.assertEqual(ota.status()["state"], "rolled_back")

    def test_recovery_reclaims_only_own_interrupted_temporary_files(self):
        self.stage_interrupted_apply()
        self.write("usr/lib/teavpn/.teavpn-ota-orphan", b"partially written", 0o600)
        self.write("etc/teavpn/ota/.teavpn-ota-orphan", b"partial state", 0o600)
        self.write("etc/teavpn/ota/payload/1.part", b"incomplete download", 0o600)
        self.write("usr/lib/teavpn/.other-tool-temp", b"leave alone", 0o600)
        ota.recover()
        self.assertFalse((self.root / "usr/lib/teavpn/.teavpn-ota-orphan").exists())
        self.assertFalse((ota.data_dir() / ".teavpn-ota-orphan").exists())
        self.assertFalse((ota.data_dir() / "payload/1.part").exists())
        self.assertTrue((self.root / "usr/lib/teavpn/.other-tool-temp").exists())
        self.assertTrue((ota.data_dir() / "payload/0").exists())
        self.assert_generation("old")

    def test_local_health_accepts_responsive_controller_with_wan_offline_and_no_subscription(self):
        self.write("tmp/teavpn/public-status.json", b'{"data":{"router":{"wanConnected":false}}}', 0o600)
        os.utime(self.root / "tmp/teavpn/public-status.json", (1800000000, 1800000000))
        self.run.side_effect = lambda argv, timeout=10: subprocess.CompletedProcess(argv, 0, b"teavpn\n", b"")
        with patch.object(ota.time, "sleep"):
            self.assertTrue(REAL_LOCAL_HEALTH(timeout=1))
        self.assertEqual(self.run.call_count, 3)
        self.assertEqual(Path(self.run.call_args.args[0][0]), self.root / "bin/ubus")
        self.fetch.assert_not_called()

    def test_recover_cli_success_exits_zero_after_rollback_for_init_scripts(self):
        with (patch.object(ota.sys, "argv", ["updater.py", "recover"]),
              patch.object(ota.os, "geteuid", return_value=0),
              patch.object(ota, "recover", return_value={"state": "rolled_back"}),
              patch("builtins.print")):
            self.assertEqual(ota.main(), 0)

    def test_own_committed_generation_can_pass_init_guard_before_maintenance_is_removed(self):
        ota.prepare()
        ota.write_state({"state": "awaiting_health", "release_id": "release_2"})
        ota.atomic_json(ota.data_dir() / "transaction.json", {"phase": "healthy", "release_id": "release_2"})
        ota.atomic_bytes(ota.data_dir() / "maintenance", b"maintenance")
        with ota.lock(ota.data_dir() / "updater.lock"):
            self.assertEqual(ota.recover()["release_id"], "release_2")

    def test_previous_healthy_generation_does_not_bypass_guard_during_new_install(self):
        ota.prepare()
        ota.write_state({"state": "verified", "release_id": "release_2"})
        ota.atomic_json(ota.data_dir() / "transaction.json", {"phase": "healthy", "release_id": "release_1"})
        ota.atomic_bytes(ota.data_dir() / "maintenance", b"maintenance")
        with ota.lock(ota.data_dir() / "updater.lock"):
            with self.assertRaisesRegex(ota.OTAError, "OTA_BUSY"):
                ota.recover()

    def test_heavy_preflight_flag_is_private_bounded_and_removed_even_on_failure(self):
        with self.assertRaisesRegex(ota.OTAError, "test failure"):
            with ota.heavy_preflight():
                path = self.root / "tmp/teavpn/ota-heavy.json"
                value = json.loads(path.read_text())
                self.assertEqual(value["pid"], os.getpid())
                self.assertEqual(value["expires_at"] - value["created_at"], 120)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                raise ota.OTAError("test failure")
        self.assertFalse((self.root / "tmp/teavpn/ota-heavy.json").exists())

    def test_install_deadline_is_bounded_and_alarm_is_cancelled_on_failure(self):
        with self.assertRaisesRegex(ota.OTAError, "OTA_INSTALL_TIMEOUT"):
            with (patch.object(ota.signal, "alarm") as alarm, ota.install_deadline()):
                ota.deadline_expired(None, None)
        self.assertEqual([call.args for call in alarm.call_args_list], [(900,), (0,)])

    def test_shell_supervisor_recovers_a_sigkill_and_preserves_native_enabled_policy(self):
        source = SOURCE.with_name("launch").read_text()
        for enabled in (True, False):
            with self.subTest(native_enabled=enabled):
                directory = self.root / ("supervisor-enabled" if enabled else "supervisor-disabled")
                directory.mkdir()
                maintenance, recovered, events = (directory / name for name in ("maintenance", "recovered", "events"))
                updater = directory / "updater.py"
                updater.write_text("import os, signal, sys\nfrom pathlib import Path\n"
                    "if sys.argv[1] == 'install':\n"
                    "    Path(%r).write_text('maintenance')\n"
                    "    os.kill(os.getpid(), signal.SIGKILL)\n"
                    "else:\n"
                    "    Path(%r).write_text('recovered')\n"
                    "    Path(%r).unlink(missing_ok=True)\n" % (str(maintenance), str(recovered), str(maintenance)))
                native, controller = directory / "native-init", directory / "controller-init"
                for service, name, active in ((native, "native", enabled), (controller, "controller", True)):
                    service.write_text("#!/bin/sh\nif [ \"$1\" = enabled ]; then exit %d; fi\nprintf '%s %%s\\n' \"$1\" >> '%s'\n" % (0 if active else 1, name, events))
                    service.chmod(0o755)
                native_binary = directory / "native"
                native_binary.write_text("fixture")
                native_binary.chmod(0o755)
                rewritten = source.replace("/usr/bin/python3", sys.executable).replace("/usr/libexec/teavpn-ota/updater.py", str(updater))
                rewritten = rewritten.replace("/etc/teavpn/ota/maintenance", str(maintenance)).replace("/etc/teavpn/ota/recovery-blocked", str(directory / "blocked"))
                rewritten = rewritten.replace("/usr/sbin/teavpnd", str(native_binary)).replace("/etc/init.d/teavpnd", str(native)).replace("/etc/init.d/teavpn", str(controller))
                launch = directory / "launch"
                launch.write_text(rewritten)
                result = subprocess.run(["/bin/sh", str(launch), "--release", "release_2", "--campaign", "campaign_2"],
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
                self.assertEqual(result.returncode, 137, result.stderr)
                self.assertTrue(recovered.exists())
                self.assertFalse(maintenance.exists())
                actions = events.read_text().splitlines()
                self.assertIn("controller start", actions)
                self.assertEqual("native start" in actions, enabled)


if __name__ == "__main__":
    unittest.main()
