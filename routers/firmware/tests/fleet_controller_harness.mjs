import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../package/files/usr/lib/teavpn/fleet-controller.uc', import.meta.url), 'utf8').replace(/^import[^\n]*\n/gm, '');
function setup(enrolled = true) {
  let now = 100, tick;
  const children = [], signals = {}, methods = {};
  const context = vm.createContext({ fs: { stat: () => enrolled },
    uloop: { init: () => true, process: (path, args, env, callback) => {
      const child = { path, args, env, callback, pid: () => children.length + 100 };
      children.push(child); return child;
    }, timer: (ms, callback) => { tick = callback; return { set() {} }; }, signal: (name, callback) => { signals[name] = callback; return {}; }, run() {}, end() {}, done() {} },
    connect: () => ({ publish: (name, value) => { assert.equal(name, 'teavpn.management'); Object.assign(methods, value); return {}; }, disconnect() {} }),
    time: () => now, clock: () => [now, 0], type: value => Number.isInteger(value) ? 'int' : typeof value,
    die: message => { throw new Error(message); },
  });
  vm.runInContext(source, context);
  return { children, signals, methods, tick: seconds => { now += seconds; tick(); } };
}
let app = setup(false);
assert.equal(app.children.length, 0, 'An unregistered router starts no Python polling worker');
app = setup();
assert.equal(app.children[0].args.join(' '), '/usr/lib/teavpn/fleet_agent.py run --once --independent');
assert.equal(app.children[0].env.PATH, '/usr/sbin:/usr/bin:/sbin:/bin');
app.tick(10); assert.equal(app.children.length, 1, 'No overlapping workers');
app.tick(66); assert.equal(app.children[1].path, '/bin/kill', 'A stuck worker is killed independently of VPN');
app.children[1].callback(0); app.children[0].callback(9);
app.tick(10); assert.equal(app.children[2].path, '/usr/bin/python3', 'Management recovers after a hung worker');
app.children[2].callback(0); app.methods.poll.call(); assert.equal(app.children.length, 4, 'Explicit management poll wakes a worker');
app.signals.SIGTERM(); assert.equal(app.children.at(-1).path, '/bin/kill');
console.log('Independent management supervisor: 7 checks passed');
