"""Differential fixtures against the existing Python worker's actual policy.

Set TEAVPND_POLICY_FIXTURE to a locally runnable C fixture executable, or emit
one bounded JSON batch and compare the native router's reply with --check-output.
No fixture contains real credentials and no test mutates a running router.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
from datetime import datetime, timezone
import importlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

FIRMWARE = Path(__file__).resolve().parents[3]
LIB = FIRMWARE / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(LIB))
core = importlib.import_module("core")
portal = importlib.import_module("portal")
worker = importlib.import_module("worker")
NOW = 1800000000.25


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def base():
    return {"now": NOW, "settings": {"enabled": True, "country": "NL", "bypass_domains": []},
            "device": {"access_token": "fixture-only-not-a-real-token"},
            "lease": {"country": "NL", "valid_until": timestamp(NOW + 300)},
            "cloud": {"subscription": {"status": "active"}, "config_country": "NL", "refresh_at": NOW + 200},
            "runtime": {"version": 1, "fingerprint": "fixture-generation", "nextFleetAt": NOW + 40},
            "fleet": {"registered": True}, "pair": {}}


def fixtures():
    values = []

    def add(name, mutate=None):
        value = base()
        if mutate:
            mutate(value)
        value["name"] = name
        values.append(value)

    add("paid")
    for seconds in (-1, 0, 0.0001, 959.9999, 960, 960.0001, 1200):
        add(f"lease-bound-{seconds}", lambda v, seconds=seconds: v["lease"].update(valid_until=timestamp(NOW + seconds)))
    for invalid in (None, False, 123, "", "invalid", "2027-02-30T00:00:00Z", "2027-01-15T08:00:00", "2027-01-15T24:00:00Z"):
        add(f"lease-invalid-{invalid}", lambda v, invalid=invalid: v["lease"].update(valid_until=invalid))
    for country in ("DE", None, "", 1):
        add(f"country-{country}", lambda v, country=country: v["lease"].update(country=country))
    for rejected in ("revoked", "denied", "unknown"):
        add(f"cloud-{rejected}", lambda v, rejected=rejected: v["cloud"].update(access_rejected=rejected))
    for status in ("unpaid", "active", "unknown", None):
        for expiry in (None, "invalid", timestamp(NOW - 1), timestamp(NOW), timestamp(NOW + 0.1)):
            add(f"subscription-{status}-{expiry}", lambda v, status=status, expiry=expiry:
                v["cloud"].update(subscription={"status": status, "expires_at": expiry}))
    add("unpaired", lambda v: v.update(device={}))
    add("unpaired-expired", lambda v: v.update(device={}, lease={}))
    add("empty-cloud", lambda v: v.update(cloud={}))
    add("empty-runtime", lambda v: v.update(runtime={}))
    add("wrong-runtime-version", lambda v: v.update(runtime={"version": 2, "retryApplyAt": NOW - 2}))
    add("no-fleet", lambda v: v.update(fleet={}))
    for retry in (None, False, NOW - 10, 0, NOW + 100, "invalid"):
        add(f"retry-{retry}", lambda v, retry=retry: v["runtime"].update(retryApplyAt=retry))
    for cloud_retry in (None, False, NOW - 1, 0, NOW + 500, "invalid"):
        add(f"cloud-retry-{cloud_retry}", lambda v, cloud_retry=cloud_retry: v["runtime"].update(cloudRetryAt=cloud_retry))
    for direct in (False, True):
        add(f"disabled-{direct}", lambda v, direct=direct: v["settings"].update(enabled=False, allow_vpn_direct=direct))
        add(f"unpaired-disabled-{direct}", lambda v, direct=direct:
            (v["settings"].update(enabled=False, allow_vpn_direct=direct), v.update(device={}, lease={})))
    for expires, poll in ((NOW + 600, NOW + 5), (NOW - 1, NOW + 5), (NOW + 600, 0), (NOW + 600, None)):
        add(f"pair-{expires}-{poll}", lambda v, expires=expires, poll=poll:
            v.update(device={"device_code": "fixture-only-pair-code", "expires_at": expires}, pair={"next_poll": poll}))
    for changed in ("same", "country", "disabled", "lease-renewal", "lease-deleted", "generation", "revoked", "unpaired", "bypass"):
        def mutate(v, changed=changed):
            v["after"] = copy.deepcopy(v)
            after = v["after"]
            if changed == "country": after["settings"]["country"] = "DE"
            if changed == "disabled": after["settings"]["enabled"] = False
            if changed == "lease-renewal": after["lease"]["valid_until"] = timestamp(NOW + 600)
            if changed == "lease-deleted": after["lease"] = {}
            if changed == "generation": after["runtime"]["fingerprint"] = "new-generation"
            if changed == "revoked": after["cloud"]["access_rejected"] = "revoked"
            if changed == "unpaired": after["device"] = {}
            if changed == "bypass": after["settings"]["bypass_domains"] = ["example.test"]
        add(f"late-result-{changed}", mutate)
    for date in ("2027-01-15T08:00:00Z", "2027-01-15T11:00:00+03:00", "2027-01-15T03:00:00-05:00",
                 "2027-01-15T08:00:00.25Z", "2027-01-15T08:00:00.123456+00:00", "2028-02-29T00:00:00Z",
                 "2027-02-29T00:00:00Z", "2027-01-15T08:00:00+24:00", "2027-01-15T08:00:60Z",
                 "2027-01-15T08:00:00Zjunk", "2027-01-15T08:00:00", None, False, 123):
        add(f"date-{date}", lambda v, date=date: v.update(timestamp=date))
    for identity in ("boot-1:123.5:9", "x" * 192, "x" * 193, "", "id\nlog", "id/../path", "id\u0000hidden", "тест"):
        add(f"id-{identity!r}", lambda v, identity=identity: v.update(workerId=identity))
    return values


@contextlib.contextmanager
def python_snapshot(value):
    config = {**core.DEFAULT_SETTINGS, **value.get("settings", {})}
    runtime = value.get("runtime", {})
    runtime = runtime if runtime.get("version") == 1 else {"version": 1}
    mapping = {"lease.json": value.get("lease", {}), "device.json": value.get("device", {}),
               "cloud.json": value.get("cloud", {}), "runtime-state.json": runtime,
               "pair-poll.json": value.get("pair", {}), "fleet.json": value.get("fleet", {})}
    with (patch.object(core, "settings", return_value=config), patch.object(core, "lock", side_effect=lambda *_: contextlib.nullcontext()),
          patch.object(core, "read_json", side_effect=lambda path, *_: copy.deepcopy(mapping.get(Path(path).name, {}))),
          patch.object(worker.time, "time", return_value=value["now"])):
        yield config, value.get("lease", {}), runtime


def expected(value):
    with python_snapshot(value) as (config, lease, runtime):
        output = {"validLease": bool(worker.valid_lease(config, lease)),
                  "portalRequired": portal.intent(config, lease)["enabled"],
                  "confirmedNoAccess": worker.confirmed_no_access(value.get("cloud", {})),
                  "deadlines": worker.deadlines("probe"),
                  "timestamp": core.timestamp(value.get("timestamp"))}
        identity = value.get("workerId", "fixture-1")
        output["workerIdValid"] = bool(re.fullmatch(r"[A-Za-z0-9:._-]{1,192}", identity))
        output["deadlines"]["workerId"] = identity
        if not output["workerIdValid"]:
            output["deadlines"] = None
    if "after" in value:
        with python_snapshot({**value["after"], "now": value["now"]}) as (after_config, after_lease, after_runtime):
            output["unchanged"] = bool(runtime.get("fingerprint") == after_runtime.get("fingerprint")
                and config == after_config and lease == after_lease and worker.valid_lease(after_config, after_lease))
    return output


def check_batch(outputs, values=None):
    values = fixtures() if values is None else values
    if len(outputs) != len(values):
        raise AssertionError(f"Expected {len(values)} native fixtures, got {len(outputs)}")
    test = unittest.TestCase()
    for value, output in zip(values, outputs):
        test.assertEqual(output, expected(value), msg=value["name"])
    return len(values)


class PolicyContractTests(unittest.TestCase):
    def test_reference_fixtures_cover_revocation_expiry_and_late_results(self):
        values = fixtures()
        self.assertGreaterEqual(len(values), 100)
        for value in values:
            with self.subTest(name=value["name"]):
                output = expected(value)
                if value["name"] in ("cloud-revoked", "cloud-denied", "unpaired", "lease-bound-0"):
                    self.assertFalse(output["validLease"])
                self.assertNotIn("fixture-only-not-a-real-token", json.dumps(output))

    @unittest.skipUnless(os.environ.get("TEAVPND_POLICY_FIXTURE"), "native C fixture executable not configured")
    def test_native_policy_matches_existing_python(self):
        value = subprocess.run([os.environ["TEAVPND_POLICY_FIXTURE"]], input=json.dumps(fixtures()), text=True,
                               capture_output=True, timeout=10, check=True)
        check_batch(json.loads(value.stdout))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--emit-fixtures", action="store_true")
    parser.add_argument("--check-output", type=Path)
    arguments, other = parser.parse_known_args()
    if arguments.emit_fixtures:
        print(json.dumps(fixtures()))
    elif arguments.check_output:
        print(f"Verified {check_batch(json.loads(arguments.check_output.read_text()))} native C policy fixtures")
    else:
        unittest.main(argv=[sys.argv[0], *other])
