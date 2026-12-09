#!/usr/bin/ucode
/* TeaVPN's only resident controller. Slow Python operations are serialized
 * one-shot children; the event loop never waits for an external program.
 * Sources: https://ucode-lang.org/ucode/module-uloop.html and module-ubus.html.
 */
import * as fs from 'fs';
import * as uloop from 'uloop';
import { connect } from 'ubus';
import { syslog, LOG_DAEMON, LOG_NOTICE, LOG_WARNING } from 'log';
import { refresh } from './state.uc';

const RUN = '/tmp/teavpn';
const RESULT = RUN + '/worker-result.json';
const WORKER = '/usr/lib/teavpn/worker.py';
const NATIVE = '/usr/sbin/teavpnd';
const XRAY_SERVICE = '/etc/init.d/teavpn-xray';
const TASKS = fs.stat('/usr/lib/teavpn/fleet-controller.uc') &&
    match(fs.readfile('/etc/init.d/teavpn-fleet', 8192) || '', /fleet-controller\.uc/)
    ? ['apply', 'cloud', 'probe'] : ['apply', 'cloud', 'fleet', 'probe'];
const SCOPES = ['settings', 'identity', 'network', 'devices', 'fleet'];
const ENV = { PATH: '/usr/sbin:/usr/bin:/sbin:/bin', PYTHONUNBUFFERED: '1',
    GOMEMLIMIT: '64MiB', GOGC: '50' };

function monotonic() {
    let value = clock(true);
    return value ? value[0] + value[1] / 1000000000.0 : time();
}

function numeric(value) {
    return (type(value) == 'int' || type(value) == 'double') && value == value;
}

function read_object(path, limit) {
    limit = limit || 65536;
    let info = fs.stat(path);
    if (!info || info.size > limit)
        return null;
    try {
        let raw = fs.readfile(path, limit + 1);
        if (raw == null || length(raw) > limit)
            return null;
        let value = json(raw);
        return type(value) == 'object' ? value : null;
    }
    catch (e) {
        return null;
    }
}

function private_json(path, value) {
    let temporary = path + '.controller-new';
    if (!fs.writefile(temporary, sprintf('%J', value)) ||
        !fs.chmod(temporary, 0o600) || !fs.rename(temporary, path)) {
        fs.unlink(temporary);
        return false;
    }
    return true;
}

function invalidate_vpn(message) {
    let status = read_object(RUN + '/status.json') || {};
    status.connected = false;
    status.checked_at = 0;
    status.error = message;
    private_json(RUN + '/status.json', status);
}

function parse_epoch(value) {
    if (type(value) != 'string')
        return null;
    let parts = match(value, /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})$/);
    if (!parts)
        return null;
    let epoch = timegm({ year: int(parts[1]), mon: int(parts[2]),
        mday: int(parts[3]), hour: int(parts[4]), min: int(parts[5]), sec: int(parts[6]) });
    if (epoch == null)
        return null;
    if (parts[8] != 'Z') {
        let offset = (int(substr(parts[8], 1, 2)) * 60 + int(substr(parts[8], 4, 2))) * 60;
        epoch -= substr(parts[8], 0, 1) == '+' ? offset : -offset;
    }
    return epoch;
}

if (!uloop.init())
    die('TeaVPN: event loop unavailable\n');
if (!fs.stat(RUN))
    fs.mkdir(RUN, 0o700);
if (!fs.chmod(RUN, 0o700))
    die('TeaVPN: private runtime directory unavailable\n');

/* Bound native ubus reads as well. A missing bus makes procd restart us rather
 * than leaving an apparently healthy but disconnected controller resident. */
const conn = connect(null, 1);
if (!conn)
    die('TeaVPN: ubus unavailable\n');

const boot_id = trim(fs.readfile('/proc/sys/kernel/random/boot_id') || 'unknown');
const instance_id = boot_id + ':' + sprintf('%.6f', monotonic());
let sequence = 0;
let active = null;
let urgent = null;
let kill_processes = [];
let stopping = false;
let snapshot_at = 0;
let lease_until = null;
let lease_monotonic = null;
let expired_lease = null;
let stop_retry_at = null;
let stop_satisfied = false;
let failures = { apply: 0, cloud: 0, fleet: 0, probe: 0 };
let due = { apply: time(), cloud: time(), fleet: time() + 30, probe: time() + 20 };
let seen_changes = {};
let native_retry_at = 0;
let integrity_at = monotonic() + 60;
let path_failures = 0;
let path_recovery_at = 0;
let previous_health = null;
/* ucode closures bind declarations already in scope; the two callbacks below
 * refer to each other. An explicit binding is required before start_worker. */
