#!/usr/bin/env python3
"""Bounded, read-only CGI memory measurements on the pinned pilot router.

Nothing is installed, no router configuration is changed, and response bodies,
command lines and credentials are never included in the report. Authentication
uses one temporary rpcd session which is destroyed in a finally block. The
transient Python sampler has its own reported footprint; it is not counted in
the operation's process tree. RSS sums can count shared pages more than once.
"""
from __future__ import annotations

import argparse
import inspect
import json
from pathlib import Path


OPERATIONS = ("idle", "bootstrap", "native-status", "native-vpn", "legacy-status", "portal-status", "worker-probe", "native-scheduled")


def parse_kib_fields(text):
    """Parse only explicitly named kB fields, never arbitrary process content."""
    result = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0].endswith(":") and parts[1].isdigit() and parts[2] == "kB":
            result[parts[0][:-1]] = int(parts[1])
    return result


def parse_process_stat(text):
    # A process comm can itself contain spaces or closing parentheses.
    try:
        end = text.rindex(")")
        fields = text[end + 2:].split()
        return {"pid": int(text.split("(", 1)[0]), "ppid": int(fields[1]),
                "started": int(fields[19]), "name": text[text.index("(") + 1:end]}
    except (ValueError, IndexError):
        return None


def descendant_identities(records, root_pid, known):
    """Keep surviving sampled descendants after parent exit; reject PID reuse."""
    selected = {pid for pid, item in records.items()
                if known.get(pid) == item["started"] or pid == root_pid and pid not in known}
    while True:
        added = {pid for pid, item in records.items() if item["ppid"] in selected} - selected
        if not added:
            break
        selected.update(added)
    for pid in selected:
        known[pid] = records[pid]["started"]
    return selected


def all_process_records(executables=None):
    import os
    records = {}
    # Built-in I/O avoids pathlib construction overhead for every kernel task.
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            if executables is not None and os.readlink("/proc/" + name + "/exe") not in executables:
                continue
            with open("/proc/" + name + "/stat") as stream:
                item = parse_process_stat(stream.read())
            if item:
                records[item["pid"]] = item
        except OSError:
            pass
    return records


def process_tree_records(root_pid, known, records=None):
    """Follow child PID lists; avoid a slow /proc-wide walk every 5–20 ms."""
    from pathlib import Path
    if records is not None:
        selected = descendant_identities(records, root_pid, dict(known))
        return {pid: item for pid, item in records.items() if pid in selected}
    records = {}
    pending = set(known) | ({root_pid} if root_pid else set())
    visited = set()
    while pending:
        pid = pending.pop()
        if pid in visited:
            continue
        visited.add(pid)
        folder = Path("/proc") / str(pid)
        try:
            item = parse_process_stat((folder / "stat").read_text())
            if not item or pid in known and item["started"] != known[pid]:
                continue
            records[pid] = item
            # Tasks are normally one for a CGI; include all in case a future
            # fixed operation starts children from a second thread.
            for task in (folder / "task").iterdir():
                try:
                    pending.update(int(value) for value in (task / "children").read_text().split() if value.isdigit())
                except OSError:
                    pass
        except OSError:
            continue
    return records


def direct_child_records(parent, records=None):
    from pathlib import Path
    if records is not None:
        return {pid: item for pid, item in records.items() if item["ppid"] == parent}
    result = {}
    try:
        for task in (Path("/proc") / str(parent) / "task").iterdir():
            try:
                for child in (task / "children").read_text().split():
                    if child.isdigit():
                        item = parse_process_stat((Path("/proc") / child / "stat").read_text())
                        if item and item["ppid"] == parent:
                            result[item["pid"]] = item
            except OSError:
                pass
    except OSError:
        pass
    return result


