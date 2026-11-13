"""Regression tests for bounded sampling, process identity and report privacy."""
import json
import io
import os
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

import measure_router_memory as memory


def job(operation="native-status", **changes):
    return {"operation": operation, "repetitions": 1, "interval": .02,
            "timeout": 1, "idleSeconds": .2, "pss": False,
            "session": "a" * 32 if operation in ("native-status", "native-vpn", "legacy-status") else "",
            **changes}


def stat(pid, parent, started, name="python3"):
    # State is field 3; process start time is field 22.
    return str(pid) + " (" + name + ") " + " ".join(["S", str(parent)] + ["0"] * 17 + [str(started), "0"])


class ParserTests(unittest.TestCase):
    def test_native_executable_prefilter_skips_unrelated_task_stat_files(self):
        def readlink(path):
            if path == "/proc/3/exe":
                return "/usr/sbin/teavpnd"
            if path == "/proc/4/exe":
                return "/usr/bin/curl"
            raise FileNotFoundError()
        def opened(path):
            pid = int(path.split("/")[2])
            return io.StringIO(stat(pid, 1 if pid == 3 else 3, 200 + pid))
        with patch("os.listdir", return_value=["1", "2", "3", "4", "self"]), \
                patch("os.readlink", side_effect=readlink), patch("builtins.open", side_effect=opened) as reader:
            records = memory.all_process_records(("/usr/sbin/teavpnd", "/usr/bin/curl"))
        self.assertEqual(set(records), {3, 4})
        self.assertEqual([call.args[0] for call in reader.call_args_list], ["/proc/3/stat", "/proc/4/stat"])

    def test_proc_names_with_parentheses_do_not_shift_start_time(self):
        parsed = memory.parse_process_stat(stat(4, 2, 999, "one ) two (three)"))
        self.assertEqual(parsed, {"pid": 4, "ppid": 2, "started": 999, "name": "one ) two (three)"})
        for malformed in ("", "5 (short) R", "bad (x) " + "0 " * 25):
            self.assertIsNone(memory.parse_process_stat(malformed))

    def test_pid_reuse_excluded_and_surviving_orphan_remains_in_tree(self):
        known = {}
        initial = {1: {"started": 10, "ppid": 0}, 2: {"started": 20, "ppid": 1},
                   3: {"started": 30, "ppid": 2}, 8: {"started": 80, "ppid": 0}}
        self.assertEqual(memory.descendant_identities(initial, 1, known), {1, 2, 3})
        later = {1: {"started": 999, "ppid": 0}, 2: {"started": 20, "ppid": 99},
                 3: {"started": 300, "ppid": 8}, 4: {"started": 40, "ppid": 2}}
        self.assertEqual(memory.descendant_identities(later, 1, known), {2, 4})
        self.assertEqual(known[1], 10)

    def test_only_kib_fields_are_parsed(self):
        value = memory.parse_kib_fields("VmRSS:\t123 kB\nVmHWM: 321 kB\nName: TOKEN\nVmSize: 20 MB\nPss: -3 kB\n")
        self.assertEqual(value, {"VmRSS": 123, "VmHWM": 321})