let finish;

function native_probe_available() {
    /* The generic native probe does not inspect the separate RU-only pool. */
    if (read_object(RUN + '/lease.json')?.resilience)
        return false;
    if (time() < native_retry_at || !fs.stat(NATIVE))
        return false;
    /* Native SOCKS health cannot observe lost TPROXY rules. Periodically use
     * the bounded Python probe to audit the actual client forwarding path. */
    if (monotonic() >= integrity_at) {
        integrity_at = monotonic() + 60;
        return false;
    }
    let ready = read_object(RUN + '/native-ready.json', 4096);
    return ready && ready.protocol == 1 && type(ready.pid) == 'int' && ready.pid > 1
        && trim(fs.readfile('/proc/' + ready.pid + '/comm', 64) || '') == 'teavpnd';
}

function start_worker(record) {
    record.child = record.native
        ? uloop.process(NATIVE, ['--call-probe', '--worker-id', record.id], ENV, (code) => finish(record, code))
        : uloop.process('/usr/bin/python3', [WORKER, record.task],
            { ...ENV, TEAVPN_WORKER_ID: record.id }, (code) => finish(record, code));
    if (!record.child)
        finish(record, 255);
}

function snapshot(reason) {
    try {
        refresh(conn, reason);
    }
    catch (e) {
        /* Never log state or worker output: both can contain credentials.
         * Read APIs independently reject an old/missing snapshot. */
        warn('TeaVPN: status snapshot unavailable\n');
    }
    snapshot_at = monotonic() + 5;
}

function enqueue(task, when) {
    if (due[task] == null || when < due[task])
        due[task] = when;
}

function kill_child(child) {
    if (!child)
        return;
    let pid = child.pid();
    if (!numeric(pid) || pid < 2)
        return;
    /* uloop.process.delete() only unregisters; it does not terminate a child.
     * Spawn fixed argv without a shell and retain the watcher until reaped. */
    let killer = null;
    killer = uloop.process('/bin/kill', ['-KILL', '' + pid], ENV, (code) => {
        for (let i = 0; i < length(kill_processes); i++) {
            if (kill_processes[i] == killer) {
                splice(kill_processes, i, 1);
                break;
            }
        }
    });
    if (killer)
        push(kill_processes, killer);
}

function expire_vpn() {
    if (urgent || stopping || stop_satisfied)
        return;
    invalidate_vpn('Срок разрешения VPN истёк. Ожидается ответ сервера TeaVPN');
    let record = { child: null, started: monotonic(), timedOut: false, lease: lease_until };
    urgent = record;
    record.child = uloop.process(XRAY_SERVICE, ['stop'], ENV, (code) => {
        if (urgent != record)
            return;
        urgent = null;
        stop_retry_at = code == 0 ? null : time() + 5;
        stop_satisfied = code == 0 && lease_until == record.lease;
        /* An in-flight cloud child may have renewed the lease while stopping.
         * Reapply only after stop completed, so a late stop cannot undo start. */
        if (lease_until != null && lease_until > time())
            enqueue('apply', time() + 1);
        snapshot('worker-complete');
    });
    if (!record.child) {
        urgent = null;
        stop_retry_at = time() + 5;
    }
}

function set_lease(deadline) {
    if (deadline == null) {
        lease_until = null;
        lease_monotonic = null;
        expired_lease = null;
        return;
    }
    if (!numeric(deadline) || deadline < 0)
        return;
    /* Never extend an unchanged lease merely because NTP moved backwards.
     * Kernel nft timeouts provide an additional independent expiry guard. */
    let remaining = deadline - time();
    let next_monotonic = monotonic() + (remaining > 0 ? remaining : 0);
    if (lease_until != deadline || lease_monotonic == null || next_monotonic < lease_monotonic)
        lease_monotonic = next_monotonic;
    if (lease_until != deadline) {
        expired_lease = null;
        if (deadline > time())
            stop_satisfied = false;
    }
    lease_until = deadline;
}

