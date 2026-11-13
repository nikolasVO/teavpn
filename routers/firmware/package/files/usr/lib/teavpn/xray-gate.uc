// Executed before each procd launch; all credentials remain root-only.
import * as fs from 'fs';
import { sha256 } from 'digest';

function load(path) {
    let info = fs.stat(path);
    if (!info || info.type != 'file' || info.uid != 0 || (info.mode & 0o077))
        die('private runtime file required');
    let raw = fs.readfile(path);
    if (raw == null || length(raw) > 1048576)
        die('invalid runtime file');
    return json(raw);
}

function timestamp(value) {
    let m = type(value) == 'string' ? match(value,
        /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(\.([0-9]{1,6}))?(Z|[+-][0-9]{2}:[0-9]{2})$/) : null;
    if (!m) return 0;
    let epoch = timegm({ year: +m[1], mon: +m[2], mday: +m[3],
                         hour: +m[4], min: +m[5], sec: +m[6] });
    let offset = m[9] == 'Z' ? 0 : (+substr(m[9], 1, 2) * 3600 + +substr(m[9], 4, 2) * 60) * (substr(m[9], 0, 1) == '-' ? -1 : 1);
    return epoch - offset + (m[8] ? +('0.' + m[8]) : 0);
}

try {
    let settings = load('/etc/teavpn/settings.json');
    let lease = load('/tmp/teavpn/lease.json');
    let state = load('/tmp/teavpn/runtime-state.json');
    let config = load('/tmp/teavpn/xray.json');
    let deadline = timestamp(lease.valid_until);
    let current = time();
    if (settings.enabled !== true || !settings.country || lease.country != settings.country ||
        state.configCountry != settings.country || !state.fingerprint ||
        type(state.leaseExpiresAt) != 'double' && type(state.leaseExpiresAt) != 'int')
        exit(1);
    if (deadline <= current || deadline > current + 960 || state.leaseExpiresAt <= current ||
        state.leaseExpiresAt > deadline + 0.001 ||
        state.xrayFileDigest != sha256(fs.readfile('/tmp/teavpn/xray.json')))
        exit(1);
    exit(0);
}
catch (e) {
    // Fixed exit status only: no private JSON or filesystem details in syslog.
    exit(1);
}