class SafetyTests(unittest.TestCase):
    def test_operations_and_budgets_are_allowlisted(self):
        for change in ({"operation": "apply"}, {"operation": "/bin/sh"}, {"repetitions": 0},
                       {"repetitions": True}, {"interval": .001}, {"timeout": 21},
                       {"interval": float("nan")}, {"pss": 1}, {"session": "$(id)"},
                       {"repetitions": 20, "timeout": 3}, {"idleSeconds": 11}, {"session": ""}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                memory.validate_job(job(**change))
        for operation in memory.OPERATIONS:
            memory.validate_job(job(operation))

    def test_no_config_mutations_or_caller_environment_in_operation_commands(self):
        for operation in memory.OPERATIONS:
            args, env = memory.operation_spec(job(operation), {"gateway": "192.168.47.1", "prefixLength": 24})
            self.assertEqual(env["REQUEST_METHOD"], "GET")
            self.assertNotIn("HOME", env)
            command = " ".join(args or [])
            for forbidden in ("--apply", " restart", " reload", "poll_cloud", "worker.run", "passwd", "uci "):
                self.assertNotIn(forbidden, command)
            if operation == "portal-status":
                self.assertEqual(env["HTTP_HOST"], "192.168.47.1:2080")
                self.assertEqual(env["REMOTE_ADDR"], "192.168.47.2")
            if operation == "worker-probe":
                self.assertIn("worker.probe()", command)
                self.assertNotIn("worker-result", command)

    def test_remote_payload_is_self_contained_without_side_effects_when_compiled(self):
        payload = memory.remote_source(job())
        compile(payload, "memory-measurement", "exec")
        self.assertNotIn(b"import measure_router_memory", payload)
        self.assertNotIn(b"shell=True", payload)

    def test_rpcd_password_uses_stdin_and_destroy_has_no_password(self):
        calls = []
        def run(args, **kwargs):
            calls.append((args, kwargs))
            return subprocess.CompletedProcess(args, 0, json.dumps({"ubus_rpc_session": "f" * 32}), "PRIVATE-STDERR")
        with patch("subprocess.run", side_effect=run):
            self.assertEqual(memory.session_control("create", "PRIVATE-PASSWORD"), {"session": "f" * 32})
            self.assertEqual(memory.session_control("destroy", "f" * 32), {"destroyed": True})
        self.assertNotIn("PRIVATE-PASSWORD", repr(calls[0][0]))
        self.assertEqual(json.loads(calls[0][1]["input"])["data"]["password"], "PRIVATE-PASSWORD")
        self.assertNotIn("password", json.loads(calls[1][1]["input"])["data"])
        self.assertEqual(calls[0][0][:2], ["/usr/bin/ucode", "-e"])


class SamplingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pid, self.child, self.xray = 500, 501, 99
        self.write_process(self.pid, 0, 100, 9000, 10000)
        self.write_process(self.xray, 1, 200, 50000, 51000, name="xray")
        (self.root / "meminfo").write_text("MemAvailable: 80000 kB\n")

    def write_process(self, pid, parent, started, rss, hwm, pss=None, name="python3"):
        folder = self.root / str(pid)
        folder.mkdir(exist_ok=True)
        (folder / "stat").write_text(stat(pid, parent, started, name))
        (folder / "cmdline").write_bytes((name + "\0").encode())
        (folder / "status").write_text("Name: PRIVATE-NAME\nVmRSS: %d kB\nVmHWM: %d kB\n" % (rss, hwm))
        task = folder / "task" / str(pid)
        task.mkdir(parents=True, exist_ok=True)
        (task / "children").write_text("")
        parent_folder = self.root / str(parent) / "task" / str(parent)
        if parent_folder.exists():
            children = parent_folder / "children"
            children.write_text(children.read_text() + " " + str(pid))
        if pss is not None:
            (folder / "smaps_rollup").write_text("Pss: %d kB\n" % pss)

    def fake_path(self, value, *parts):
        if str(value) == "/proc":
            return self.root.joinpath(*parts)
        if str(value) == "/proc/meminfo":
            return self.root / "meminfo"
        if str(value).startswith("/tmp/teavpn/"):
            return self.root / "runtime" / str(value).rsplit("/", 1)[-1]
        return type(self.root)(value, *parts)

    def profile(self, *, timeout=False, pss=False):
        waits = 0
        def spawn(path, args, env, **kwargs):
            # The root's memory includes its children only in the sampled sum.
            self.write_process(self.child, self.pid, 300, 16000, 19000, pss=12000)
            self.write_process(502, self.child, 301, 2000, 2500, pss=1000, name="curl")
            (self.root / "meminfo").write_text("MemAvailable: 62000 kB\n")
            stdout = next(action[1] for action in kwargs["file_actions"]
                          if action[0] == os.POSIX_SPAWN_DUP2 and action[2] == 1)
            os.write(stdout, b"Status: 200 OK\r\nContent-Type: application/json\r\n\r\n{\"csrfToken\":\"PRIVATE-TOKEN\"}")
            return self.child
        def wait4(pid, flags):
            nonlocal waits
            waits += 1
            if timeout and flags:
                return 0, 0, None
            return pid, 9 if timeout else 0, types.SimpleNamespace(ru_maxrss=19500)
        # Fake time advances enough to reach the fixed 0.2s timeout promptly.
        ticks = iter(i * .1 for i in range(100))
        with patch("pathlib.Path", side_effect=self.fake_path), patch("os.getpid", return_value=self.pid), \
                patch("os.posix_spawn", side_effect=spawn), patch("os.wait4", side_effect=wait4), \
                patch("os.killpg") as kill, patch("time.sleep"), \
                patch("time.monotonic", side_effect=lambda: next(ticks)):
            result = memory.remote_profile(job(timeout=.2, pss=pss))
        return result, kill, waits

    def test_tree_peak_excludes_sampler_and_residents_and_hwm_is_not_sum_of_individual_peaks(self):
        result, kill, _ = self.profile(pss=True)
        self.assertEqual(result["sampledOperationTreePeakRssKiB"], 18000)
        self.assertEqual(result["sampledOperationTreePeakPssKiB"], 13000)
        self.assertEqual(result["largestObservedProcessVmHwmKiB"], 19000)
        self.assertEqual(result["samplerPeakRssKiB"], 9000)
        self.assertEqual(result["residentPeakRssKiB"], {"xray": 50000})
        self.assertEqual(result["baselineMemAvailableKiB"], 80000)
        self.assertEqual(result["observedMemAvailableDeclineKiB"], 18000)
        self.assertEqual(result["runs"][0]["directChildWait4MaxRssKiB"], 19500)
        self.assertEqual(result["runs"][0]["httpStatus"], 200)
        self.assertFalse(result["runs"][0]["timedOut"])
        # Once reaped, never signal a group with a potentially recycled PID.
        kill.assert_not_called()
        encoded = json.dumps(result)
        for private in ("PRIVATE-TOKEN", "PRIVATE-NAME", "a" * 32, "csrfToken", "HTTP_COOKIE"):
            self.assertNotIn(private, encoded)

    def test_timeout_kills_owned_process_group_and_reaps_it(self):
        result, kill, waits = self.profile(timeout=True)
        self.assertTrue(result["runs"][0]["timedOut"])
        self.assertEqual(result["runs"][0]["exitCode"], -9)
        self.assertGreaterEqual(waits, 2)
        kill.assert_called_once_with(self.child, 9)

    def test_low_available_memory_refuses_to_start_another_operation(self):
        (self.root / "meminfo").write_text("MemAvailable: 7000 kB\n")
        with patch("pathlib.Path", side_effect=self.fake_path), patch("os.getpid", return_value=self.pid), \
                patch("os.posix_spawn") as spawn:
            result = memory.remote_profile(job())
        spawn.assert_not_called()
        self.assertTrue(result["stoppedForLowMemory"])
        self.assertEqual(result["memoryFloorKiB"], 8192)
        self.assertEqual(result["runs"], [])

    def test_native_observer_counts_worker_client_curl_without_trigger_or_mailbox_write(self):
        runtime = self.root / "runtime"
        runtime.mkdir()
        (runtime / "native-ready.json").write_text(json.dumps({"protocol": 1, "pid": 90}))
        (runtime / "status.json").write_text(json.dumps({"connected": True, "checked_at": 1234,
                                                       "error": "PRIVATE-STATUS"}))
        self.write_process(90, 1, 400, 1000, 1100, name="teavpnd")
        self.write_process(91, 1, 401, 2000, 2100, name="ucode")
        (self.root / "91" / "cmdline").write_bytes(b"/usr/bin/ucode\0/usr/lib/teavpn/controller.uc\0")
        self.write_process(92, 90, 402, 1200, 1300, name="teavpnd")
        self.write_process(93, 92, 403, 3000, 3100, name="curl")
        self.write_process(94, 91, 404, 900, 1000, name="teavpnd")
        self.write_process(95, 91, 405, 18000, 19000, name="python3")
        ticks = iter(i * .05 for i in range(100))
        with patch("pathlib.Path", side_effect=self.fake_path), patch("os.getpid", return_value=self.pid), \
                patch("os.posix_spawn") as spawn, patch("time.sleep"), \
                patch("time.monotonic", side_effect=lambda: next(ticks)):
            result = memory.remote_profile(job("native-scheduled"))
        spawn.assert_not_called()
        self.assertEqual(result["sampledOperationTreePeakRssKiB"], 5100)
        self.assertEqual(result["samplerPeakRssKiB"], 9000)
        self.assertEqual(result["residentPeakRssKiB"]["teavpnd"], 1000)
        native = result["scheduledNative"]
        self.assertEqual(native["workersObserved"], 1)
        self.assertEqual(native["clientsObserved"], 1)
        self.assertEqual(native["curlChildrenObserved"], 1)
        self.assertEqual(native["processesObserved"], 3)
        self.assertEqual(native["backgroundPythonWorkersObserved"], 1)
        self.assertEqual(native["backgroundPythonDirectPeakRssKiB"], 18000)
        self.assertTrue(native["healthBefore"]["connected"] and native["healthAfter"]["connected"])
        self.assertFalse(native["triggeredProbe"] or native["wroteWorkerMailbox"])
        self.assertNotIn("PRIVATE-STATUS", json.dumps(result))
        self.assertEqual(set(path.name for path in runtime.iterdir()), {"native-ready.json", "status.json"})
        # OpenWrt can disable CONFIG_PROC_CHILDREN entirely. The fallback must
        # still count the RPC client, native worker and its curl descendant.
        (self.root / str(self.pid) / "task" / str(self.pid) / "children").unlink()
        def records(*_):
            parsed = [memory.parse_process_stat((folder / "stat").read_text())
                      for folder in self.root.iterdir() if folder.name.isdigit()]
            return {item["pid"]: item for item in parsed}
        ticks = iter(i * .05 for i in range(100))
        with patch("pathlib.Path", side_effect=self.fake_path), patch("os.getpid", return_value=self.pid), \
                patch.object(memory, "all_process_records", side_effect=records), patch("time.sleep"), \
                patch("os.posix_spawn") as spawn, patch("time.monotonic", side_effect=lambda: next(ticks)):
            fallback = memory.remote_profile(job("native-scheduled"))
        spawn.assert_not_called()
        self.assertEqual(fallback["processDiscovery"], "proc-exe-ppid-fallback")
        self.assertEqual(fallback["sampledOperationTreePeakRssKiB"], 5100)
        self.assertEqual(fallback["scheduledNative"]["workersObserved"], 1)
        self.assertEqual(fallback["scheduledNative"]["clientsObserved"], 1)
        self.assertEqual(fallback["scheduledNative"]["curlChildrenObserved"], 1)

    def test_missing_native_daemon_refuses_observation_without_starting_anything(self):
        runtime = self.root / "runtime"
        runtime.mkdir()
        (runtime / "native-ready.json").write_text(json.dumps({"protocol": 1, "pid": 90}))
        with patch("pathlib.Path", side_effect=self.fake_path), patch("os.posix_spawn") as spawn, \
                patch("os.getpid", return_value=self.pid), self.assertRaisesRegex(ValueError, "native_daemon"):
            memory.remote_profile(job("native-scheduled"))
        spawn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
