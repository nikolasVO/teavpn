/* Exercise the real controller source with deterministic uloop, ubus and fs
 * boundaries. No router commands, network calls or host files are modified. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const source = fs.readFileSync(fileURLToPath(new URL('../package/files/usr/lib/teavpn/controller.uc', import.meta.url)), 'utf8')
  .replace(/^#![^\n]*\n/, '').replace(/^import[^\n]*\n/gm, '');
const RESULT = '/tmp/teavpn/worker-result.json';
const STATUS = '/tmp/teavpn/status.json';

function setup({ settings = {}, lease = {}, staleResult = null, native = false } = {}) {
  let epoch = 2000000000;
  let mono = 100;
  let pid = 1000;
  const files = new Map([
    ['/proc/sys/kernel/random/boot_id', 'test-boot\n'],
    ['/etc/teavpn/settings.json', JSON.stringify(settings)],
    ['/tmp/teavpn/lease.json', JSON.stringify(lease)],
    [STATUS, JSON.stringify({ connected: true, checked_at: epoch })],
  ]);
  if (staleResult) files.set(RESULT, JSON.stringify(staleResult));
  if (native) {
    files.set('/usr/sbin/teavpnd', 'ELF');
    files.set('/tmp/teavpn/native-ready.json', JSON.stringify({ protocol: 1, pid: 42 }));
    files.set('/proc/42/comm', 'teavpnd\n');
  }
  const timers = [];
  const processes = [];
  const snapshots = [];
  const warnings = [];
  const syslogs = [];
  const methods = {};
  const signals = {};
  const fakeFs = {
    stat(path) { return path === '/tmp/teavpn' ? { size: 0 } : files.has(path) ? { size: files.get(path).length } : null; },
    readfile(path) { return files.get(path) ?? null; },
    writefile(path, value) { files.set(path, value); return value.length; },
    chmod() { return true; }, mkdir() { return true; },
    unlink(path) { return files.delete(path); },
    rename(from, to) { if (!files.has(from)) return false; files.set(to, files.get(from)); files.delete(from); return true; },
  };
  const fakeLoop = {
    init() { return true; },
    timer(delay, callback) {
      const timer = { callback, due: mono + delay / 1000,
        set(ms) { this.due = ms == null ? null : mono + ms / 1000; return true; } };
      timers.push(timer); return timer;
    },
    process(executable, args, env, callback) {
      const process = { executable, args, env, callback, done: false, number: ++pid,
        pid() { return this.number; } };
      processes.push(process); return process;
    },
    signal(signal, callback) { signals[signal] = callback; return {}; },
    run() {}, end() {}, done() {},
  };
  const connection = {
    publish(name, value) { assert.equal(name, 'teavpn'); Object.assign(methods, value); return {}; },
    disconnect() {},
  };
  const context = vm.createContext({ fs: fakeFs, uloop: fakeLoop,
    connect: () => connection,
    refresh(conn, reason) { assert.equal(conn, connection); snapshots.push({ reason, at: mono }); },
    time: () => epoch, clock: () => [Math.trunc(mono), (mono % 1) * 1e9],
    type: value => value == null ? null : Array.isArray(value) ? 'array' : typeof value === 'number' ? Number.isInteger(value) ? 'int' : 'double' : typeof value === 'boolean' ? 'bool' : typeof value,
    length: value => value.length, json: JSON.parse, trim: value => value.trim(),
    sprintf: (format, value) => format === '%J' ? JSON.stringify(value) : Number(value).toFixed(6),
    match: (value, expression) => value.match(expression), int: value => parseInt(value, 10),
    substr: (value, start, count) => value.substr(start, count),
    split: (value, separator) => value.split(separator),
    timegm: value => Date.UTC(value.year, value.mon - 1, value.mday, value.hour, value.min, value.sec) / 1000,
    index: (values, value) => values.indexOf(value), push: (values, value) => values.push(value),
    splice: (values, start, count) => values.splice(start, count),
    warn: value => warnings.push(value), die: value => { throw new Error(value); },
    LOG_DAEMON: 24, LOG_NOTICE: 5, LOG_WARNING: 4,
    syslog: (priority, message) => { syslogs.push({ priority, message }); return true; },
  });
  vm.runInContext(source, context, { timeout: 1000 });
  const api = {
    files, processes, snapshots, warnings, syslogs, signals,
    get epoch() { return epoch; }, get mono() { return mono; },
    pending() { return processes.filter(process => !process.done &&
      (process.executable === '/usr/bin/python3' || process.executable === '/usr/sbin/teavpnd')); },
    advance(seconds) {
      for (let step = 0; step < seconds; step++) {
        epoch++; mono++;
        for (const timer of timers) {
          if (timer.due != null && timer.due <= mono) { timer.due = null; timer.callback(); }
        }
      }
    },
    moveWallClock(delta) { epoch += delta; },
    changed(scope, args = { scope }) {
      let result;
      // libubus invokes the handler with one request; payload lives in args.
      methods.changed.call({ args, reply(value) { result = value; }, error(code) { result = { code }; } });
      return result;
    },
    finish(process = this.pending()[0], values = {}, code = 0) {
      assert(process && !process.done);
      if (process.executable === '/usr/bin/python3' || (process.executable === '/usr/sbin/teavpnd' && code === 0)) {
        const result = { task: process.executable === '/usr/bin/python3' ? process.args[1] : 'probe',
          workerId: process.executable === '/usr/bin/python3' ? process.env.TEAVPN_WORKER_ID : process.args[2],
          nextCloudAt: epoch + 60, nextFleetAt: epoch + 30, leaseExpiresAt: null,
          error: null, applied: false, retryApplyAt: null, stopRequired: false, ...values };
        files.set(RESULT, JSON.stringify(result));
      }
      process.done = true; process.callback(code);
    },
    status() { return JSON.parse(files.get(STATUS)); },
  };
  return api;
}

const tests = [];
function test(name, callback) { tests.push({ name, callback }); }

test('OTA preflight drains workers without suspending snapshots; stale PID and deadline unblock', () => {
  const app = setup(); app.finish();
  app.files.set('/tmp/teavpn/ota-heavy.json', JSON.stringify({ pid: 42, created_at: app.epoch, expires_at: app.epoch + 120 }));
  app.files.set('/proc/42/cmdline', '/usr/bin/python3\x00/usr/libexec/teavpn-ota/updater.py\x00install\x00');
  app.advance(8);
  assert.equal(app.pending().length, 0);
  assert(app.snapshots.some(item => item.reason === 'timer'));
  app.files.delete('/proc/42/cmdline'); app.advance(1);
  assert.equal(app.pending().length, 1);
  app.finish();
  app.files.set('/proc/42/cmdline', '/usr/bin/python3\x00/usr/libexec/teavpn-ota/updater.py\x00install\x00');
  app.advance(120);
  assert(app.pending().length > 0, 'expired marker cannot leave pending work stuck');
});

test('OTA preflight still enforces the VPN lease deadline', () => {
  const app = setup({ settings: { enabled: true, country: 'DE' },
    lease: { country: 'DE', valid_until: new Date(2000000020 * 1000).toISOString() } });
  app.finish(undefined, { leaseExpiresAt: 2000000020 });
  app.files.set('/tmp/teavpn/ota-heavy.json', JSON.stringify({ pid: 42, created_at: app.epoch, expires_at: app.epoch + 120 }));
  app.files.set('/proc/42/cmdline', '/usr/bin/python3\x00/usr/libexec/teavpn-ota/updater.py\x00install\x00');
  app.advance(20);
  assert(app.processes.some(item => item.executable === '/etc/init.d/teavpn-xray' && item.args[0] === 'stop'));
});

test('startup invalidates prior health, publishes native snapshot and runs one apply', () => {
  const app = setup({ staleResult: { connected: true } });
  assert.equal(app.status().connected, false);
  assert.equal(app.status().checked_at, 0);
  assert.equal(app.files.has(RESULT), false);
  assert.deepEqual(app.snapshots.map(value => value.reason), ['startup']);
  assert.equal(app.pending().length, 1);
  assert.equal(app.pending()[0].args[1], 'apply');
  assert.equal(app.pending()[0].env.GOMEMLIMIT, '64MiB');
  assert.equal(app.pending()[0].env.GOGC, '50');
  app.advance(25);
  assert.equal(app.pending().length, 1, 'slow child cannot overlap health or cloud workers');
  assert.equal(app.processes.length, 1);
});

test('idle timers probe/fleet without rendering settings or looping apply', () => {
  const app = setup();
  app.finish(); app.advance(1);
  assert.equal(app.pending()[0].args[1], 'cloud');
  app.finish(); app.advance(19);
  assert.equal(app.pending()[0].args[1], 'probe');
  app.finish(); app.advance(10);
  assert.equal(app.pending()[0].args[1], 'fleet');
  app.finish(); app.advance(10);
  assert.equal(app.pending()[0].args[1], 'probe');
  assert.equal(app.processes.filter(value => value.args[1] === 'apply').length, 1);
  assert(app.snapshots.filter(value => value.reason === 'timer').length >= 7);
});

test('ready native service handles probes under the existing single scheduler', () => {
  const app = setup({ native: true });
  app.finish(); app.advance(1); app.finish(); app.advance(19);
  const probe = app.pending()[0];
  assert.equal(probe.executable, '/usr/sbin/teavpnd');
  assert.deepEqual(Array.from(probe.args.slice(0, 2)), ['--call-probe', '--worker-id']);
  app.advance(5);
  assert.equal(app.pending().length, 1);
  app.finish(probe); app.advance(5);
  assert.equal(app.pending()[0].args[1], 'fleet');
  app.finish(); app.advance(15);
  assert.equal(app.pending()[0].executable, '/usr/sbin/teavpnd');
});

test('stale native ready file cannot replace Python fallback', () => {
  const app = setup({ native: true });
  app.files.set('/proc/42/comm', 'unrelated\n');
  app.finish(); app.advance(1); app.finish(); app.advance(19);
  assert.equal(app.pending()[0].executable, '/usr/bin/python3');
  assert.equal(app.pending()[0].args[1], 'probe');
});

test('unavailable native service falls back once without invalidating healthy VPN', () => {
  const app = setup({ native: true });
  app.finish(); app.advance(1); app.finish(); app.advance(19);
  const native = app.pending()[0];
  const healthy = { connected: true, checked_at: app.epoch, error: null };
  app.files.set(STATUS, JSON.stringify(healthy));
  app.finish(native, {}, 78);
  assert.equal(app.pending().length, 1);
  const fallback = app.pending()[0];
  assert.equal(fallback.executable, '/usr/bin/python3');
  assert.equal(fallback.args[1], 'probe');
  assert.equal(fallback.env.TEAVPN_WORKER_ID, native.args[2]);
  assert.deepEqual(app.status(), healthy);
  app.finish(fallback); app.advance(10); app.finish(); app.advance(10);
  assert.equal(app.pending()[0].executable, '/usr/bin/python3', 'native retry is bounded');
});

test('accepted native RPC failure never starts a duplicate Python probe', () => {
  const app = setup({ native: true });
  app.finish(); app.advance(1); app.finish(); app.advance(19);
  const count = app.processes.length;
  app.finish(app.pending()[0], {}, 69);
  assert.equal(app.processes.length, count);
  assert.equal(app.pending().length, 0);
  assert.equal(app.status().connected, false);
});

test('changes coalesce and device-only changes never launch configuration workers', () => {
  const app = setup(); app.finish(); app.advance(1); app.finish();
  const before = app.processes.length;
  assert.equal(app.changed('devices').ok, true);
  app.advance(1);
  assert.equal(app.processes.length, before);
  for (let index = 0; index < 10; index++) app.changed('settings');
  app.advance(1);
  assert.equal(app.pending().length, 1);
  assert.equal(app.pending()[0].args[1], 'apply');
  app.finish(); app.advance(1);
  assert.equal(app.pending()[0].args[1], 'cloud');
  assert.equal(app.changed('all').code, 2);
});

test('malformed or mismatched worker results invalidate success and back off', () => {
  const app = setup();
  app.finish(undefined, { workerId: 'old-controller' });
  assert.equal(app.status().connected, false);
  app.advance(1); assert.equal(app.pending()[0].args[1], 'cloud');
  app.finish(); app.advance(4); assert.equal(app.pending()[0].args[1], 'apply');
  app.finish(undefined, {}, 1);
  app.advance(9); assert.equal(app.pending().length, 0);
  app.advance(1); assert.equal(app.pending()[0].args[1], 'apply');
});

test('worker timeout kills exact child without starting a second worker', () => {
  const app = setup();
  const worker = app.pending()[0];
  app.advance(60);
  const killers = app.processes.filter(process => process.executable === '/bin/kill');
  assert.equal(killers.length, 1);
  assert.deepEqual(Array.from(killers[0].args), ['-KILL', String(worker.number)]);
  app.advance(5);
  assert.equal(app.processes.filter(process => process.executable === '/bin/kill').length, 1);
  assert.equal(app.pending().length, 1);
  app.finish(worker, {}, -9);
  app.advance(1);
  assert.equal(app.pending().length, 1);
  assert.equal(app.pending()[0].args[1], 'cloud');
});

test('lease expiry stops Xray independently while cloud is blocked', () => {
  const app = setup();
  const expires = app.epoch + 5;
  app.finish(undefined, { leaseExpiresAt: expires });
  app.advance(1);
  assert.equal(app.pending()[0].args[1], 'cloud');
  app.advance(4);
  const stop = app.processes.find(process => process.executable === '/etc/init.d/teavpn-xray');
  assert(stop);
  assert.equal(app.status().connected, false);
  assert.equal(app.pending().length, 1);
  app.finish(stop);
  app.finish(undefined, { leaseExpiresAt: expires, stopRequired: true });
  app.advance(10);
  assert.equal(app.processes.filter(process => process.executable === '/etc/init.d/teavpn-xray').length, 1);
});

test('unchanged lease cannot gain lifetime from a backwards wall-clock jump', () => {
  const app = setup();
  const expires = app.epoch + 5;
  app.finish(undefined, { leaseExpiresAt: expires }); app.advance(1);
  app.moveWallClock(-120);
  app.finish(undefined, { leaseExpiresAt: expires }); app.advance(4);
  assert(app.processes.some(process => process.executable === '/etc/init.d/teavpn-xray'));
});

test('renewal while urgent stop runs reapplies only after stop completes', () => {
  const app = setup();
  app.finish(undefined, { leaseExpiresAt: app.epoch + 2 }); app.advance(1);
  const cloud = app.pending()[0]; app.advance(1);
  const stop = app.processes.find(process => process.executable === '/etc/init.d/teavpn-xray');
  app.finish(cloud, { leaseExpiresAt: app.epoch + 100, applied: true }); app.advance(1);
  assert.equal(app.pending().length, 0);
  app.finish(stop); app.advance(1);
  assert.equal(app.pending()[0].args[1], 'apply');
});

test('startup reads a current lease with timezone and never trusts stale ACK', () => {
  const until = new Date((2000000000 + 2) * 1000).toISOString();
  const app = setup({ settings: { enabled: true, country: 'fi' },
    lease: { country: 'fi', valid_until: until }, staleResult: { leaseExpiresAt: 9999999999 } });
  app.advance(2);
  assert(app.processes.some(process => process.executable === '/etc/init.d/teavpn-xray'));
});

test('missing enabled lease stops first and cannot repeatedly stop after ACK', () => {
  const app = setup({ settings: { enabled: true, country: 'fi' } });
  const stop = app.processes.find(process => process.executable === '/etc/init.d/teavpn-xray');
  assert(stop);
  assert.equal(app.pending().length, 0);
  app.finish(stop); app.advance(1);
  assert.equal(app.pending()[0].args[1], 'apply');
  app.finish(undefined, { leaseExpiresAt: 0, stopRequired: true }); app.advance(1);
  assert.equal(app.pending()[0].args[1], 'cloud');
  app.finish(undefined, { leaseExpiresAt: 0, stopRequired: true }); app.advance(10);
  assert.equal(app.processes.filter(process => process.executable === '/etc/init.d/teavpn-xray').length, 1);
});

test('successful apply requests a health probe and dead-service retry respects delay', () => {
  const app = setup(); const until = app.epoch + 100;
  app.finish(undefined, { applied: true, leaseExpiresAt: until }); app.advance(1);
  app.finish(undefined, { leaseExpiresAt: until }); app.advance(1);
  assert.equal(app.pending()[0].args[1], 'probe');
  app.finish(undefined, { leaseExpiresAt: until, retryApplyAt: app.epoch + 5 });
  app.advance(4); assert.equal(app.pending().length, 0);
  app.advance(1); assert.equal(app.pending()[0].args[1], 'apply');
});

test('fleet results can advance a previous long cloud refresh deadline', () => {
  const app = setup();
  app.finish(); app.advance(1);
  app.finish(undefined, { nextCloudAt: app.epoch + 300 });
  app.advance(19); app.finish(undefined, { nextCloudAt: app.epoch + 300 });
  app.advance(10);
  assert.equal(app.pending()[0].args[1], 'fleet');
  app.finish(undefined, { nextCloudAt: app.epoch }); app.advance(2);
  assert.equal(app.pending()[0].args[1], 'cloud');
});

test('apply errors without worker retry state still retry with bounded backoff', () => {
  const app = setup();
  app.finish(undefined, { error: 'System unavailable', retryApplyAt: null });
  app.advance(1); assert.equal(app.pending()[0].args[1], 'cloud'); app.finish();
  app.advance(4); assert.equal(app.pending()[0].args[1], 'apply');
  app.finish(undefined, { error: 'System unavailable', retryApplyAt: null });
  app.advance(9); assert.equal(app.pending().length, 0);
  app.advance(1); assert.equal(app.pending()[0].args[1], 'apply');
});

test('unpaired cloud and unregistered fleet explicitly stop their recurring tasks', () => {
  const app = setup();
  app.finish(undefined, { nextCloudAt: null, nextFleetAt: null }); app.advance(1);
  app.finish(undefined, { nextCloudAt: null, nextFleetAt: null }); app.advance(19);
  app.finish(undefined, { nextCloudAt: null, nextFleetAt: null }); app.advance(10);
  app.finish(undefined, { nextCloudAt: null, nextFleetAt: null });
  app.advance(90);
  assert.equal(app.processes.filter(value => value.args[1] === 'cloud').length, 1);
  assert.equal(app.processes.filter(value => value.args[1] === 'fleet').length, 1);
});

test('durable marker recovers a lost ubus notification exactly once', () => {
  const app = setup();
  app.finish(); app.advance(1); app.finish();
  const marker = '/tmp/teavpn/changed-settings.json';
  app.files.set(marker, JSON.stringify({ generation: 'a'.repeat(32), requestedAt: app.epoch }));
  app.advance(1);
  assert.equal(app.pending()[0].args[1], 'apply');
  app.finish(); app.advance(1);
  assert.equal(app.pending()[0].args[1], 'cloud');
  app.finish(); app.advance(5);
  assert.equal(app.processes.filter(value => value.args[1] === 'apply').length, 2);
  assert.equal(app.files.has(marker), true, 'never delete a marker another writer can replace');
  app.files.set(marker, JSON.stringify({ generation: 'b'.repeat(32), requestedAt: app.epoch }));
  app.changed('settings');
  app.advance(1); app.finish(); app.advance(1); app.finish(); app.advance(3);
  assert.equal(app.processes.filter(value => value.args[1] === 'apply').length, 3,
    'acknowledged RPC and marker coalesce into one apply');
});

test('marker reads reject malformed and oversized data without work or log exposure', () => {
  const app = setup(); app.finish(); app.advance(1); app.finish();
  const before = app.processes.length;
  app.files.set('/tmp/teavpn/changed-settings.json', JSON.stringify({ generation: 'not-a-generation' }));
  app.files.set('/tmp/teavpn/changed-identity.json', JSON.stringify({ generation: 'a'.repeat(32), extra: 'x'.repeat(5000) }));
  app.files.set('/tmp/teavpn/changed-network.json', '{broken');
  app.advance(5);
  assert.equal(app.processes.length, before);
  assert.equal(app.warnings.length, 0);
});

test('ubus request payload validation cannot crash or schedule work for malformed changes', () => {
  const app = setup(); app.finish(); app.advance(1); app.finish();
  const snapshots = app.snapshots.length;
  for (const args of [null, {}, { scope: null }, { scope: 3 }, { scope: 'unknown' }, ['settings']]) {
    assert.equal(app.changed(null, args).code, 2);
  }
  assert.equal(app.snapshots.length, snapshots);
  assert.equal(app.changed('settings').ok, true);
  app.advance(1);
  assert.equal(app.pending()[0].args[1], 'apply');
});

function nextHealthProbe(app, until) {
  for (let i = 0; i < 65; i++) {
    const pending = app.pending()[0];
    if (pending && (pending.args[1] === 'probe' || pending.executable === '/usr/sbin/teavpnd')) return pending;
    if (pending) app.finish(pending, {leaseExpiresAt: until, nextCloudAt: app.epoch + 300, nextFleetAt: null});
    app.advance(1);
  }
  throw new Error('Expected a bounded health probe');
}

test('repeated failed probes refresh the same authorized country with cooldown', () => {
  const app = setup({settings: {enabled: true, country: 'DE'},
    lease: {country: 'DE', valid_until: new Date(2000000600 * 1000).toISOString()}});
  const until = app.epoch + 600;
  for (let i = 0; i < 2; i++) {
    const probe = nextHealthProbe(app, until);
    app.files.set(STATUS, JSON.stringify({connected: false, checked_at: app.epoch}));
    app.finish(probe, {leaseExpiresAt: until, nextCloudAt: app.epoch + 300, nextFleetAt: null});
  }
  const marker = JSON.parse(app.files.get('/tmp/teavpn/recover-route.json'));
  assert.equal(marker.country, 'DE');
  assert.equal(marker.requested_at, app.epoch);
  app.advance(1);
  assert.equal(app.pending()[0].args[1], 'cloud');
  app.files.delete('/tmp/teavpn/recover-route.json');
  app.finish(undefined, {leaseExpiresAt: until, nextCloudAt: app.epoch + 300, nextFleetAt: null});
  const probe = nextHealthProbe(app, until);
  app.files.set(STATUS, JSON.stringify({connected: false, checked_at: app.epoch}));
  app.finish(probe, {leaseExpiresAt: until, nextCloudAt: app.epoch + 300, nextFleetAt: null});
  assert.equal(app.files.has('/tmp/teavpn/recover-route.json'), false, 'no repeated refresh inside cooldown');
  assert.equal(JSON.parse(app.files.get('/tmp/teavpn/health-events.json')).events.length, 1);
});

test('health recovery logs notice while a failed path logs warning without stderr', () => {
  const app = setup({settings: {enabled: true, country: 'GB'},
    lease: {country: 'GB', valid_until: new Date(2000000600 * 1000).toISOString()}});
  const until = app.epoch + 600;
  for (const connected of [false, true, true]) {
    const probe = nextHealthProbe(app, until);
    app.files.set(STATUS, JSON.stringify({connected, checked_at: app.epoch}));
    app.finish(probe, {leaseExpiresAt: until, nextCloudAt: app.epoch + 300, nextFleetAt: null});
  }
  assert.deepEqual(app.syslogs, [
    {priority: 28, message: 'TeaVPN: VPN path unavailable'},
    {priority: 29, message: 'TeaVPN: VPN path recovered'},
  ]);
  assert.equal(app.warnings.length, 0);
});

test('native health periodically yields to the kernel forwarding audit', () => {
  const app = setup({native: true});
  const until = app.epoch + 600;
  const probes = [];
  for (let i = 0; i < 4; i++) {
    const probe = nextHealthProbe(app, until); probes.push(probe.executable);
    app.finish(probe, {leaseExpiresAt: until, nextCloudAt: app.epoch + 300, nextFleetAt: null});
  }
  assert(probes.includes('/usr/sbin/teavpnd'));
  assert(probes.includes('/usr/bin/python3'));
});

let failed = 0;
for (const { name, callback } of tests) {
  try { callback(); console.log('ok - ' + name); }
  catch (error) { failed++; console.error('FAIL - ' + name); console.error(error.stack); }
}
if (failed) process.exitCode = 1;
