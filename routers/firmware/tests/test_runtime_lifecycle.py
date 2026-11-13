"""Lease and native CGI regressions; --emit-ucode is safe on the target."""
from datetime import datetime, timezone
import importlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(LIB))
engine = importlib.import_module("engine")
api = importlib.import_module("api")


def gate_fixture():
    body = re.sub(r"^import .*?;\n", "", (LIB / "xray-gate.uc").read_text(), flags=re.M)
    body = body.replace("exit(", "return (")
    return r'''
const sha256 = require('digest').sha256;
const time = () => 1800000000;
let files = {};
let modes = {};
let owners = {};
const fs = {
    stat: path => files[path] == null ? null : {type:'file',uid:owners[path] ?? 0,mode:modes[path] ?? 0o600},
    readfile: path => files[path]
};
function runGate() {
''' + body + r'''
}
function baseline() {
    files = {}; modes = {}; owners = {};
    files['/etc/teavpn/settings.json'] = sprintf('%J', {enabled:true,country:'nl'});
    files['/tmp/teavpn/lease.json'] = sprintf('%J', {country:'nl',valid_until:'2027-01-15T08:05:00.250000Z'});
    files['/tmp/teavpn/xray.json'] = sprintf('%J', {outbounds:[{tag:'fixture'}]});
    files['/tmp/teavpn/runtime-state.json'] = sprintf('%J', {fingerprint:'fixture',configCountry:'nl',
        leaseExpiresAt:1800000300.25,xrayFileDigest:sha256(files['/tmp/teavpn/xray.json'])});
}
let count = 0;
function check(want, message) { assert(runGate() == want, message); count++; }
baseline(); check(0,'valid current server lease');
files['/tmp/teavpn/lease.json'] = sprintf('%J',{country:'nl',valid_until:'2027-01-15T11:05:00.250000+03:00'});check(0,'timezone/fraction');
baseline();files['/etc/teavpn/settings.json']='{"enabled":false,"country":"nl"}';check(1,'disabled');
baseline();files['/etc/teavpn/settings.json']='{"enabled":true,"country":"de"}';check(1,'country changed');
baseline();files['/tmp/teavpn/xray.json']='{}';check(1,'config bytes changed');
baseline();delete files['/tmp/teavpn/runtime-state.json'];check(1,'no validated metadata');
baseline();modes['/tmp/teavpn/lease.json']=0o644;check(1,'public lease refused');
baseline();owners['/tmp/teavpn/xray.json']=1000;check(1,'foreign config owner');
baseline();files['/tmp/teavpn/lease.json']='{"country":"nl","valid_until":"2027-01-15T07:59:59Z"}';check(1,'expired');
baseline();files['/tmp/teavpn/lease.json']='{"country":"nl","valid_until":"2027-01-15T09:00:00Z"}';check(1,'unbounded lease');
baseline();files['/tmp/teavpn/xray.json']='invalid';check(1,'invalid config json');
printf('%d gate assertions passed\n',count);
'''


class RuntimeLifecycleTests(unittest.TestCase):
    def test_kernel_lease_gates_requests_and_existing_xray_replies(self):
        value = engine.nft_rules("br-teavpn", True, 12.5)
        self.assertIn('"br-teavpn" timeout 12500ms', value)
        self.assertIn('iifname @live_vpn', value)
        self.assertLess(value.index('th dport 53 meta mark'), value.index('iifname "br-teavpn" meta nfproto ipv4 meta l4proto { tcp, udp } th dport 53 drop'))
        self.assertIn('type filter hook output', value)
        self.assertLess(value.index('oifname @live_vpn return'), value.index('fib saddr type local return'))
        self.assertIn('oifname "br-teavpn" meta nfproto { ipv4, ipv6 } counter drop', value)
        self.assertNotIn('br-lan', value)
        self.assertNotIn('flush ruleset', value)
        blocked = engine.nft_rules("br-teavpn", False)
        self.assertNotIn('tproxy', blocked)
        self.assertIn('hook output', blocked)

    def test_lease_timeout_must_be_positive_bounded_and_numeric(self):
        for seconds in (0, -1, 961, True, "15", float('nan'), float('inf')):
            with self.subTest(seconds=seconds), self.assertRaises(engine.Error):
                engine.nft_rules("br-teavpn", True, seconds)

    def test_cgi_poll_dispatches_to_native_reader_and_mutations_to_python(self):
        source = (LIB.parents[2] / "www/cgi-bin/teavpn").read_text()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('ucode', 'python3'):
                path = root / name
                path.write_text('#!/bin/sh\nprintf "%s\\n" "' + name + '" "$@"\n')
                path.chmod(0o755)
                source = source.replace('/usr/bin/' + name, str(path))
            for method, path, expected in [('GET','/status','ucode'),('GET','/vpn','ucode'),
                                            ('GET','/bootstrap','python3'),('POST','/vpn','python3')]:
                result = subprocess.run(['/bin/sh'], input=source, text=True, capture_output=True,
                                        env={**os.environ,'REQUEST_METHOD':method,'PATH_INFO':path},timeout=3)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines()[0], expected)

    def test_only_successful_mutation_routes_schedule_controller_work(self):
        with patch.object(api, "command") as command, patch.object(api, "write_json") as write:
            api.notify_controller({'REQUEST_METHOD':'GET','PATH_INFO':'/status'})
            api.notify_controller({'REQUEST_METHOD':'POST','PATH_INFO':'/login'})
            command.assert_not_called()
            write.assert_not_called()
            api.notify_controller({'REQUEST_METHOD':'POST','PATH_INFO':'/devices'})
            self.assertEqual(command.call_args.args[0][:6], ['ubus','-t','2','call','teavpn','changed'])
            self.assertEqual(command.call_args.kwargs['timeout'],3)
            self.assertEqual(write.call_args.args[0].name,'changed-devices.json')

    @unittest.skipUnless(shutil.which(os.environ.get('UCODE','ucode')), 'Native ucode fixture emitted for target')
    def test_native_xray_gate(self):
        result = subprocess.run([os.environ.get('UCODE','ucode'),'-S','-'], input=gate_fixture(),
                                text=True,capture_output=True,timeout=5)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('11 gate assertions passed',result.stdout)


if __name__ == '__main__':
    if '--emit-ucode' in sys.argv:
        print(gate_fixture())
    else:
        unittest.main()
