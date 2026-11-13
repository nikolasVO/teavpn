"""Public captive-portal privacy/origin fixtures on the target's real ucode.

--emit-ucode outputs an isolated in-memory fixture; it never reads router
credentials, calls ubus, or changes network/firewall configuration.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

LIB = Path(__file__).resolve().parents[1] / 'package/files/usr/lib/teavpn'
WWW = LIB.parents[2] / 'www/teavpn-portal'


def native_fixture():
    source = (LIB / 'portal-api.uc').read_text().split('/* CGI entrypoint:', 1)[0]
    source = re.sub(r'^import .*?;\n', '', source, flags=re.M)
    return r'''
let assertions = 0;
function check(value, message) { assert(value, message); assertions++; }
let files = {};
const fs = {readfile: (path, limit) => files[path] == null ? null : substr(files[path], 0, limit)};
const clock = () => [100, 0];
''' + source + r'''
let env = {HTTP_HOST: '192.168.40.1:2080', REMOTE_ADDR: '192.168.40.2', REQUEST_METHOD: 'GET', PATH_INFO: '/status'};
let data = {gateway: '192.168.40.1', prefixLength: 24, required: true, reason: 'expired',
    title: 'Подписка закончилась', message: 'Продлите подписку TeaVPN.',
    actionLabel: 'Продлить подписку', actionUrl: 'https://teavpn.cc/',
    portalUrl: 'http://192.168.40.1:2080/', ssid: 'My VPN',
    deviceId: 'SECRET-DEVICE-ID', accessToken: 'SECRET-TOKEN', email: 'SECRET-EMAIL'};
let snapshot = {version: 1, sampledAt: 99, data};
function save() { files['/tmp/teavpn/public-portal.json'] = sprintf('%J', snapshot); }
save();
let result = handle(env);
check(result.status == 200 && result.data.required && result.data.reason == 'expired', 'public status needs no admin session');
check(result.data.ssid == 'My VPN' && result.data.actionUrl == 'https://teavpn.cc/', 'narrow portal metadata');
check(index(sprintf('%J', result.data), 'SECRET') < 0 && result.data.gateway == null && result.data.prefixLength == null, 'no extra producer or private fields');
check(result.data.portalUrl == 'http://192.168.40.1:2080/', 'actual conflict-free gateway used');
env.HTTP_ORIGIN = 'http://192.168.40.1:2080';
check(handle(env).status == 200, 'same origin allowed');
env.HTTP_ORIGIN = 'https://evil.test';
check(handle(env).status == 403, 'foreign origin denied');
delete env.HTTP_ORIGIN; env.HTTP_SEC_FETCH_SITE = 'cross-site';
check(handle(env).status == 403, 'cross-site fetch denied');
delete env.HTTP_SEC_FETCH_SITE; env.HTTP_HOST = 'evil.test';
check(handle(env).status == 403, 'DNS rebinding Host denied');
env.HTTP_HOST = '192.168.40.1.evil.test';
check(handle(env).status == 403, 'gateway prefix Host denied');
env.HTTP_HOST = '192.168.40.1:2081';
check(handle(env).status == 403, 'other local port denied');
env.HTTP_HOST = '192.168.40.1:2080'; env.REMOTE_ADDR = '192.168.33.2';
check(handle(env).status == 403, 'another subnet denied');
env.REMOTE_ADDR = '192.168.40.1';
check(handle(env).status == 403, 'gateway itself is not a client');
env.REMOTE_ADDR = '192.168.40.0';
check(handle(env).status == 403, 'network address denied');
env.REMOTE_ADDR = '192.168.40.255';
check(handle(env).status == 403, 'broadcast address denied');
env.REMOTE_ADDR = '::ffff:192.168.40.2';
check(handle(env).status == 200, 'mapped IPv4 client accepted');
env.REMOTE_ADDR = '2001:db8::2';
check(handle(env).status == 403, 'unconfigured IPv6 source denied');
env.REMOTE_ADDR = '8.8.8.8';
check(handle(env).status == 403, 'WAN source denied');
env.REMOTE_ADDR = '192.168.40.2'; env.REQUEST_METHOD = 'POST';
check(handle(env).status == 405, 'mutations unavailable');
env.REQUEST_METHOD = 'GET'; env.PATH_INFO = '/../../device.json';
check(handle(env).status == 404, 'fixed snapshot path only');
env.PATH_INFO = '/status'; snapshot.sampledAt = 70; save(); result = handle(env);
check(result.status == 200 && !result.data.required && result.data.reason == 'unknown', 'stale snapshot never claims unpaid');
check(index(result.data.title, 'Подписка закончилась') < 0, 'stale expired copy erased');
snapshot.sampledAt = 500; save();
check(handle(env).data.reason == 'unknown', 'future monotonic sample unknown');
snapshot.sampledAt = 99; data.reason = 'offline'; data.required = false; save();
check(handle(env).data.reason == 'offline' && !handle(env).data.required, 'offline distinct from missing entitlement');
data.reason = 'expired'; save();
check(handle(env).data.reason == 'unknown', 'inconsistent required/reason rejected');
data.required = true; data.actionUrl = 'https://teavpn.cc.evil.test/'; save();
check(handle(env).data.actionUrl == 'http://192.168.40.1/teavpn/', 'renewal suffix domain rejected');
data.actionUrl = 'https://teavpn.cc@evil.test/'; save();
check(handle(env).data.actionUrl == 'http://192.168.40.1/teavpn/', 'renewal userinfo rejected');
data.actionUrl = 'javascript:alert(1)'; save();
check(handle(env).data.actionUrl == 'http://192.168.40.1/teavpn/', 'script action rejected');
data.actionUrl = 'https://teavpn.cc:444/'; save();
check(handle(env).data.actionUrl == 'http://192.168.40.1/teavpn/', 'arbitrary renewal port rejected');
data.actionUrl = 'https://teavpn.cc/\r\nHeader:x'; save();
check(handle(env).data.actionUrl == 'http://192.168.40.1/teavpn/', 'action header injection rejected');
data.reason = 'unpaired'; data.actionUrl = 'http://192.168.40.1/teavpn/'; save();
check(handle(env).data.actionUrl == data.actionUrl, 'pairing action actual gateway main panel');
data.reason = 'ready'; data.required = false; save();
check(handle(env).data.reason == 'ready' && !handle(env).data.required, 'active entitlement not captive');
env.TEAVPN_PORTAL_REDIRECT = '1'; env.HTTP_HOST = 'foreign-site.test'; env.HTTP_ORIGIN = 'http://foreign-site.test';
env.PATH_INFO = ''; env.REQUEST_URI = '/';
result = handle(env);
check(result.status == 302 && result.location == 'http://192.168.40.1:2080/index.html', 'foreign root probe redirects to fixed static page without directory-index loop');
check(index(sprintf('%J', result), 'foreign') < 0 && length(keys(result.data)) == 0, 'redirect exposes no account or request data');
env.REMOTE_ADDR = '192.168.32.2';
check(handle(env).status == 403, 'ordinary subnet cannot use redirect');
env.REMOTE_ADDR = '192.168.40.2'; env.REQUEST_METHOD = 'POST';
check(handle(env).status == 405, 'redirect cannot mutate');
env.REQUEST_METHOD = 'GET'; snapshot.sampledAt = 70; save();
check(handle(env).status == 302, 'stale entitlement still permits canonical safe location');
delete env.TEAVPN_PORTAL_REDIRECT; delete env.HTTP_ORIGIN; env.HTTP_HOST = '192.168.40.1:2080';
data.gateway = '8.8.8.1'; save();
check(handle(env).status == 503, 'malformed network metadata not trusted');
data.gateway = '192.168.40.1'; data.prefixLength = 0; save();
check(handle(env).status == 503, 'unbounded network metadata rejected');
files['/tmp/teavpn/public-portal.json'] = '{';
check(handle(env).status == 503, 'malformed JSON no false subscription claim');
files['/tmp/teavpn/public-portal.json'] = null;
check(handle(env).status == 503, 'first snapshot absent unavailable');
printf('portal_reader_assertions=%d\n', assertions);
'''


class PortalReaderTests(unittest.TestCase):
    def test_public_handler_never_executes_or_reads_credentials(self):
        source = (LIB / 'portal-api.uc').read_text()
        self.assertNotRegex(source, r'\b(system|popen|command|exec)\s*\(')
        self.assertNotIn('/etc/teavpn/', source)
        self.assertNotIn('ubus', source)
        self.assertIn("'/tmp/teavpn/public-portal.json'", source)

    def test_dispatchers_are_native_and_canonical_redirect_is_explicit(self):
        for name in ('teavpn-portal', 'teavpn-captive-redirect'):
            path = WWW / 'cgi-bin' / name
            source = path.read_text()
            self.assertIn('exec /usr/bin/ucode -S /usr/lib/teavpn/portal-api.uc', source)
            self.assertTrue(path.stat().st_mode & 0o111)
        self.assertIn('export TEAVPN_PORTAL_REDIRECT=1', (WWW / 'cgi-bin/teavpn-captive-redirect').read_text())

    def test_portal_requires_no_external_assets_or_account_session(self):
        source = (WWW / 'index.html').read_text()
        self.assertNotRegex(source, r'<(?:script|link|img)[^>]*(?:src|href)=')
        self.assertNotIn('192.168.33.1', source)
        self.assertIn("credentials: 'omit'", source)
        self.assertIn("title.textContent = data.title", source)
        self.assertIn("message.textContent = data.message", source)

    def test_native_public_origin_and_privacy_fixtures(self):
        runtime = os.environ.get('UCODE') or shutil.which('ucode')
        if not runtime:
            self.skipTest('ucode unavailable locally; emit fixture for target')
        result = subprocess.run([runtime, '-'], input=native_fixture(), text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('portal_reader_assertions=40', result.stdout)


if __name__ == '__main__':
    if '--emit-ucode' in sys.argv:
        print(native_fixture())
    else:
        unittest.main()
