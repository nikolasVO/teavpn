"""Run the real controller callbacks in ucode, with exclusively in-memory IO.

The JavaScript harness cannot catch ucode's lexical forward-binding rules.
--emit-ucode produces a target-safe native fixture; no fs/ubus/uloop module is
imported, no production state is read, and no process or network call occurs.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn/controller.uc"


def native_fixture(*, reproduce_unbound_finish=False):
    source = SOURCE.read_text()
    source = re.sub(r"^#![^\n]*\n", "", source)
    source = re.sub(r"^import[^\n]*\n", "", source, flags=re.M)
    if reproduce_unbound_finish:
        # Recreate the exact lexical regression. This is valid JavaScript and
        # passes ucode compile-only checks, but its earlier callback cannot
        # resolve a function declaration introduced later in ucode's scope.
        source = source.replace("let finish;", "")
        source = source.replace("finish = function(record, code) {", "function finish(record, code) {")
    return r'''
let assertions = 0;
function check(condition, message) { assert(condition, message); assertions++; }
let test_epoch = 2000000000;
let test_mono = 100;
let process_sequence = 1000;
let files = {};
let processes = [];
let timers = [];
let snapshots = [];
let warnings = [];
let syslogs = [];
const LOG_DAEMON = 24, LOG_NOTICE = 5, LOG_WARNING = 4;
const syslog = (priority, message) => { push(syslogs, {priority, message}); return true; };
let published = {};
let shutdown_flags = {disconnected: false, loop_done: false};
const time = () => test_epoch;
const clock = () => [test_mono, 0];
const warn = value => push(warnings, value);

files['/proc/sys/kernel/random/boot_id'] = 'fixture-boot\n';
files['/etc/teavpn/settings.json'] = sprintf('%J', {enabled: true, country: 'NL'});
files['/tmp/teavpn/lease.json'] = sprintf('%J', {country: 'NL', valid_until: '2033-05-18T03:43:20Z'});
files['/tmp/teavpn/status.json'] = sprintf('%J', {connected: true, checked_at: test_epoch, error: null});
files['/usr/sbin/teavpnd'] = 'synthetic-ELF';
files['/tmp/teavpn/native-ready.json'] = sprintf('%J', {protocol: 1, pid: 42});
files['/proc/42/comm'] = 'teavpnd\n';

/* All helpers and captured bindings are introduced before use. No mock relies
 * on JavaScript hoisting, so the production callback uses ucode semantics. */
function pending() {
    return filter(processes, process => !process.completed &&
        (process.executable == '/usr/bin/python3' || process.executable == '/usr/sbin/teavpnd'));
}
function status_value() { return json(files['/tmp/teavpn/status.json']); }
function healthy() {
    files['/tmp/teavpn/status.json'] = sprintf('%J', {connected: true, checked_at: test_epoch, error: null});
}
function advance(seconds) {
    for (let second = 0; second < seconds; second++) {
        test_epoch++;
        test_mono++;
        for (let timer in timers) {
            if (timer.due != null && timer.due <= test_mono) {
                timer.due = null;
                timer.callback();
            }
        }
    }
}
function complete(process, code) {
    check(process != null && !process.completed, 'only a pending mock process can complete');
    let native = process.executable == '/usr/sbin/teavpnd';
    if (code == 0) {
        files['/tmp/teavpn/worker-result.json'] = sprintf('%J', {
            task: native ? 'probe' : process.args[1],
            workerId: native ? process.args[2] : process.env.TEAVPN_WORKER_ID,
            nextCloudAt: test_epoch + 300, nextFleetAt: null,
            leaseExpiresAt: test_epoch + 600, error: null, applied: false,
            retryApplyAt: null, stopRequired: false
        });
    }
    process.completed = true;
    process.callback(code);
}
function only_pending() {
    let values = pending();
    check(length(values) == 1, 'the controller owns exactly one scheduler slot');
    return values[0];
}
function run_checks() {
    check(!status_value().connected, 'startup invalidates prior connected observation');
    check(status_value().checked_at == 0, 'startup cannot retain stale health time');
    let apply = only_pending();
    check(apply.executable == '/usr/bin/python3' && apply.args[1] == 'apply', 'initial apply remains Python');
    complete(apply, 0);
    check(length(pending()) == 0, 'initial callback resolves finish in native ucode');
    advance(1);
    let cloud = only_pending();
    check(cloud.args[1] == 'cloud', 'cloud follows apply using the same scheduler');
    complete(cloud, 0);
    advance(19);
    let native = only_pending();
    check(native.executable == '/usr/sbin/teavpnd', '20-second probe selects ready native service');
    check(native.args[0] == '--call-probe' && native.args[1] == '--worker-id', 'native fixed argv');
    healthy();
    complete(native, 0);
    check(length(pending()) == 0, 'native completion callback resolves finish');
    check(status_value().connected, 'native successful probe preserves observed health');
    check(syslogs[0]?.priority == (LOG_DAEMON | LOG_NOTICE), 'recovery uses syslog notice');
    check(files['/tmp/teavpn/worker-result.json'] == null, 'native result consumed exactly once');
    advance(10);
    let fleet = only_pending();
    check(fleet.executable == '/usr/bin/python3' && fleet.args[1] == 'fleet', 'fleet remains Python');
    complete(fleet, 0);
    advance(10);
    let unavailable = only_pending();
    check(unavailable.executable == '/usr/sbin/teavpnd', 'next scheduled probe is native');
    healthy();
    let health_before = files['/tmp/teavpn/status.json'];
    complete(unavailable, 78);
    let fallback = only_pending();
    check(fallback.executable == '/usr/bin/python3' && fallback.args[1] == 'probe', '78 dispatches Python fallback');
    check(fallback.env.TEAVPN_WORKER_ID == unavailable.args[2], 'fallback retains worker identity');
    check(files['/tmp/teavpn/status.json'] == health_before, 'availability fallback never invalidates current health');
    check(files['/tmp/teavpn/worker-result.json'] == null, 'unavailable RPC cannot leave a stale result');
    complete(fallback, 0);
    check(status_value().connected, 'fallback completion resolves finish without health loss');
    advance(20);
    let cooldown = only_pending();
    check(cooldown.executable == '/usr/bin/python3' && cooldown.args[1] == 'probe', 'native retry cooldown uses one Python probe');
    complete(cooldown, 0);
    advance(20);
    complete(only_pending(), 0);
    advance(20);
    let accepted_failure = only_pending();
    check(accepted_failure.executable == '/usr/sbin/teavpnd', 'native probing resumes after cooldown');
    let process_count = length(processes);
    complete(accepted_failure, 69);
    check(length(processes) == process_count && length(pending()) == 0, 'accepted RPC failure does not start duplicate fallback');
    check(!status_value().connected, 'accepted RPC failure invalidates stale health');
    check(length(filter(warnings, value => value != 'TeaVPN: VPN path recovered\n')) == 0,
        'no hidden callback or snapshot exceptions');
    check(length(filter(snapshots, value => value == 'worker-complete')) >= 8, 'native callbacks publish fresh status snapshots');
}

const fs = {
    stat: path => path == '/tmp/teavpn' ? {size: 0} : files[path] == null ? null : {size: length(files[path])},
    readfile: (path, limit) => files[path] == null ? null : substr(files[path], 0, limit || length(files[path])),
    writefile: (path, data) => { files[path] = data; return length(data); },
    chmod: () => true,
    mkdir: () => true,
    unlink: path => { delete files[path]; return true; },
    rename: (source, target) => {
        if (files[source] == null) return false;
        files[target] = files[source]; delete files[source]; return true;
    }
};
const connection = {
    publish: (name, methods) => { check(name == 'teavpn', 'controller publishes its existing ubus object'); published = methods; return {}; },
    disconnect: () => { shutdown_flags.disconnected = true; }
};
const connect = () => connection;
const refresh = (conn, reason) => { check(conn == connection, 'snapshot uses existing connection'); push(snapshots, reason); };
const uloop = {
    init: () => true,
    timer: (delay, callback) => {
        let timer = {callback, due: test_mono + delay / 1000};
        timer.set = ms => { timer.due = ms == null ? null : test_mono + ms / 1000; return true; };
        push(timers, timer);
        return timer;
    },
    process: (executable, args, env, callback) => {
        let process = {executable, args, env, callback, completed: false, number: ++process_sequence};
        process.pid = () => process.number;
        push(processes, process);
        return process;
    },
    signal: () => ({}),
    run: () => run_checks(),
    end: () => true,
    done: () => { shutdown_flags.loop_done = true; }
};
''' + source + r'''
check(shutdown_flags.disconnected && shutdown_flags.loop_done, 'mock event loop returns through normal cleanup');
printf('native-controller assertions=%d\n', assertions);
'''


class NativeControllerTests(unittest.TestCase):
    def runtime(self):
        runtime = os.environ.get("UCODE") or shutil.which("ucode")
        if not runtime:
            self.skipTest("native ucode unavailable; emit fixture for target execution")
        return runtime

    def test_native_callbacks_and_unavailable_service_fallback(self):
        result = subprocess.run([self.runtime(), "-S", "-"], input=native_fixture(), text=True,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        count = re.search(r"native-controller assertions=([0-9]+)", result.stdout)
        self.assertIsNotNone(count, result.stdout)
        self.assertGreaterEqual(int(count[1]), 40)

    def test_fixture_catches_ucode_forward_binding_regression(self):
        result = subprocess.run([self.runtime(), "-S", "-"], input=native_fixture(reproduce_unbound_finish=True),
                                text=True, capture_output=True, timeout=15)
        self.assertNotEqual(result.returncode, 0, "native fixture must reject the original lexical regression")
        self.assertIn("finish", result.stderr)


if __name__ == "__main__":
    if "--emit-ucode" in sys.argv:
        print(native_fixture())
    elif "--emit-regression" in sys.argv:
        print(native_fixture(reproduce_unbound_finish=True))
    else:
        unittest.main()