function check_lease() {
    if (lease_until != null &&
        (time() >= lease_until || monotonic() >= lease_monotonic) && expired_lease != lease_until) {
        expired_lease = lease_until;
        enqueue('cloud', time());
        expire_vpn();
        snapshot('change');
    }
    if (stop_retry_at != null && time() >= stop_retry_at) {
        stop_retry_at = null;
        expire_vpn();
    }
}

function deadline(value, fallback) {
    /* A worker cannot cause an immediate respawn storm through old deadlines. */
    let next = numeric(value) && value > 0 ? value : time() + fallback;
    return next < time() + 2 ? time() + 2 : next;
}

function retry(task) {
    failures[task]++;
    let delay = 5;
    for (let i = 1; i < failures[task] && delay < 60; i++)
        delay = delay * 2 < 60 ? delay * 2 : 60;
    enqueue(task, time() + delay);
}

finish = function(record, code) {
    if (active != record)
        return;
    /* 78 is reserved for an absent/incompatible daemon before it accepts a
     * probe. Never duplicate work after a timeout or an in-flight RPC error.
     * Keep the same scheduler slot/identity and preserve current VPN health. */
    if (record.native && code == 78 && !record.timedOut) {
        native_retry_at = time() + 60;
        record.native = false;
        record.started = monotonic();
        fs.unlink(RESULT);
        start_worker(record);
        return;
    }
    active = null;
    let result = read_object(RESULT);
    fs.unlink(RESULT);
    let valid = code == 0 && !record.timedOut && result &&
        result.task == record.task && result.workerId == record.id &&
        (result.leaseExpiresAt == null || numeric(result.leaseExpiresAt));
    if (!valid) {
        retry(record.task);
        invalidate_vpn('Не удалось обновить состояние VPN. Выполняется повторная проверка');
    }
    else {
        if (record.task == 'apply' && result.error && !numeric(result.retryApplyAt))
            retry('apply');
        else
            failures[record.task] = 0;
        set_lease(result.stopRequired ? 0 : result.leaseExpiresAt);
        if (record.task == 'probe' && !record.native)
            integrity_at = monotonic() + 60;
        if (record.task == 'probe' && !result.stopRequired && lease_until != null && lease_until > time()) {
            let health = read_object(RUN + '/status.json') || {};
            if (numeric(health.checked_at) && health.checked_at > time() - 45 && health.checked_at <= time() + 5) {
                let connected = health.connected === true;
                let config = read_object('/etc/teavpn/settings.json') || {};
                if (previous_health !== connected) {
                    let history = read_object(RUN + '/health-events.json') || { events: [] };
                    if (type(history.events) != 'array') history.events = [];
                    push(history.events, { at: time(), connected, country: config.country });
                    if (length(history.events) > 64) splice(history.events, 0, length(history.events) - 64);
                    private_json(RUN + '/health-events.json', history);
                    syslog(LOG_DAEMON | (connected ? LOG_NOTICE : LOG_WARNING),
                        connected ? 'TeaVPN: VPN path recovered' : 'TeaVPN: VPN path unavailable');
                    previous_health = connected;
                }
                path_failures = connected ? 0 : path_failures + 1;
                if (path_failures >= 2 && monotonic() >= path_recovery_at && config.enabled) {
                    if (private_json(RUN + '/recover-route.json', { requested_at: time(), country: config.country })) {
                        path_recovery_at = monotonic() + 60;
                        enqueue('cloud', time());
                        warn('TeaVPN: refreshing authorized VPN route after failed probes\n');
                    }
                }
            }
        }
        /* A fleet/settings apply may discover a new country or pairing code;
         * it must advance a previous long cloud deadline immediately. */
        if (result.nextCloudAt != null)
            enqueue('cloud', deadline(result.nextCloudAt, 60));
        if (result.nextFleetAt != null)
            enqueue('fleet', deadline(result.nextFleetAt, 30));
        if (record.task == 'probe')
            enqueue('probe', time() + 20);
        if (numeric(result.retryApplyAt))
            enqueue('apply', deadline(result.retryApplyAt, 5));
        if (result.stopRequired)
            expire_vpn();
        if (result.applied && !result.stopRequired && lease_until != null && lease_until > time())
            enqueue('probe', time() + 1);
    }
    check_lease();
    snapshot('worker-complete');
};

