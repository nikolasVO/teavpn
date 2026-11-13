"""Native public portal intent fixtures with no router or network mutations."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from test_readhotpath import module_source


def native_fixture():
    return r'''
let assertions = 0;
function check(value, message) { assert(value, message); assertions++; }
let files = {}, modes = {};
const time = () => 1800000000;
const clock = () => [100, 0];
const fs = {
    readfile: (path, limit) => files[path] == null ? null : substr(files[path], 0, limit || length(files[path])),
    mkdir: path => true,
    chmod: (path, mode) => { modes[path] = mode; return true; },
    open: (path, mode, perm) => { modes[path] = perm; return {
        write: data => { files[path] = data; return length(data); }, close: () => true}; },
    rename: (a, b) => { files[b] = files[a]; delete files[a]; modes[b] = modes[a]; return true; },
    unlink: path => { delete files[path]; return true; }
};
const rtnl = {const: {RTM_GETNEIGH: 30, NLM_F_DUMP: 768}, request: () => []};
''' + module_source('state.uc') + r'''
let defaults = {website_url: 'https://teavpn.cc/account'};
let context = {config: {}, device: {}, cached: {}, runtime: {}, lease: {}};
let wifi = {Vpn5g: {section: 'vpn5', value: {ssid: 'My custom VPN'}}};
let network = {'ipv4-address': [{address: '192.168.75.1', mask: 25}]};
function notice() { return portal_public(defaults, context, wifi, network); }
let value = notice();
check(value.required && value.reason == 'unpaired', 'factory split network requires pairing');
check(value.gateway == '192.168.75.1' && value.prefixLength == 25, 'actual ubus address and prefix');
check(value.portalUrl == 'http://192.168.75.1:2080/' && value.actionUrl == 'http://192.168.75.1/teavpn/', 'unpaired local admin action');
check(value.ssid == 'My custom VPN', 'actual VPN SSID');
context.config.allow_vpn_direct = true;
check(!notice().required, 'explicit disabled direct mode has no portal');
context.config.enabled = true;
check(notice().required, 'enabled VPN overrides direct fallback flag');
context.device = {access_token: 'PRIVATE-TOKEN', id: 'PRIVATE-ID'};
context.cached.subscription = {status: 'unpaid'};
value = notice();
check(value.required && value.reason == 'unpaid' && value.actionUrl == defaults.website_url, 'unpaid renewal action');
context.cached.subscription = {status: 'active', expires_at: '2020-01-01T00:00:00Z'};
check(notice().required && notice().reason == 'expired', 'confirmed expiry');
context.cached.subscription = {status: 'active', plan_code: 'max_forever'};
context.cached.error = 'unavailable';
value = notice();
check(!value.required && value.reason == 'offline', 'paid service failure never claims unpaid');
context.cached.subscription.expires_at = '2030-01-01T00:00:00Z';
context.runtime.connected = true;
context.runtime.checked_at = time();
check(!notice().required && notice().reason == 'ready', 'paid connected portal removed');
context.cached.access_rejected = 'revoked';
check(notice().required && notice().reason == 'revoked', 'rejected token beats stale paid cache');
context.cached.access_rejected = 'denied';
check(notice().required && notice().reason == 'revoked', 'entitlement rejection captured');
delete context.cached.access_rejected;
delete context.cached.error;
context.cached.subscription = {};
check(notice().required && notice().reason == 'unknown', 'never seen subscription stays unknown');
context.cached.error = 'offline';
check(notice().required && notice().reason == 'offline', 'unverified unavailable state honest');
context.config.country = 'nl';
context.lease = {country: 'nl', valid_until: utc_timestamp(time() + 300)};
check(!notice().required, 'verified live lease is not falsely unpaid');
context.lease.country = 'de';
check(notice().required, 'wrong country lease not authority');
context.lease.country = 'nl';
context.lease.valid_until = utc_timestamp(time() + 3600);
check(notice().required, 'unbounded lease not authority');
context.lease = {};
context.cached = {subscription: {status: 'active', expires_at: 'not-a-time'}};
check(notice().required && notice().reason == 'unknown', 'malformed date not false expiry');
check(vpn_public(defaults, context).subscription.status == 'unknown', 'malformed date cannot claim expired in admin status');
defaults.website_url = 'javascript:alert(1)';
check(notice().actionUrl == 'https://teavpn.cc', 'unsafe renewal URL replaced');
defaults.website_url = 'https://user:password@example.test/';
check(notice().actionUrl == 'https://teavpn.cc', 'renewal URL cannot export credentials');
defaults.website_url = 'https://example.test/\r\nInjected:yes';
check(notice().actionUrl == 'https://teavpn.cc', 'renewal header controls rejected');
network = {'ipv4-address': [{address: '0.0.0.0', mask: 24}]};
check(notice().gateway == null && notice().portalUrl == null, 'missing gateway never hardcoded');
network = {'ipv4-address': [{address: '192.168.75.1', mask: 99}]};
check(notice().gateway == null, 'invalid prefix ignored');
network = {'ipv4-address': [{address: '192.168.75.1', mask: 25}]};
value = notice();
publish('portal', value, 100);
let snapshot = json(files['/tmp/teavpn/public-portal.json']);
check(snapshot.version == 1 && snapshot.sampledAt == 100 && snapshot.data.required, 'atomic bounded snapshot contract');
check(modes['/tmp/teavpn/public-portal.json'] == 0o600 && modes['/tmp/teavpn'] == 0o700, 'private snapshot permissions');
check(index(files['/tmp/teavpn/public-portal.json'], 'PRIVATE') < 0, 'public notice excludes identity secrets');
context.device = {device_code: 'PRIVATE-PAIR-CODE', user_code: 'ABCD-EFGH', expires_at: time() + 300};
let vpn = vpn_public(defaults, context);
check(vpn.pairing.expiresAt == '2027-01-15T08:05:00Z' && vpn.pairing.userCode == 'ABCD-EFGH', 'pending pairing snapshot has native UTC timestamp');
context.config = {};
wifi = {};
check(!notice().required, 'legacy ordinary LAN never gets subscription portal');
files['/etc/teavpn/defaults.json'] = sprintf('%J', {website_url: 'https://teavpn.cc'});
files['/etc/teavpn/settings.json'] = sprintf('%J', {enabled: true, country: 'nl'});
files['/etc/teavpn/device.json'] = '{}';
files['/tmp/teavpn/cloud.json'] = '{}';
const conn = {call: (name, method, payload) => {
    if (name == 'network.interface.teavpn') return network;
    if (name == 'uci') return {values: {
        radio1: {'.type': 'wifi-device', band: '5g'},
        vpn5: {'.type': 'wifi-iface', mode: 'ap', device: 'radio1', network: 'teavpn', ssid: 'Custom VPN'}
    }};
    return {};
}};
refresh(conn, 'startup');
snapshot = json(files['/tmp/teavpn/public-portal.json']);
check(snapshot.data.required && snapshot.data.reason == 'unpaired' && snapshot.data.gateway == '192.168.75.1', 'controller refresh publishes actual portal alongside status');
network = {'ipv4-address': [{address: '192.168.88.1', mask: 24}]};
refresh(conn, 'change');
snapshot = json(files['/tmp/teavpn/public-portal.json']);
check(snapshot.data.portalUrl == 'http://192.168.88.1:2080/' && snapshot.data.prefixLength == 24, 'network change replaces gateway without static subnet');
printf('native_portal_state_assertions=%d\n', assertions);
'''


class PortalStateTests(unittest.TestCase):
    def test_native_subscription_and_snapshot_fixtures(self):
        runtime = os.environ.get('UCODE') or shutil.which('ucode')
        if not runtime:
            self.skipTest('ucode is unavailable locally; emit fixture for target interpreter')
        result = subprocess.run([runtime, '-'], input=native_fixture(), text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('native_portal_state_assertions=31', result.stdout)


if __name__ == '__main__':
    if '--emit-ucode' in sys.argv:
        print(native_fixture())
    else:
        unittest.main()
