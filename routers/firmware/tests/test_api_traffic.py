"""WAN rate telemetry from synthetic kernel counters, with no router or network."""
from contextlib import ExitStack
import importlib
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"))
api = importlib.import_module("api")
core = importlib.import_module("core")


class WanTrafficTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.run = self.root / "run"
        self.sysfs = self.root / "net"
        self.boot = self.root / "boot_id"
        self.boot.write_text("synthetic-boot-one\n")
        self.stack.enter_context(patch.multiple(api, RUN=self.run, TRAFFIC_SYSFS=self.sysfs, TRAFFIC_BOOT_ID=self.boot))
        self.stack.enter_context(patch.object(core, "RUN", self.run))
        self.now = 100.0
        self.stack.enter_context(patch.object(api.time, "monotonic", side_effect=lambda: self.now))
        self.process = self.stack.enter_context(patch.object(core, "command", side_effect=AssertionError("No external commands")))
        self.api_process = self.stack.enter_context(patch.object(api, "command", side_effect=AssertionError("No external commands")))
        self.wan = {"up": True, "proto": "pppoe", "device": "wan", "l3_device": "pppoe-wan"}
        self.counters()

    def counters(self, rx=1_000_000, tx=2_000_000, device="pppoe-wan"):
        directory = self.sysfs / device / "statistics"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "rx_bytes").write_text(str(rx))
        (directory / "tx_bytes").write_text(str(tx))

    def sample(self, seconds, rx, tx):
        self.now += seconds
        self.counters(rx, tx)
        return api.wan_traffic(self.wan)

    def assertUnknown(self, result):
        self.assertEqual(result, {"downloadMbps": None, "uploadMbps": None, "sampleSeconds": 0,
                                  "windowSeconds": 60, "available": False})

    def test_pppoe_rates_use_real_l3_counters_and_measured_interval(self):
        # The physical port has different counters; reading it would produce a
        # different result and count encapsulation rather than WAN IP traffic.
        self.counters(rx=999_999_999, tx=888_888_888, device="wan")
        self.assertUnknown(api.wan_traffic(self.wan))
        result = self.sample(5, 6_000_000, 3_250_000)
        self.assertEqual(result, {"downloadMbps": 8.0, "uploadMbps": 2.0, "sampleSeconds": 5.0,
                                  "windowSeconds": 60, "available": True})
        self.process.assert_not_called()
        self.api_process.assert_not_called()

    def test_idle_is_zero_only_after_a_real_interval_and_multiple_tabs_do_not_add_samples(self):
        self.assertUnknown(api.wan_traffic(self.wan))
        self.assertUnknown(self.sample(.5, 1_000_000, 2_000_000))
        self.assertEqual(len(json.loads((self.run / "wan-traffic.json").read_text())["samples"]), 1)
        result = self.sample(.5, 1_000_000, 2_000_000)
        self.assertTrue(result["available"])
        self.assertEqual((result["downloadMbps"], result["uploadMbps"]), (0.0, 0.0))
        before = (self.run / "wan-traffic.json").read_bytes()
        with patch.object(api, "write_json", side_effect=AssertionError("No subsecond cache writes")):
            self.assertEqual(self.sample(.2, 2_000_000, 3_000_000), result)
        self.assertEqual((self.run / "wan-traffic.json").read_bytes(), before)

    def test_rolling_window_excludes_old_traffic_and_cache_remains_small_and_private(self):
        api.wan_traffic(self.wan)
        for index in range(1, 181):
            # First minute has heavy traffic; the latest minute is 1 Mbps.
            rx = 1_000_000 + 60 * 1_000_000 + max(0, index - 60) * 125_000 if index > 60 else 1_000_000 + index * 1_000_000
            result = self.sample(1, rx, 2_000_000 + index * 250_000)
        self.assertEqual(result["sampleSeconds"], 60)
        self.assertEqual(result["downloadMbps"], 1.0)
        self.assertEqual(result["uploadMbps"], 2.0)
        cache_path = self.run / "wan-traffic.json"
        cache = json.loads(cache_path.read_text())
        self.assertLessEqual(len(cache["samples"]), 62)
        self.assertLess(cache_path.stat().st_size, 16384)
        self.assertEqual(stat.S_IMODE(cache_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.run.stat().st_mode), 0o700)
        self.assertFalse((self.run / "state.lock").exists(), "Traffic cannot acquire the VPN state lock")
        self.assertTrue((self.run / "traffic.lock").exists())
        self.assertEqual(set(cache), {"device", "boot", "samples"})

    def test_dhcp_interface_change_and_reconnect_start_new_measurement(self):
        api.wan_traffic(self.wan)
        self.sample(5, 6_000_000, 3_000_000)
        self.wan.update(proto="dhcp", l3_device="eth1.100")
        self.counters(rx=20_000_000, tx=10_000_000, device="eth1.100")
        self.assertUnknown(api.wan_traffic(self.wan))
        self.now += 5
        self.counters(rx=25_000_000, tx=11_000_000, device="eth1.100")
        self.assertTrue(api.wan_traffic(self.wan)["available"])
        self.wan["up"] = False
        self.assertUnknown(api.wan_traffic(self.wan))
        self.assertFalse((self.run / "wan-traffic.json").exists())
        self.wan["up"] = True
        self.assertUnknown(api.wan_traffic(self.wan))

    def test_counter_reset_long_poll_gap_or_reboot_never_reports_false_rate(self):
        for reset in ("rx", "tx", "gap", "boot", "clock"):
            with self.subTest(reset=reset):
                (self.run / "wan-traffic.json").unlink(missing_ok=True)
                self.counters()
                api.wan_traffic(self.wan)
                self.sample(5, 6_000_000, 3_000_000)
                self.now += 5
                self.counters(rx=1 if reset == "rx" else 7_000_000, tx=1 if reset == "tx" else 4_000_000)
                if reset == "gap":
                    self.now += 61
                elif reset == "boot":
                    self.boot.write_text("new-boot-" + str(self.now))
                elif reset == "clock":
                    self.now = 1
                self.assertUnknown(api.wan_traffic(self.wan))

    def test_invalid_or_missing_kernel_data_is_unknown_and_cannot_escape_sysfs(self):
        for interface in (None, "", "../outside", "wan/statistics", "a" * 16, ".", "..", "wan\n"):
            with self.subTest(interface=interface):
                self.wan["l3_device"] = interface
                self.assertUnknown(api.wan_traffic(self.wan))
        self.wan["l3_device"] = "pppoe-wan"
        for counter in ("bad", "-1", str(2 ** 64)):
            with self.subTest(counter=counter):
                (self.sysfs / "pppoe-wan/statistics/rx_bytes").write_text(counter)
                self.assertUnknown(api.wan_traffic(self.wan))
        (self.sysfs / "pppoe-wan/statistics/rx_bytes").unlink()
        self.assertUnknown(api.wan_traffic(self.wan))

    def test_corrupt_oversized_or_invalid_cache_is_replaced_without_breaking_status(self):
        self.run.mkdir(mode=0o700)
        invalid = ("not-json", "[]", "x" * 17000, json.dumps({"device": "pppoe-wan", "boot": "synthetic-boot-one", "samples": [["invalid", 1, 2]]}))
        for value in invalid:
            with self.subTest(size=len(value)):
                (self.run / "wan-traffic.json").write_text(value)
                self.assertUnknown(api.wan_traffic(self.wan))
                self.assertEqual(json.loads((self.run / "wan-traffic.json").read_text())["samples"], [[100.0, 1_000_000, 2_000_000]])


if __name__ == "__main__":
    unittest.main()