function ota_preflight_active() {
    let record = read_object(RUN + '/ota-heavy.json', 4096);
    if (!record || type(record.pid) != 'int' || record.pid < 2 ||
        type(record.created_at) != 'int' || type(record.expires_at) != 'int' ||
        record.expires_at <= time() || record.created_at > time() + 5 ||
        record.expires_at <= record.created_at || record.expires_at - record.created_at > 120)
        return false;
    let command = fs.readfile('/proc/' + record.pid + '/cmdline', 4096);
    return command != null &&
        index(split(command, '\x00'), '/usr/libexec/teavpn-ota/updater.py') >= 0;
}

function dispatch() {
    /* The one-shot installer drains the same worker lock before compiling.
     * Keep expiry and prepared snapshots live while avoiding concurrent heavy
     * Python workers; a crashed installer or stale marker cannot block us. */
    if (active || urgent || stopping || ota_preflight_active())
        return;
    for (let i = 0; i < length(TASKS); i++) {
        let task = TASKS[i];
        if (due[task] == null || due[task] > time())
            continue;
        due[task] = null;
        fs.unlink(RESULT);
        let id = instance_id + ':' + (++sequence);
        let record = { task, id, child: null, started: monotonic(), timedOut: false,
            native: task == 'probe' && native_probe_available() };
        active = record;
        start_worker(record);
        return;
    }
}

function change_generation(scope) {
    let marker = read_object(RUN + '/changed-' + scope + '.json', 4096);
    return marker && type(marker.generation) == 'string' &&
        match(marker.generation, /^[0-9a-f]{32}$/) ? marker.generation : null;
}

function changed(scope) {
    if (index(SCOPES, scope) < 0)
        return false;
    /* The marker is written before best-effort ubus notification. Remember the
     * generation here too, so a successful RPC does not enqueue it twice. */
    seen_changes[scope] = change_generation(scope);
    if (scope == 'settings' || scope == 'identity' || scope == 'network')
        enqueue('apply', time());
    if (scope == 'settings' || scope == 'identity')
        enqueue('cloud', time());
    if (scope == 'fleet')
        enqueue('fleet', time());
    snapshot('change');
    return true;
}

function recover_changes() {
    for (let i = 0; i < length(SCOPES); i++) {
        let scope = SCOPES[i];
        let generation = change_generation(scope);
        if (generation != null && seen_changes[scope] != generation)
            changed(scope);
    }
}

const service = conn.publish('teavpn', {
    changed: {
        args: { scope: 'string' },
        call: (request) => {
            /* libubus passes one request, with the payload in request.args. */
            let args = request.args;
            if (type(args) != 'object' || type(args.scope) != 'string' || !changed(args.scope)) {
                request.error(2);
                return;
            }
            request.reply({ ok: true, queued: true });
        }
    }
});
if (!service)
    die('TeaVPN: controller registration failed\n');

/* Restore expiry from the private current-boot lease, never a stale worker ACK. */
let settings = read_object('/etc/teavpn/settings.json') || {};
let lease = read_object(RUN + '/lease.json') || {};
if (settings.enabled) {
    let until = lease.country == settings.country ? parse_epoch(lease.valid_until) : null;
    set_lease(until == null ? 0 : until);
}
invalidate_vpn('Проверяется подключение VPN');
snapshot('startup');
check_lease();
recover_changes();

/* Cheap clocks only between scheduled work. No repeated configuration render,
 * firewall invocation, shell command or Python process occurs on this tick. */
let tick = null;
tick = uloop.timer(1000, () => {
    check_lease();
    recover_changes();
    if (active && monotonic() - active.started >= 60 && !active.timedOut) {
        active.timedOut = true;
        kill_child(active.child);
        invalidate_vpn('Проверка VPN превысила время ожидания');
    }
    if (urgent && monotonic() - urgent.started >= 15 && !urgent.timedOut) {
        urgent.timedOut = true;
        kill_child(urgent.child);
    }
    if (monotonic() >= snapshot_at)
        snapshot('timer');
    dispatch();
    if (!stopping)
        tick.set(1000);
});

function shutdown() {
    if (stopping)
        return;
    stopping = true;
    tick.set();
    if (active)
        kill_child(active.child);
    /* Xray remains supervised separately. Its kernel lease gate and the
     * independent procd service keep ordinary LAN/WAN networking untouched. */
    uloop.end();
}

const terminate = uloop.signal('SIGTERM', shutdown);
const interrupt = uloop.signal('SIGINT', shutdown);
const hangup = uloop.signal('SIGHUP', () => changed('settings'));
dispatch();
uloop.run();
conn.disconnect();
uloop.done();
