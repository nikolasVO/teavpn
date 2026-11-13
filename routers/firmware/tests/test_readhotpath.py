"""Native ucode fixtures; optionally UCODE=/path/to/ucode for local execution.

`python test_readhotpath.py --emit-ucode` produces the same isolated fixture
program for the target interpreter. Its fs/ubus/netlink are in-memory fakes;
it never changes the target router or reads credentials.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'package/files/usr/lib/teavpn'


def module_source(name):
    source = (SOURCE / name).read_text()
    source = re.sub(r'^import .*?;\n', '', source, flags=re.M)
    return source.replace('export function ', 'function ')


def native_fixture():
    state = module_source('state.uc')
    reader = module_source('read-api.uc').split('/* CGI entrypoint.', 1)[0]
    return r'''
let assertions = 0;
function check(condition, message) { assert(condition, message); assertions++; }
{
let files = {};
let modes = {};
let test_now = 100;
const clock = () => [test_now, 0];
const time = () => 1800000000;
const fs = {
    readfile: (path, limit) => files[path] == null ? null : substr(files[path], 0, limit || length(files[path])),
    mkdir: path => true,
    chmod: (path, mode) => { modes[path] = mode; return true; },
    open: (path, mode, perm) => { modes[path] = perm; return {
        write: data => { files[path] = data; return length(data); }, close: () => true}; },
    rename: (a, b) => { files[b] = files[a]; delete files[a]; modes[b] = modes[a]; return true; },
    unlink: path => { delete files[path]; return true; }
};
let neighbors = [];
const rtnl = {const: {RTM_GETNEIGH: 30, NLM_F_DUMP: 768, NUD_FAILED: 32, NUD_INCOMPLETE: 1,
    NUD_REACHABLE: 2, NUD_DELAY: 8, NUD_PROBE: 16, NUD_PERMANENT: 128}, request: () => neighbors};
let calls = [];
let wan = {up: true, proto: 'pppoe', l3_device: 'pppoe-wan', 'ipv4-address': [{address: '10.1.2.3'}],
    route: [{target: '0.0.0.0', mask: 0, nexthop: '10.1.2.1'}], 'dns-server': ['1.1.1.1']};
let wireless = {
    radio0: {'.type': 'wifi-device', band: '2g'}, radio1: {'.type': 'wifi-device', band: '5g'},
    direct2: {'.type': 'wifi-iface', mode: 'ap', device: 'radio0', network: 'lan', ssid: 'tea_2.4', encryption: 'psk2', key: 'secret-2g'},
    direct5: {'.type': 'wifi-iface', mode: 'ap', device: 'radio1', network: ['lan'], ssid: 'tea_5', encryption: 'psk2', key: 'secret-5g'},
    vpn5: {'.type': 'wifi-iface', mode: 'ap', device: 'radio1', network: 'teavpn', ssid: 'teavpn_5', encryption: 'psk2', key: 'secret-vpn'}
};
const conn = {call: (name, method, payload) => {
    push(calls, name + '.' + method);
    if (name == 'network.interface.wan') return wan;
    if (name == 'network.interface.lan') return {l3_device: 'br-lan'};
    if (name == 'network.interface.teavpn') return {l3_device: 'br-teavpn'};
    if (name == 'uci') return {values: wireless};
    if (name == 'network.wireless') return {radio1: {interfaces: [{section: 'vpn5', ifname: 'phy1-ap0'}]}};
    if (name == 'hostapd.phy1-ap0') return {clients: {'02:11:22:33:44:55': {assoc: true}}};
    return {};
}};
''' + state + r'''
files['/proc/uptime'] = '100.20 99.11';
files['/etc/teavpn/defaults.json'] = sprintf('%J', {model: 'Test Router', version: '1.0', website_url: 'https://example.test'});
files['/etc/teavpn/settings.json'] = sprintf('%J', {enabled: true, country: 'nl', bypass_domains: ['example.test']});
files['/etc/teavpn/device.json'] = sprintf('%J', {id: '11111111-1111-1111-1111-111111111111', access_token: 'PRIVATE-TOKEN'});
files['/tmp/teavpn/cloud.json'] = sprintf('%J', {subscription: {status: 'active', plan_code: 'max_forever', label: 'MAX'},
    countries: [{code: 'nl', name: 'Netherlands', credential: 'COUNTRY-PRIVATE'}], config: {uuid: 'CONFIG-PRIVATE'}});
files['/tmp/teavpn/status.json'] = sprintf('%J', {connected: true, checked_at: time()});
files['/tmp/dhcp.leases'] = sprintf('%d 02:11:22:33:44:55 192.168.33.2 MacBook *\n', time() + 600);
files['/etc/teavpn/devices.json'] = sprintf('%J', {version: 1, devices: {
    '02:11:22:33:44:55': {name: 'My Mac', internetBlocked: false, allowedWifi: ['Vpn5g']},
    '02:aa:bb:cc:dd:ee': {name: 'Offline', internetBlocked: true, allowedWifi: []}}});
neighbors = [{dev: 'br-teavpn', state: 2, lladdr: '02:11:22:33:44:55', dst: '192.168.33.2'},
    {dev: 'br-teavpn', state: 2, lladdr: '02:11:22:33:44:55', dst: 'fe80::2'},
    {dev: 'br-teavpn', state: 32, lladdr: '02:ff:ff:ff:ff:ff', dst: '192.168.33.3'},
    {dev: 'pppoe-wan', state: 2, lladdr: '02:ff:ff:ff:ff:01', dst: '10.1.2.1'}];
files['/sys/class/net/pppoe-wan/statistics/rx_bytes'] = '1000000';
files['/sys/class/net/pppoe-wan/statistics/tx_bytes'] = '100000';
refresh(conn, 'startup');
let snapshot = json(files['/tmp/teavpn/public-status.json']);
let status = snapshot.data;
check(status.router.online && status.router.wanKnown && status.router.wanProtocol == 'pppoe', 'PPPoE status');
check(status.wifi.splitConfigured && status.wifi.ssidVpn5g == 'teavpn_5', 'three WiFi roles');
check(status.wifi.hasPassword2g && status.wifi.hasPasswordVpn5g, 'private key presence only');
check(length(status.devices) == 2, 'inventory dedup plus offline policies');
let current = filter(status.devices, d => d.name == 'My Mac')[0];
check(current.ip == '192.168.33.2' && length(current.ips) == 2, 'IPv4 preferred, IPv6 retained');
check(current.wifiRole == 'Vpn5g' && current.online, 'exact hostapd role');
check(length(current.allowedWifi) == 1 && current.allowedWifi[0] == 'Vpn5g', 'device policy copied');
check(filter(status.devices, d => d.name == 'Offline')[0].internetBlocked, 'offline restriction retained');
check(!status.router.traffic.available && status.router.traffic.downloadMbps == null, 'traffic warmup unknown');
check(modes['/tmp/teavpn'] == 0o700 && modes['/tmp/teavpn/public-status.json'] == 0o600, 'private atomic snapshots');
check(files['/tmp/teavpn/public-status.json.new'] == null, 'no unfinished snapshot');
let vpn = json(files['/tmp/teavpn/public-vpn.json']).data;
check(vpn.connected && vpn.subscription.status == 'lifetime' && vpn.pairing.paired, 'VPN lifetime snapshot');
check(index(files['/tmp/teavpn/public-status.json'], 'secret-') < 0 && index(files['/tmp/teavpn/public-vpn.json'], 'PRIVATE') < 0, 'no credentials in public snapshots');
let before_calls = length(calls);
test_now += 5;
files['/sys/class/net/pppoe-wan/statistics/rx_bytes'] = '2250000';
files['/sys/class/net/pppoe-wan/statistics/tx_bytes'] = '225000';
refresh(conn, 'timer');
status = json(files['/tmp/teavpn/public-status.json']).data;
check(length(calls) == before_calls + 1, 'timer reuses cached WiFi and inventory');
check(status.router.traffic.available && status.router.traffic.downloadMbps == 2 && status.router.traffic.uploadMbps == 0.2, 'actual mean Mbps');
test_now += 5;
refresh(conn, 'timer');
check(length(calls) > before_calls + 2, 'bounded inventory refresh after ten seconds');
files['/sys/class/net/pppoe-wan/statistics/rx_bytes'] = '1';
test_now += 5;
refresh(conn, 'timer');
check(!json(files['/tmp/teavpn/public-status.json']).data.router.traffic.available, 'counter reset discards history');
wan = {};
refresh(conn, 'changed');
status = json(files['/tmp/teavpn/public-status.json']).data;
check(!status.router.wanKnown && !status.router.online && status.router.wanError != null, 'unavailable ubus is honest');
check(timestamp('2026-11-10T10:00:00Z') == timestamp('2026-11-10T13:00:00+03:00'), 'subscription timezone parity');
check(timestamp('nonsense') == 0, 'invalid expiry not active');
}
{
let files = {};
const fs = {readfile: (path, limit) => files[path] == null ? null : substr(files[path], 0, limit)};
const clock = () => [100, 0];
let calls = [];
let username = 'root';
const conn = {call: (name, method, payload) => { push(calls, {name, method, payload});
    return {ubus_rpc_session: payload.ubus_rpc_session, data: {username}}; }};
''' + reader + r'''
let env = {HTTP_HOST: '192.168.33.1', REMOTE_ADDR: '192.168.33.2', REQUEST_METHOD: 'GET', PATH_INFO: '/status',
    HTTP_COOKIE: 'unrelated=x; teavpn_session=11111111111111111111111111111111', HTTP_ORIGIN: 'http://192.168.33.1'};
let good = {version: 1, sampledAt: 99, data: {router: {wanKnown: true, online: true, wanConnected: true},
    devices: [{ips: ['192.168.33.2', 'fe80::2'], wifiRole: 'Vpn5g', online: true}], wifi: {}}};
files['/tmp/teavpn/public-status.json'] = sprintf('%J', good);
let result = handle(env, conn);
check(result.status == 200 && result.data.router.online, 'native authorized read');
check(result.data.devices[0].isCurrent && result.data.devices[0].currentWifi == 'Vpn5g', 'request-specific device decoration');
check(length(calls) == 1 && calls[0].name == 'session' && calls[0].method == 'list', 'read only uses session ubus');
env.HTTP_ORIGIN = 'https://evil.test';
check(handle(env, conn).status == 403 && length(calls) == 1, 'cross-origin fails before auth');
delete env.HTTP_ORIGIN;
env.HTTP_SEC_FETCH_SITE = 'cross-site';
check(handle(env, conn).status == 403, 'fetch metadata cross-site fails');
delete env.HTTP_SEC_FETCH_SITE;
env.HTTP_HOST = 'evil.test';
check(handle(env, conn).status == 403, 'DNS rebinding host denied');
env.HTTP_HOST = 'root@192.168.33.1';
check(handle(env, conn).status == 403, 'userinfo host denied');
env.HTTP_HOST = '192.168.33.1/';
check(handle(env, conn).status == 403, 'host path denied');
env.HTTP_HOST = '192.168.33.1'; env.REMOTE_ADDR = '8.8.8.8';
check(handle(env, conn).status == 403, 'public remote denied');
env.REMOTE_ADDR = '192.168.33.2'; env.HTTP_COOKIE = 'teavpn_session=INVALID';
check(handle(env, conn).status == 401, 'malformed cookie denied');
env.HTTP_COOKIE = 'teavpn_session=11111111111111111111111111111111'; username = 'user';
check(handle(env, conn).status == 401, 'non-root session denied');
username = 'root'; env.REQUEST_METHOD = 'POST';
check(handle(env, conn).status == 405, 'read CGI cannot mutate');
env.REQUEST_METHOD = 'GET'; env.PATH_INFO = '/../../device.json';
check(handle(env, conn).status == 404, 'no arbitrary file path');
env.PATH_INFO = '/status'; files['/tmp/teavpn/public-status.json'] = null;
check(handle(env, conn).status == 503, 'missing first snapshot unavailable');
files['/tmp/teavpn/public-status.json'] = '{';
check(handle(env, conn).status == 503, 'partial malformed snapshot unavailable');
good.sampledAt = 70; files['/tmp/teavpn/public-status.json'] = sprintf('%J', good);
result = handle(env, conn);
check(result.status == 200 && !result.data.router.wanKnown && !result.data.router.online, 'old status does not claim connectivity');
check(!result.data.devices[0].online && result.data.router.traffic.downloadMbps == null, 'old device and speed marked unknown');
good.sampledAt = 1000; files['/tmp/teavpn/public-status.json'] = sprintf('%J', good);
check(handle(env, conn).status == 503, 'future monotonic snapshot rejected');
env.PATH_INFO = '/vpn'; files['/tmp/teavpn/public-vpn.json'] = sprintf('%J', {version: 1, sampledAt: 70, data: {connected: true}});
result = handle(env, conn);
check(result.status == 200 && !result.data.connected && result.data.error, 'stale VPN cannot appear connected');
check(private_address('::1') && private_address('fd00::1') && private_address('fe80::1') && private_address('::ffff:192.168.33.2'), 'local IPv6 origins');
check(!private_address('2001:4860:4860::8888') && !private_address('8.8.8.8'), 'global IPv4 and IPv6 denied');
env.HTTP_HOST = '[fd00::1]:8080'; env.REMOTE_ADDR = 'fd00::2'; env.PATH_INFO = '/vpn';
check(handle(env, conn).status == 200, 'bracketed IPv6 host allowed');
}
printf('native_readhotpath_assertions=%d\n', assertions);
'''


class HotpathSourceTests(unittest.TestCase):
    def test_reader_has_no_work_or_private_config(self):
        source = (SOURCE / 'read-api.uc').read_text()
        self.assertNotRegex(source, r'\b(system|popen|command|exec)\s*\(')
        self.assertNotIn('/etc/teavpn/', source)
        self.assertNotIn('network.interface', source)
        self.assertNotIn('hostapd', source)
        self.assertEqual(source.count(".call('session', 'list'"), 1)

    def test_collector_has_no_child_processes(self):
        source = (SOURCE / 'state.uc').read_text()
        self.assertNotRegex(source, r'\b(system|popen|command|exec)\s*\(')
        self.assertIn('rtnl.const.RTM_GETNEIGH', source)
        self.assertIn('now - inventory_at >= 10', source)

    def test_native_security_and_telemetry_fixtures(self):
        runtime = os.environ.get('UCODE') or shutil.which('ucode')
        if not runtime:
            self.skipTest('ucode is unavailable locally; emit fixture for the target interpreter')
        result = subprocess.run([runtime, '-'], input=native_fixture(), text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('native_readhotpath_assertions=42', result.stdout)


if __name__ == '__main__':
    if '--emit-ucode' in sys.argv:
        print(native_fixture())
    else:
        unittest.main()
