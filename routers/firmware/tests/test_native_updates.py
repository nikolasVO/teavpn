"""Prepared OTA status, policy isolation and root-session native read fixtures.

Use --emit-ucode to run the exact isolated fixture on an OpenWrt interpreter.
All files, owners, keys, credentials and ubus sessions are in-memory fixtures.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from test_readhotpath import module_source


def native_fixture():
    state = module_source('state.uc')
    reader = module_source('read-api.uc').split('/* CGI entrypoint.', 1)[0]
    return r'''
let assertions = 0;
function check(condition, message) { assert(condition, message); assertions++; }
{
let files = {}, stats = {}, modes = {};
const time = () => 1800000000;
const clock = () => [100, 0];
const fs = {
    readfile: (path, limit) => files[path] == null ? null : substr(files[path], 0, limit || length(files[path])),
    lstat: path => stats[path] || null,
    glob: pattern => filter(keys(stats), path => index(path, '/etc/teavpn/ota-keys/') == 0 && substr(path, -4) == '.pub'),
    mkdir: path => true,
    chmod: (path, mode) => { modes[path] = mode; return true; },
    open: (path, mode, perm) => { modes[path] = perm; return {
        write: data => { files[path] = data; return length(data); }, close: () => true}; },
    rename: (a, b) => { files[b] = files[a]; delete files[a]; modes[b] = modes[a]; return true; },
    unlink: path => { delete files[path]; return true; }
};
const rtnl = {const: {RTM_GETNEIGH: 30, NLM_F_DUMP: 768}, request: () => []};
const conn = {call: () => ({})};
''' + state + r'''
let value = updates_public();
check(value.policy.mode == 'automatic' && value.policy.channel == 'stable', 'absent policy has exact stable automatic defaults');
check(value.policy.window_start == 3 && value.policy.window_end == 5, 'default local maintenance hours');
check(length(keys(value.status)) == 0 && value.offer == null && !value.enrolled && !value.updaterAvailable, 'new router empty public state');
files['/etc/teavpn/updates.json'] = sprintf('%J', {mode: 'manual', channel: 'pilot', window_start: 23, window_end: 1});
check(updates_public().policy.mode == 'manual' && updates_public().policy.window_start == 23, 'strict valid policy retained');
files['/etc/teavpn/ota/state.json'] = sprintf('%J', {release_id: 'release_03', campaign_id: 'campaign_03',
    state: 'deferred', attempts: 2, installed_sequence: 3, next_attempt_at: 1800000000.5, error_code: 'OTA_MEMORY_LOW',
    agent_token: 'PRIVATE-TOKEN', password: 'PRIVATE-PASSWORD', stderr: 'PRIVATE-LOG', command: 'PRIVATE-COMMAND'});
files['/tmp/teavpn/ota-offer.json'] = sprintf('%J', {release_id: 'release_04', campaign_id: 'campaign_04', channel: 'pilot',
    manifest: 'PRIVATE-MANIFEST', signature: 'PRIVATE-SIGNATURE', token: 'PRIVATE-TOKEN'});
value = updates_public();
check(value.status.state == 'deferred' && value.status.attempts == 2 && value.status.installed_sequence == 3, 'bounded state progress copied');
check(value.status.next_attempt_at == 1800000000.5 && value.status.error_code == 'OTA_MEMORY_LOW', 'retry and fixed public code copied');
check(length(keys(value.status)) == 7 && length(keys(value.offer)) == 3, 'only public status and offer fields');
check(index(sprintf('%J', value), 'PRIVATE') < 0, 'credentials signed metadata logs and commands never escape');
files['/etc/teavpn/ota/state.json'] = sprintf('%J', {release_id: '../private', campaign_id: '_invalid', state: 'PRIVATE',
    attempts: true, installed_sequence: -1, next_attempt_at: 32503680001, error_code: 'private message\n'});
files['/tmp/teavpn/ota-offer.json'] = sprintf('%J', {release_id: 'release_04', campaign_id: 'campaign_04', channel: 'PRIVATE'});
value = updates_public();
check(length(keys(value.status)) == 0 && value.offer == null, 'malformed public values discarded');
files['/etc/teavpn/fleet.json'] = sprintf('%J', {version: 1, agent_id: 'agent', router_id: 'router', agent_token: 'PRIVATE-TOKEN'});
stats['/etc/teavpn'] = {type: 'directory', uid: 0, mode: 0o700};
stats['/etc/teavpn/fleet.json'] = {type: 'file', uid: 0, mode: 0o600};
check(updates_public().enrolled, 'private valid management registration enrolled');
stats['/etc/teavpn/fleet.json'].mode = 0o644;
check(!updates_public().enrolled, 'public credential mode never enrolled');
stats['/etc/teavpn/fleet.json'].mode = 0o600; stats['/etc/teavpn/fleet.json'].uid = 1000;
check(!updates_public().enrolled, 'foreign credentials never enrolled');
stats['/etc/teavpn/fleet.json'].uid = 0; stats['/etc/teavpn/fleet.json'].type = 'link';
check(!updates_public().enrolled, 'symlink credentials never enrolled');
stats['/etc/teavpn/fleet.json'].type = 'file'; stats['/etc/teavpn'].mode = 0o755;
check(!updates_public().enrolled, 'nonprivate configuration directory never enrolled');
stats['/etc/teavpn'].mode = 0o700;
files['/etc/teavpn/fleet.json'] = sprintf('%J', {version: 1, agent_id: 'agent', router_id: 'router', agent_token: 'PRIVATE', disabled: true});
check(!updates_public().enrolled, 'explicit disabled enrollment hidden');
files['/etc/teavpn/fleet.json'] = sprintf('%J', {version: 1, agent_id: 'agent', router_id: 'router'});
check(!updates_public().enrolled, 'missing management token never enrolled');
stats['/usr/libexec/teavpn-ota/updater.py'] = {type: 'file', uid: 0, mode: 0o755};
check(!updates_public().updaterAvailable, 'updater alone cannot advertise safe installation');
stats['/usr/libexec/teavpn-ota/launch'] = {type: 'file', uid: 0, mode: 0o755};
stats['/etc/teavpn/ota-keys'] = {type: 'directory', uid: 0, mode: 0o755};
check(!updates_public().updaterAvailable, 'embedded signing key required');
stats['/etc/teavpn/ota-keys/stable.pub'] = {type: 'file', uid: 0, mode: 0o644};
check(updates_public().updaterAvailable, 'stable helpers plus trusted key available');
stats['/usr/libexec/teavpn-ota/launch'].mode = 0o777;
check(!updates_public().updaterAvailable, 'writable supervisor rejected');
stats['/usr/libexec/teavpn-ota/launch'].mode = 0o755; stats['/etc/teavpn/ota-keys/stable.pub'].type = 'link';
check(!updates_public().updaterAvailable, 'symlink signing key rejected');
stats['/etc/teavpn/ota-keys/stable.pub'].type = 'file'; stats['/etc/teavpn/ota-keys'].type = 'link';
check(!updates_public().updaterAvailable, 'symlink key directory rejected');
stats['/etc/teavpn/ota-keys'].type = 'directory';
value = updates_public();
check(index(sprintf('%J', value), '/usr/') < 0 && index(sprintf('%J', value), '/etc/') < 0, 'public state has no code or credential paths');
for (let policy in [null, [], {}, {mode: 'automatic', channel: 'stable', window_start: true, window_end: 5},
    {mode: 'automatic', channel: 'stable', window_start: 24, window_end: 5},
    {mode: 'automatic', channel: 'stable', window_start: 3, window_end: 5, ignored: true},
    {mode: 'automatic', channel: 'unknown', window_start: 3, window_end: 5}]) {
    files['/etc/teavpn/updates.json'] = sprintf('%J', policy);
    check(updates_public().error.message == 'Не удалось прочитать настройки обновлений', 'invalid policy cannot silently restore automatic');
}
files['/etc/teavpn/updates.json'] = '{';
check(!!updates_public().error, 'malformed JSON is unavailable instead of automatic');
refresh(conn, 'changed');
check(json(files['/tmp/teavpn/public-updates.json']).data.error.message == 'Не удалось прочитать настройки обновлений', 'policy failure isolated update snapshot');
check(json(files['/tmp/teavpn/public-status.json']).version == 1 && json(files['/tmp/teavpn/public-vpn.json']).version == 1, 'bad updates policy does not break normal or VPN snapshots');
check(modes['/tmp/teavpn/public-updates.json'] == 0o600, 'prepared update state remains private');
}
{
let files = {}, calls = 0, reads = 0;
const fs = {readfile: (path, limit) => { reads++; return files[path] == null ? null : substr(files[path], 0, limit); }};
const clock = () => [100, 0];
let username = 'root';
const conn = {call: (name, method, payload) => { calls++; check(name == 'session' && method == 'list', 'only session lookup on GET');
    return {ubus_rpc_session: payload.ubus_rpc_session, data: {username}}; }};
''' + reader + r'''
let env = {HTTP_HOST: '192.168.32.1', REMOTE_ADDR: '192.168.32.2', REQUEST_METHOD: 'GET', PATH_INFO: '/updates',
    HTTP_COOKIE: 'teavpn_session=11111111111111111111111111111111'};
let good = {version: 1, sampledAt: 99, data: {policy: {mode: 'manual', channel: 'pilot', window_start: 3, window_end: 5},
    status: {state: 'healthy'}, enrolled: true, updaterAvailable: true, offer: null}};
files['/tmp/teavpn/public-updates.json'] = sprintf('%J', good);
let result = handle(env, conn);
check(result.status == 200 && result.data.policy.mode == 'manual' && result.data.status.state == 'healthy', 'native updates root read');
check(reads == 1 && calls == 1, 'GET reads one prepared snapshot no config or subprocess');
let before = calls;
env.HTTP_ORIGIN = 'https://evil.invalid';
check(handle(env, conn).status == 403 && calls == before && reads == 1, 'updates cross-origin blocked before session/read');
delete env.HTTP_ORIGIN;
username = 'user';
check(handle(env, conn).status == 401 && reads == 1, 'updates non-root denied before snapshot');
username = 'root'; env.HTTP_COOKIE = '';
check(handle(env, conn).status == 401, 'updates unauthenticated denied');
env.HTTP_COOKIE = 'teavpn_session=11111111111111111111111111111111'; env.REQUEST_METHOD = 'POST';
check(handle(env, conn).status == 405, 'native updates cannot mutate settings');
env.REQUEST_METHOD = 'GET'; good.sampledAt = 70;
files['/tmp/teavpn/public-updates.json'] = sprintf('%J', good);
check(handle(env, conn).status == 503, 'stale update state cannot enable installation');
good.sampledAt = 99; good.data = {error: {message: 'PRIVATE-MESSAGE'}};
files['/tmp/teavpn/public-updates.json'] = sprintf('%J', good);
result = handle(env, conn);
check(result.status == 503 && index(sprintf('%J', result), 'PRIVATE') < 0, 'policy error maps to fixed public 503');
good.data = {policy: {}, status: {}, enrolled: 'true', updaterAvailable: true};
files['/tmp/teavpn/public-updates.json'] = sprintf('%J', good);
check(handle(env, conn).status == 503, 'malformed prepared updates rejected');
}
printf('native_updates_assertions=%d\n', assertions);
'''


class NativeUpdatesTests(unittest.TestCase):
    def test_cgi_routes_update_reads_to_ucode_and_keeps_writes_in_python(self):
        wrapper = (Path(__file__).resolve().parents[1] / 'package/files/www/cgi-bin/teavpn').read_text()
        self.assertIn('GET:/status|GET:/vpn|GET:/updates)', wrapper)
        self.assertIn('exec /usr/bin/ucode -S /usr/lib/teavpn/read-api.uc', wrapper)
        self.assertNotIn('POST:/updates', wrapper)

    def test_update_snapshots_are_prepared_without_subprocesses(self):
        source = (Path(__file__).resolve().parents[1] / 'package/files/usr/lib/teavpn/state.uc').read_text()
        self.assertIn("publish('updates', updates_public(), now)", source)
        self.assertNotRegex(source, r'\b(system|popen|command|exec)\s*\(')

    def test_native_update_fixtures(self):
        runtime = os.environ.get('UCODE') or shutil.which('ucode')
        if not runtime:
            self.skipTest('ucode unavailable locally; emit fixture for real target interpreter')
        result = subprocess.run([runtime, '-'], input=native_fixture(), text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('native_updates_assertions=48', result.stdout)


if __name__ == '__main__':
    if '--emit-ucode' in sys.argv:
        print(native_fixture())
    else:
        unittest.main()