def validate_job(job):
    import math
    import re
    if not isinstance(job, dict) or job.get("operation") not in (
            "idle", "bootstrap", "native-status", "native-vpn", "legacy-status", "portal-status", "worker-probe", "native-scheduled"):
        raise ValueError("unsupported_operation")
    for name, minimum, maximum, integer in (("repetitions", 1, 20, True),
            ("interval", .005, .2, False), ("timeout", .2, 20, False),
            ("idleSeconds", .2, 40 if job["operation"] == "native-scheduled" else 10, False)):
        value = job.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                or not minimum <= value <= maximum or integer and not isinstance(value, int):
            raise ValueError("invalid_" + name)
    if job.get("pss") not in (True, False) or type(job.get("pss")) is not bool:
        raise ValueError("invalid_pss")
    sid = job.get("session", "")
    if not isinstance(sid, str) or sid and not re.fullmatch("[a-f0-9]{32}", sid):
        raise ValueError("invalid_session")
    if job["operation"] in ("native-status", "native-vpn", "legacy-status") and not sid:
        raise ValueError("authentication_required")
    # Bound the whole SSH request, rather than allowing twenty 20-second runs.
    if job["operation"] not in ("idle", "native-scheduled") and job["repetitions"] * job["timeout"] > 40:
        raise ValueError("total_timeout_exceeded")
    return job


def operation_spec(job, portal=None):
    """No shell, arbitrary executable, request body, mutation or caller env."""
    import ipaddress
    operation = job["operation"]
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "REQUEST_METHOD": "GET",
           "HTTP_HOST": "127.0.0.1", "REMOTE_ADDR": "127.0.0.1", "QUERY_STRING": ""}
    if job.get("session"):
        env["HTTP_COOKIE"] = "teavpn_session=" + job["session"]
    if operation in ("idle", "native-scheduled"):
        return None, env
    if operation == "worker-probe":
        # Reuse precisely the scheduled health probe without replacing the
        # controller's worker-result mailbox or applying/restarting anything.
        return ["/usr/bin/python3", "-c", "import sys;sys.path.insert(0,'/usr/lib/teavpn');import worker;worker.probe()"], env
    if operation == "portal-status":
        gateway = ipaddress.IPv4Address(portal["gateway"])
        network = ipaddress.IPv4Network((gateway, portal["prefixLength"]), strict=False)
        if not gateway.is_private or not 16 <= network.prefixlen <= 30:
            raise ValueError("invalid_portal_network")
        client = network.network_address + 2
        if client == gateway:
            client += 1
        env.update(HTTP_HOST=str(gateway) + ":2080", REMOTE_ADDR=str(client), PATH_INFO="/status")
        return ["/www/teavpn-portal/cgi-bin/teavpn-portal"], env
    path = {"bootstrap": "/bootstrap", "native-status": "/status",
            "native-vpn": "/vpn", "legacy-status": "/status"}[operation]
    env["PATH_INFO"] = path
    return (["/usr/bin/python3", "/usr/lib/teavpn/cgi.py"] if operation == "legacy-status"
            else ["/www/cgi-bin/teavpn"]), env


