/* Management has its own supervisor, independent of VPN leases and workers. */
import * as fs from 'fs';
import * as uloop from 'uloop';
import { connect } from 'ubus';

if (!uloop.init()) die('TeaVPN: management event loop unavailable\n');
const conn = connect(null, 1);
if (!conn) die('TeaVPN: management ubus unavailable\n');
const ENV = { PATH: '/usr/sbin:/usr/bin:/sbin:/bin', PYTHONUNBUFFERED: '1' };
let active = null;
let started = 0;
let stopping = false;
let killer = null;
let next = 0;

function kill_worker() {
    if (!active || killer) return;
    let pid = active.pid();
    if (type(pid) != 'int' || pid < 2) return;
    killer = uloop.process('/bin/kill', ['-KILL', '' + pid], ENV, () => { killer = null; });
}

function poll() {
    if (stopping || active || !fs.stat('/etc/teavpn/fleet.json')) return;
    started = clock(true)[0];
    active = uloop.process('/usr/bin/python3',
        ['/usr/lib/teavpn/fleet_agent.py', 'run', '--once', '--independent'], ENV, () => {
            active = null;
            next = clock(true)[0] + 10;
        });
    if (!active) next = clock(true)[0] + 10;
}

const service = conn.publish('teavpn.management', {
    poll: { call: function(req) { next = 0; poll(); return { queued: true }; } }
});
if (!service) die('TeaVPN: management service unavailable\n');
let tick = null;
tick = uloop.timer(1000, () => {
    if (active && clock(true)[0] - started >= 75) kill_worker();
    if (clock(true)[0] >= next) poll();
    if (!stopping) tick.set(1000);
});
function shutdown() {
    stopping = true;
    tick.set();
    kill_worker();
    uloop.end();
}
const terminate = uloop.signal('SIGTERM', shutdown);
const interrupt = uloop.signal('SIGINT', shutdown);
poll();
uloop.run();
conn.disconnect();
uloop.done();