def remote_profile(job):
    """Runs entirely from SSH stdin; no persistent sampler or router files."""
    import json
    import os
    from pathlib import Path
    import re
    import signal
    import sys
    import time

    job = validate_job(job)
    if not hasattr(os, "posix_spawn") or not hasattr(os, "wait4"):
        raise ValueError("linux_spawn_and_wait4_required")
    portal = None
    if job["operation"] == "portal-status":
        portal = json.loads(Path("/tmp/teavpn/public-portal.json").read_text())["data"]
    argv, env = operation_spec(job, portal)
    own_pid = os.getpid()
    python_executable = os.path.realpath(sys.executable)
    proc_children_available = (Path("/proc") / str(own_pid) / "task" / str(own_pid) / "children").is_file()
    samples = []
    process_maxima = {}
    previous_sample = None
    maximum_gap = 0.0
    memory_floor_kib, stopped_for_memory = 8192, False
    # Discover resident identities once; repeated global /proc walks can be
    # slower than the native operation being measured on a small router.
    residents = {}
    controller_pid = None
    for folder in Path("/proc").iterdir():
        if folder.name.isdigit():
            try:
                item = parse_process_stat((folder / "stat").read_text())
                if item and (item["pid"] == own_pid or item["name"] in ("xray", "ucode", "teavpnd")):
                    residents[item["pid"]] = item
                    if job["operation"] == "native-scheduled" and item["name"] == "ucode" \
                            and b"/usr/lib/teavpn/controller.uc" in (folder / "cmdline").read_bytes().split(b"\0"):
                        controller_pid = item["pid"]
            except OSError:
                pass
    native_pid, native_known = None, {}
    native_processes, native_workers, native_clients, native_curl = set(), set(), set(), set()
    other_python, other_python_rss_peak = set(), 0
    health_before = None
    def health():
        try:
            raw = json.loads(Path("/tmp/teavpn/status.json").read_text())
            return {"connected": raw.get("connected") is True,
                    "checkedAt": raw.get("checked_at") if type(raw.get("checked_at")) in (int, float) else None}
        except (ValueError, OSError, AttributeError):
            return {"connected": False, "checkedAt": None}
    if job["operation"] == "native-scheduled":
        ready = json.loads(Path("/tmp/teavpn/native-ready.json").read_text())
        native_pid = ready.get("pid")
        if ready.get("protocol") != 1 or type(native_pid) is not int or native_pid not in residents \
                or residents[native_pid]["name"] != "teavpnd" or controller_pid is None:
            raise ValueError("native_daemon_and_controller_required")
        # A running native worker/client is an operation, never resident RAM.
        residents = {pid: item for pid, item in residents.items()
                     if item["name"] != "teavpnd" or pid == native_pid}
        health_before = health()

    def snapshot(root_pid=None, known=None):
        nonlocal previous_sample, maximum_gap, other_python_rss_peak
        started = time.monotonic()
        if previous_sample is not None:
            maximum_gap = max(maximum_gap, started - previous_sample)
        previous_sample = started
        mem = parse_kib_fields(Path("/proc/meminfo").read_text())
        # The native source only execs teavpnd and curl. A readlink filter needs
        # one syscall per PID instead of parsing every kernel thread's stat,
        # yet covers the worker, RPC client and complete curl process tree.
        proc_records = (all_process_records(("/usr/sbin/teavpnd", "/usr/bin/curl", python_executable) if native_pid else None)
                        if not proc_children_available and (root_pid or native_pid) else None)
        if native_pid:
            records = process_tree_records(native_pid, native_known, proc_records)
            selected = descendant_identities(records, native_pid, native_known) - {native_pid}
            python_rss = 0
            for pid, child in direct_child_records(controller_pid, proc_records).items():
                if child["name"] == "teavpnd":
                    tree = process_tree_records(pid, {}, proc_records)
                    selected.update(descendant_identities(tree, pid, {}))
                    records.update(tree)
                    native_clients.add((pid, child["started"]))
                elif child["name"] == "python" or child["name"].startswith("python3"):
                    other_python.add((pid, child["started"]))
                    try:
                        python_rss += parse_kib_fields((Path("/proc") / str(pid) / "status").read_text()).get("VmRSS", 0)
                    except OSError:
                        pass
            other_python_rss_peak = max(other_python_rss_peak, python_rss)
            for pid in selected:
                identity = (pid, records[pid]["started"])
                native_processes.add(identity)
                if records[pid]["name"] == "teavpnd" and records[pid]["ppid"] == native_pid:
                    native_workers.add(identity)
                if records[pid]["name"] == "curl":
                    native_curl.add(identity)
        else:
            records = process_tree_records(root_pid, known, proc_records) if root_pid else {}
            selected = descendant_identities(records, root_pid, known) if root_pid else set()
        records.update({pid: item for pid, item in residents.items() if pid not in records})
        result = {"availableKiB": mem.get("MemAvailable"), "samplerRssKiB": 0,
                  "operationRssKiB": 0, "operationPssKiB": None, "residentRssKiB": {}}
        pss_sum, pss_complete = 0, bool(selected)
        # Read the short-lived operation before unrelated resident processes.
        for pid in sorted(selected) + sorted(set(residents) - selected):
            folder = Path("/proc") / str(pid)
            try:
                values = parse_kib_fields((folder / "status").read_text())
                # Re-read stat after status: exclude a PID recycled mid-sample.
                fresh = parse_process_stat((folder / "stat").read_text())
                if not fresh or fresh["started"] != records[pid]["started"]:
                    continue
                rss = values.get("VmRSS", 0)
                if pid == own_pid:
                    result["samplerRssKiB"] = rss
                if pid in selected:
                    result["operationRssKiB"] += rss
                    identity = (pid, fresh["started"])
                    process_maxima[identity] = max(process_maxima.get(identity, 0), values.get("VmHWM", rss))
                    if job["pss"]:
                        try:
                            pss = parse_kib_fields((folder / "smaps_rollup").read_text()).get("Pss")
                        except OSError:
                            pss = None
                        if pss is None:
                            pss_complete = False
                        else:
                            pss_sum += pss
                elif pid != own_pid:
                    label = records[pid]["name"]
                    result["residentRssKiB"][label] = result["residentRssKiB"].get(label, 0) + rss
            except OSError:
                if pid in selected:
                    pss_complete = False
        if job["pss"] and pss_complete:
            result["operationPssKiB"] = pss_sum
        samples.append(result)
        return result

    def drain(fd, prefix):
        # Retain headers only long enough to read CGI Status; bodies are dropped.
        while True:
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                break
            if not data:
                break
            if len(prefix) < 4096 and b"\r\n\r\n" not in prefix:
                prefix += data[:4096 - len(prefix)]
        return prefix

    baseline = snapshot()
    runs = []
    begun = time.monotonic()
    stopped_for_memory = baseline["availableKiB"] is not None and baseline["availableKiB"] < memory_floor_kib
    if stopped_for_memory:
        pass
    elif argv is None:
        while time.monotonic() - begun < job["idleSeconds"]:
            time.sleep(job["interval"])
            current = snapshot()
            if current["availableKiB"] is not None and current["availableKiB"] < memory_floor_kib:
                stopped_for_memory = True
                break
    else:
        for _ in range(job["repetitions"]):
            read_fd, write_fd = os.pipe()
            os.set_blocking(read_fd, False)
            devnull = os.open(os.devnull, os.O_RDWR)
            pid, timed_out, reaped = None, False, False
            prefix = b""
            run_started = time.monotonic()
            usage = None
            try:
                actions = [(os.POSIX_SPAWN_DUP2, devnull, 0),
                           (os.POSIX_SPAWN_DUP2, write_fd, 1),
                           (os.POSIX_SPAWN_DUP2, devnull, 2),
                           (os.POSIX_SPAWN_CLOSE, read_fd)]
                pid = os.posix_spawn(argv[0], argv, env, file_actions=actions, setpgroup=0)
                os.close(write_fd)
                write_fd = None
                known = {}
                while True:
                    current = snapshot(pid, known)
                    prefix = drain(read_fd, prefix)
                    waited, status, usage = os.wait4(pid, os.WNOHANG)
                    if waited:
                        reaped = True
                        break
                    if current["availableKiB"] is not None and current["availableKiB"] < memory_floor_kib:
                        stopped_for_memory = True
                        try:
                            os.killpg(pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        _, status, usage = os.wait4(pid, 0)
                        reaped = True
                        break
                    if time.monotonic() - run_started >= job["timeout"]:
                        timed_out = True
                        try:
                            os.killpg(pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        _, status, usage = os.wait4(pid, 0)
                        reaped = True
                        break
                    time.sleep(job["interval"])
                prefix = drain(read_fd, prefix)
                match = re.search(br"(?:^|\r?\n)Status: ([0-9]{3})(?: |\r?\n)", prefix)
                runs.append({"elapsedMs": round((time.monotonic() - run_started) * 1000, 2),
                             "exitCode": os.waitstatus_to_exitcode(status), "timedOut": timed_out,
                             "httpStatus": int(match[1]) if match else None,
                             "directChildWait4MaxRssKiB": int(usage.ru_maxrss)})
            finally:
                if pid is not None and not reaped:
                    # The leader is still our unreaped child, so its PID cannot
                    # have been reused for an unrelated process group.
                    try:
                        os.killpg(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    os.waitpid(pid, 0)
                os.close(read_fd)
                if write_fd is not None:
                    os.close(write_fd)
                os.close(devnull)
            if stopped_for_memory:
                break
    snapshot()
    available = [s["availableKiB"] for s in samples if s["availableKiB"] is not None]
    pss_values = [s["operationPssKiB"] for s in samples if s["operationPssKiB"] is not None]
    resident_labels = {name for sample in samples for name in sample["residentRssKiB"]}
    peak_rss = max(s["operationRssKiB"] for s in samples)
    report = {"version": 1, "operation": job["operation"], "readOnly": job["operation"] != "worker-probe",
            "configurationUnchanged": True, "updatesRuntimeHealth": job["operation"] == "worker-probe",
            "processDiscovery": "task-children" if proc_children_available else
                "proc-exe-ppid-fallback" if native_pid else "proc-ppid-fallback",
            "memoryFloorKiB": memory_floor_kib, "stoppedForLowMemory": stopped_for_memory,
            "sampleIntervalMs": job["interval"] * 1000, "maximumSampleGapMs": round(maximum_gap * 1000, 2),
            "sampleCount": len(samples), "durationSeconds": round(time.monotonic() - begun, 3),
            "baselineMemAvailableKiB": baseline["availableKiB"],
            "minimumMemAvailableKiB": min(available) if available else None,
            "observedMemAvailableDeclineKiB": max(0, baseline["availableKiB"] - min(available))
                if available and baseline["availableKiB"] is not None else None,
            "operationTreeMemoryObserved": peak_rss > 0,
            "sampledOperationTreePeakRssKiB": peak_rss if peak_rss or job["operation"] == "idle" else None,
            "sampledOperationTreePeakPssKiB": max(pss_values) if pss_values else None,
            "largestObservedProcessVmHwmKiB": max(process_maxima.values(), default=0),
            "observedOperationProcesses": len(process_maxima),
            "samplerPeakRssKiB": max(s["samplerRssKiB"] for s in samples),
            "residentPeakRssKiB": {name: max(s["residentRssKiB"].get(name, 0) for s in samples)
                                   for name in sorted(resident_labels)},
            "runs": runs,
            "limits": ["Tree RSS/PSS is sampled and may miss shorter peaks or descendants.",
                       "RSS sums include shared pages more than once; wait4 high-water covers the direct child only and may include inherited launcher memory before exec.",
                       "The Python sampler is transient, separately reported and excluded from operation RSS/PSS.",
                       "System MemAvailable also changes with unrelated network traffic and caches."]}
    if native_pid:
        report["scheduledNative"] = {"workersObserved": len(native_workers), "clientsObserved": len(native_clients),
                                     "curlChildrenObserved": len(native_curl), "processesObserved": len(native_processes),
                                     "healthBefore": health_before, "healthAfter": health(),
                                     "backgroundPythonWorkersObserved": len(other_python),
                                     "backgroundPythonDirectPeakRssKiB": other_python_rss_peak,
                                     "triggeredProbe": False, "wroteWorkerMailbox": False}
        report["limits"].append("Native scheduled RAM excludes the resident daemon/controller; overlapping Python workers are reported separately.")
    return report


def remote_source(job):
    validate_job(job)
    functions = (parse_kib_fields, parse_process_stat, descendant_identities, all_process_records, process_tree_records, direct_child_records,
                 validate_job, operation_spec, remote_profile)
    return ("\n".join(inspect.getsource(function) for function in functions)
            + "\nimport json\nprint(json.dumps(remote_profile(" + repr(job) + ")))\n").encode()


def session_control(action, value):
    """Only a temporary rpcd session is modified; password travels over stdin."""
    import json
    import re
    import subprocess
    if action == "create":
        payload = {"username": "root", "password": value, "timeout": 120}
        method = "login"
    elif action == "destroy" and re.fullmatch("[a-f0-9]{32}", value or ""):
        payload, method = {"ubus_rpc_session": value}, "destroy"
    else:
        raise ValueError("unsupported_session_action")
    # ubus CLI expects JSON as argv, which would expose the password through
    # /proc/cmdline. Native ucode reads the private request from stdin instead.
    script = ("import {connect} from 'ubus'; import * as fs from 'fs'; "
              "let request=json(fs.readfile('/dev/stdin')); let conn=connect(null,2); "
              "let reply=conn.call('session',request.method,request.data); conn.disconnect(); printf('%J',reply);")
    result = subprocess.run(["/usr/bin/ucode", "-e", script], input=json.dumps({"method": method, "data": payload}),
                            text=True, capture_output=True, timeout=10)
    if result.returncode:
        raise ValueError("temporary_session_failed")
    if action == "destroy":
        return {"destroyed": True}
    sid = json.loads(result.stdout).get("ubus_rpc_session")
    if not isinstance(sid, str) or not re.fullmatch("[a-f0-9]{32}", sid):
        raise ValueError("temporary_session_failed")
    return {"session": sid}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operation", choices=OPERATIONS, action="append")
    parser.add_argument("--host", choices=("192.168.32.1", "192.168.33.1"), default="192.168.33.1")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--interval-ms", type=float, default=20)
    parser.add_argument("--timeout", type=float, default=5)
    parser.add_argument("--idle-seconds", type=float, default=2)
    parser.add_argument("--observe-native-seconds", type=float, default=25)
    parser.add_argument("--pss", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    operations = args.operation or ["idle", "bootstrap", "native-status", "legacy-status", "native-vpn", "portal-status", "worker-probe"]
    # Validate every operation before reading credentials or touching the network.
    for operation in operations:
        validate_job({"operation": operation, "repetitions": args.repetitions,
                      "interval": args.interval_ms / 1000, "timeout": args.timeout,
                      "idleSeconds": args.observe_native_seconds if operation == "native-scheduled" else args.idle_seconds, "pss": args.pss,
                      "session": "0" * 32 if operation in ("native-status", "native-vpn", "legacy-status") else ""})
    from reflash_pilot import DEFAULT_PIN, DEFAULT_CARD, pinned_connect, python_call
    from update_network_split import private_write, read_password, remote
    transport, sid = None, None
    try:
        transport = pinned_connect(DEFAULT_PIN, DEFAULT_CARD, host=args.host, postboot=True)
        if any(operation in ("native-status", "native-vpn", "legacy-status") for operation in operations):
            sid = json.loads(remote(transport, "/usr/bin/python3 -", python_call(session_control, "create", read_password(DEFAULT_CARD))))["session"]
        reports = []
        for operation in operations:
            job = {"operation": operation, "repetitions": args.repetitions, "interval": args.interval_ms / 1000,
                   "timeout": args.timeout,
                   "idleSeconds": args.observe_native_seconds if operation == "native-scheduled" else args.idle_seconds, "pss": args.pss,
                   "session": sid if operation in ("native-status", "native-vpn", "legacy-status") else ""}
            reports.append(json.loads(remote(transport, "/usr/bin/python3 -", remote_source(job))))
        report = {"version": 1, "configurationUnchanged": True, "firmwareFlashed": False, "reports": reports}
        encoded = json.dumps(report, ensure_ascii=False, indent=2).encode()
        if args.output:
            private_write(args.output, encoded)
        print(encoded.decode())
        return 0
    except Exception:
        # A subprocess/SSH exception may contain private stderr or command text.
        print("Memory measurement failed; private diagnostics and credentials were not printed.")
        return 1
    finally:
        if transport:
            try:
                if sid:
                    remote(transport, "/usr/bin/python3 -", python_call(session_control, "destroy", sid))
            except Exception:
                pass  # The short-lived session expires independently too.
            finally:
                transport.close()


if __name__ == "__main__":
    raise SystemExit(main())
