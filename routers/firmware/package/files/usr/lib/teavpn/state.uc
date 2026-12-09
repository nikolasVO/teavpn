/* Resident controller telemetry. No child processes and no private fields in
 * snapshots. The CGI reader only authenticates and reads these ready results. */
import * as fs from 'fs';
import * as rtnl from 'rtnl';

const RUN = '/tmp/teavpn';
const CONFIG = '/etc/teavpn';
const ROLES = ['2g', '5g', 'Vpn5g'];
let wifi_cache = null;
let inventory_cache = null;
let inventory_at = -100;
let traffic_samples = [];
let traffic_device = null;
let portal_network = {};

function object(value) { return type(value) == 'object' ? value : {}; }
function array(value) { return type(value) == 'array' ? value : []; }
function text(value, limit) { return type(value) == 'string' ? substr(value, 0, limit || 256) : null; }
function bounded_json(path, fallback, limit) {
    let raw = fs.readfile(path, (limit || 262144) + 1);
    if (raw == null) return fallback;
    if (length(raw) > (limit || 262144)) return fallback;
    try { return json(raw); } catch (e) { return fallback; }
}
function bus(conn, name, method, value) {
    try { return object(conn.call(name, method, value || {})); } catch (e) { return {}; }
}
function monotonic() {
    let value = clock(true);
    return value ? value[0] + value[1] / 1000000000.0 : 0;
}
function publish(name, data, sampled) {
    fs.mkdir(RUN);
    if (!fs.chmod(RUN, 0o700)) die('Cannot protect status directory');
    let path = RUN + '/public-' + name + '.json';
    let temporary = path + '.new';
    let handle = fs.open(temporary, 'w', 0o600);
    if (!handle || !fs.chmod(temporary, 0o600)) die('Cannot prepare status');
    let serialized = sprintf('%J', {version: 1, sampledAt: sampled, data});
    let written = handle.write(serialized);
    let closed = handle.close();
    if (written != length(serialized) || !closed || !fs.rename(temporary, path)) {
        fs.unlink(temporary);
        die('Cannot publish status');
    }
}

/* Match networking.wifi_roles without retaining keys in the public result. */
function wifi_roles(values) {
    values = object(values);
    let result = {};
    let sections = keys(values);
    sort(sections, (a, b) => (values[a].disabled == '1') - (values[b].disabled == '1'));
    for (let name in sections) {
        let value = object(values[name]);
        if (value['.type'] != 'wifi-iface' || value.mode != 'ap' || !match(name, /^[a-zA-Z0-9_]+$/)) continue;
        let radio = object(values[value.device]);
        let band = radio.band || ({'11g': '2g', '11a': '5g'})[radio.hwmode];
        let networks = type(value.network) == 'array' ? value.network : split(value.network || '', /\s+/);
        let role = band == '5g' && index(networks, 'teavpn') >= 0 ? 'Vpn5g' : index(networks, 'lan') >= 0 ? band : null;
        if (index(ROLES, role) >= 0 && !result[role]) result[role] = {section: name, value};
    }
    return result;
}
function wifi_public(wifi) {
    let result = {splitConfigured: true};
    for (let role in ROLES) {
        let value = object(wifi[role]?.value);
        let protected = value.encryption != 'none';
        let valid_key = type(value.key) == 'string' && match(value.key, /^[\x20-\x7e]{8,63}$/)
            && value.key == trim(value.key, ' ');
        result['ssid' + role] = text(value.ssid, 128) || '';
        result['security' + role] = protected ? 'protected' : 'open';
        result['hasPassword' + role] = !!(protected && valid_key);
        result.splitConfigured = result.splitConfigured && !!wifi[role];
    }
    return result;
}
function normalize_mac(value) {
    if (type(value) != 'string' || !match(value, /^[a-fA-F0-9]{2}(:[a-fA-F0-9]{2}){5}$/)) return null;
    value = lc(value);
    return (hex(substr(value, 0, 2)) & 1) || value == '00:00:00:00:00:00' ? null : value;
}
function normalize_ip(value) {
    let bytes = iptoarr(value);
    if (!bytes || (length(bytes) == 4 && (bytes[0] >= 224 || bytes[0] == 0))
        || (length(bytes) == 16 && bytes[0] == 255)) return null;
    if (!length(filter(bytes, byte => byte != 0))) return null;
    return arrtoip(bytes);
}
function collect_devices(conn, wifi) {
    let grouped = {};
    let saved = object(bounded_json(CONFIG + '/devices.json', {}, 262144));
    let policies = saved.version == 1 ? object(saved.devices) : {};
    for (let mac, policy in policies) {
        if (!normalize_mac(mac) || length(grouped) >= 256) continue;
        grouped[mac] = {name: 'Устройство', mac, ips: [], connection: 'Не подключено', online: false};
    }
    function observe(mac, ip, name, online, connection, role) {
        mac = normalize_mac(mac);
        /* Bound the ready result below the CGI's half-megabyte limit even for
         * a noisy neighbour table; durable policies have a separate 256 cap. */
        if (!mac || (length(grouped) >= 512 && !grouped[mac])) return;
        let row = grouped[mac];
        if (!row) row = grouped[mac] = {name: 'Устройство', mac, ips: [], connection: 'LAN / Wi-Fi', online: false};
        ip = normalize_ip(ip);
        if (ip && index(row.ips, ip) < 0 && length(row.ips) < 8) push(row.ips, ip);
        if (type(name) == 'string' && name != '*' && length(trim(name))) row.name = substr(name, 0, 256);
        if (online) row.online = true;
        if (role) row.wifiRole = role;
        if (connection && (role || !row.wifiRole)) row.connection = connection;
    }
    let now = time();
    let leases = fs.readfile('/tmp/dhcp.leases', 262144) || '';
    for (let line in split(leases, '\n')) {
        let parts = split(trim(line), /\s+/);
        if (length(parts) >= 4 && (parts[0] == '0' || +parts[0] > now))
            observe(parts[1], parts[2], parts[3], false, null, null);
    }
    let lan = bus(conn, 'network.interface.lan', 'status');
    let vpn = wifi.Vpn5g ? bus(conn, 'network.interface.teavpn', 'status') : {};
    let bridges = {};
    bridges[lan.l3_device || 'br-lan'] = 'LAN / Wi-Fi';
    if (wifi.Vpn5g) bridges[vpn.l3_device || 'br-teavpn'] = 'Wi-Fi · VPN';
    let neighbors = rtnl.request(rtnl.const.RTM_GETNEIGH, rtnl.const.NLM_F_DUMP, {}) || [];
    for (let neighbor in array(neighbors)) {
        if (!bridges[neighbor.dev] || (neighbor.state & (rtnl.const.NUD_FAILED | rtnl.const.NUD_INCOMPLETE))) continue;
        observe(neighbor.lladdr, neighbor.dst, null,
            neighbor.state & (rtnl.const.NUD_REACHABLE | rtnl.const.NUD_DELAY | rtnl.const.NUD_PROBE | rtnl.const.NUD_PERMANENT),
            bridges[neighbor.dev], null);
    }
    let sections = {};
    for (let role in ROLES) if (wifi[role]) sections[wifi[role].section] = role;
    let wireless = bus(conn, 'network.wireless', 'status');
    for (let radio in values(wireless)) {
        for (let ap in array(radio.interfaces)) {
            let role = sections[ap.section];
            if (!role || type(ap.ifname) != 'string' || !match(ap.ifname, /^[a-zA-Z0-9_.:-]{1,15}$/)) continue;
            let clients = object(bus(conn, 'hostapd.' + ap.ifname, 'get_clients').clients);
            for (let mac, client in clients) if (client.assoc !== false)
                observe(mac, null, null, true, 'Wi-Fi · ' + (text(wifi[role].value.ssid, 128) || role), role);
        }
    }
    for (let mac, row in grouped) {
        let policy = object(policies[mac]);
        row.name = text(policy.name, 256) || row.name;
        row.internetBlocked = policy.internetBlocked === true;
        row.allowedWifi = type(policy.allowedWifi) == 'array' ? filter(ROLES, role => index(policy.allowedWifi, role) >= 0) : slice(ROLES);
        sort(row.ips, (a, b) => {
            let av = index(a, ':') >= 0, bv = index(b, ':') >= 0;
            return av - bv || (index(a, 'fe80:') == 0) - (index(b, 'fe80:') == 0) || (a < b ? -1 : a > b ? 1 : 0);
        });
        row.ip = row.ips[0] || '';
        row.isCurrent = false;
        row.currentWifi = null;
    }
    let result = values(grouped);
    sort(result, (a, b) => b.online - a.online || (lc(a.name) < lc(b.name) ? -1 : lc(a.name) > lc(b.name) ? 1 : 0)
        || (a.mac < b.mac ? -1 : a.mac > b.mac ? 1 : 0));
    return result;
}
function unknown_traffic() {
    return {downloadMbps: null, uploadMbps: null, sampleSeconds: 0, windowSeconds: 60, available: false};
}
function traffic(wan, now) {
    let name = wan.l3_device;
    if (!wan.up || type(name) != 'string' || !match(name, /^[a-zA-Z0-9_][a-zA-Z0-9_.:-]{0,14}$/)) {
        traffic_samples = []; traffic_device = null; return unknown_traffic();
    }
    let rx_text = trim(fs.readfile('/sys/class/net/' + name + '/statistics/rx_bytes', 32) || '');
    let tx_text = trim(fs.readfile('/sys/class/net/' + name + '/statistics/tx_bytes', 32) || '');
    if (!match(rx_text, /^[0-9]{1,20}$/) || !match(tx_text, /^[0-9]{1,20}$/)) {
        traffic_samples = []; traffic_device = null; return unknown_traffic();
    }
    let rx = +rx_text, tx = +tx_text;
    let last = traffic_samples[length(traffic_samples) - 1];
    if (name != traffic_device || (last && (now - last[0] > 60 || now <= last[0] || rx < last[1] || tx < last[2]))) traffic_samples = [];
    traffic_device = name;
    traffic_samples = filter(traffic_samples, sample => sample[0] >= now - 60);
    if (!length(traffic_samples) || now - traffic_samples[length(traffic_samples) - 1][0] >= 1)
        push(traffic_samples, [now, rx, tx]);
    if (length(traffic_samples) > 62) shift(traffic_samples);
    if (length(traffic_samples) < 2) return unknown_traffic();
    let first = traffic_samples[0];
    last = traffic_samples[length(traffic_samples) - 1];
    let elapsed = last[0] - first[0];
    if (elapsed < 1) return unknown_traffic();
    return {downloadMbps: +sprintf('%.3f', (last[1] - first[1]) * 8.0 / elapsed / 1000000.0),
        uploadMbps: +sprintf('%.3f', (last[2] - first[2]) * 8.0 / elapsed / 1000000.0),
        sampleSeconds: +sprintf('%.3f', elapsed), windowSeconds: 60, available: true};
}
function timestamp(value) {
    if (type(value) != 'string') return 0;
    let parts = match(value, /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})$/);
    if (!parts) return 0;
    let result = timegm({year: +parts[1], mon: +parts[2], mday: +parts[3], hour: +parts[4], min: +parts[5], sec: +parts[6]}) || 0;
    if (parts[8] != 'Z') {
        let offset = (+substr(parts[8], 1, 2) * 60 + +substr(parts[8], 4, 2)) * 60;
        result += substr(parts[8], 0, 1) == '+' ? -offset : offset;
    }
    return result;
}
function utc_timestamp(value) {
    let date = gmtime(value);
    return sprintf('%04d-%02d-%02dT%02d:%02d:%02dZ', date.year, date.mon, date.mday, date.hour, date.min, date.sec);
}
function vpn_context() {
    return {config: object(bounded_json(CONFIG + '/settings.json', {})),
        device: object(bounded_json(CONFIG + '/device.json', {})),
        cached: object(bounded_json(RUN + '/cloud.json', {})),
        runtime: object(bounded_json(RUN + '/status.json', {})),
        lease: object(bounded_json(RUN + '/lease.json', {}))};
}
function vpn_public(defaults, context) {
    context = context || vpn_context();
    let config = context.config, device = context.device, cached = context.cached, runtime = context.runtime;
    let now = time();
    let pairing = {paired: !!device.access_token};
    let lease = object(context.lease), observed = timestamp(lease.route_observed_at);
    let effective = lease.country == config.country && type(lease.effective_country) == 'string'
        && match(lease.effective_country, /^[A-Z]{2}$/) && observed > 0 && now >= observed && now - observed <= 180
        && timestamp(lease.valid_until) > now ? lease.effective_country : null;
    if (pairing.paired && type(device.id) == 'string' && match(device.id, /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/)) pairing.deviceId = device.id;
    if (device.device_code && device.expires_at > now) {
        pairing.userCode = text(device.user_code, 128);
        pairing.verificationUri = text(device.verification_uri, 2048);
        pairing.verificationUriComplete = text(device.verification_uri_complete, 2048);
        pairing.expiresAt = utc_timestamp(device.expires_at);
        pairing.interval = 5;
    }
    let subscription = object(cached.subscription);
    let expiry = timestamp(subscription.expires_at);
    let expired = !!(subscription.expires_at && expiry > 0 && expiry <= now);
    let rejected = cached.access_rejected == 'revoked' || cached.access_rejected == 'denied';
    let status = subscription.status == 'unpaid' || expired || rejected ? 'unpaid' : subscription.status == 'active'
        && (!subscription.expires_at || expiry > now)
        ? ({max_forever: 'lifetime', max_12m: 'annual'})[subscription.plan_code] || 'active' : 'unknown';
    let policy = object(bounded_json(CONFIG + '/pinned-ru-state.json', {}));
    let strictPolicy = {enrolled: !!policy.enrolled, received_policy_version: policy.received_policy_version,
        applied_policy_version: policy.applied_policy_version, policy_application_status: text(policy.policy_application_status, 64)};
    return {enabled: !!config.enabled, directAllowed: !!(!policy.enrolled && config.allow_vpn_direct && !config.enabled), strictPolicy,
        connected: !!(config.enabled && runtime.connected && runtime.checked_at > now - 45 && runtime.checked_at <= now + 5),
        error: text(runtime.error, 512), selectedCountry: text(config.country, 64),
        effectiveCountry: effective, failoverActive: !!(effective && effective != config.country),
        directFallbackActive: !!(config.enabled && lease.resilience && timestamp(lease.valid_until) > now
            && runtime.connected && runtime.checked_at > now - 45 && runtime.checked_at <= now + 5
            && runtime.ru_available === false),
        russianServicesAvailable: lease.resilience && runtime.checked_at > now - 45
            && runtime.checked_at <= now + 5 && type(runtime.ru_available) == 'bool' ? runtime.ru_available : null,
        countries: map(slice(array(cached.countries), 0, 256), country => ({id: text(country.code, 64), name: text(country.name, 128)})),
        subscription: {status, label: text(subscription.label, 128), expired, expiresAt: text(subscription.expires_at, 128), paymentUrl: text(defaults.website_url, 2048)},
        pairing, bypassDomains: filter(slice(array(config.bypass_domains), 0, 256), value => type(value) == 'string')};
}

/* Update reads share the prepared-state path. Policy errors are isolated to
 * this result and cannot stop WAN/VPN snapshots or silently enable updates. */
function updates_policy() {
    let path = CONFIG + '/updates.json';
    let raw = fs.readfile(path, 4097);
    if (raw == null) {
        if (fs.lstat && fs.lstat(path)) return null;
        return {mode: 'automatic', channel: 'stable', window_start: 3, window_end: 5};
    }
    if (length(raw) > 4096) return null;
    let policy;
    try { policy = json(raw); } catch (e) { return null; }
    if (type(policy) != 'object' || length(keys(policy)) != 4
        || index(['automatic', 'notify', 'manual'], policy.mode) < 0
        || index(['pilot', 'stable'], policy.channel) < 0
        || type(policy.window_start) != 'int' || policy.window_start < 0 || policy.window_start > 23
        || type(policy.window_end) != 'int' || policy.window_end < 0 || policy.window_end > 23) return null;
    return {mode: policy.mode, channel: policy.channel, window_start: policy.window_start, window_end: policy.window_end};
}
function updates_file(path, private) {
    let info = fs.lstat ? fs.lstat(path) : null;
    return info && info.type == 'file' && info.uid == 0 && !(info.mode & (private ? 0o077 : 0o022));
}
function updates_enrolled() {
    let parent = fs.lstat ? fs.lstat(CONFIG) : null;
    if (!parent || parent.type != 'directory' || parent.uid != 0 || (parent.mode & 0o077)
        || !updates_file(CONFIG + '/fleet.json', true)) return false;
    let registration = object(bounded_json(CONFIG + '/fleet.json', {}, 65536));
    if (registration.version != 1 || registration.disabled) return false;
    for (let key in ['agent_id', 'router_id', 'agent_token'])
        if (type(registration[key]) != 'string' || length(registration[key]) < 1 || length(registration[key]) > 256) return false;
    return true;
}
function updates_available() {
    if (!updates_file('/usr/libexec/teavpn-ota/updater.py', false)
        || !updates_file('/usr/libexec/teavpn-ota/launch', false)) return false;
    let directory = CONFIG + '/ota-keys';
    let info = fs.lstat ? fs.lstat(directory) : null;
    if (!info || info.type != 'directory' || info.uid != 0 || (info.mode & 0o022) || !fs.glob) return false;
    for (let path in slice(array(fs.glob(directory + '/*.pub')), 0, 32))
        if (updates_file(path, false)) return true;
    return false;
}
function updates_id(value) {
    return type(value) == 'string' && match(value, /^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/);
}
function updates_public() {
    let policy = updates_policy();
    if (!policy) return {error: {message: 'Не удалось прочитать настройки обновлений'}};
    let raw = object(bounded_json(CONFIG + '/ota/state.json', {}, 131072));
    let status = {};
    for (let key in ['release_id', 'campaign_id']) if (updates_id(raw[key])) status[key] = raw[key];
    if (index(['idle', 'downloading', 'verified', 'installing', 'awaiting_health', 'healthy', 'rolled_back', 'failed', 'deferred'], raw.state) >= 0)
        status.state = raw.state;
    if (type(raw.error_code) == 'string' && match(raw.error_code, /^[A-Z][A-Z0-9_]{0,63}$/)) status.error_code = raw.error_code;
    for (let key in ['attempts', 'installed_sequence'])
        if (type(raw[key]) == 'int' && raw[key] >= 0 && raw[key] <= 2147483647) status[key] = raw[key];
    if ((type(raw.next_attempt_at) == 'int' || type(raw.next_attempt_at) == 'double')
        && raw.next_attempt_at >= 0 && raw.next_attempt_at <= 32503680000) status.next_attempt_at = raw.next_attempt_at;
    let offered = object(bounded_json(RUN + '/ota-offer.json', {}, 131072));
    let offer = null;
    if (updates_id(offered.release_id) && updates_id(offered.campaign_id) && index(['pilot', 'stable'], offered.channel) >= 0)
        offer = {release_id: offered.release_id, campaign_id: offered.campaign_id, channel: offered.channel};
    return {policy, status, offer, enrolled: updates_enrolled(), updaterAvailable: updates_available()};
}

/* This public notice deliberately distinguishes entitlement from service
 * failures. Losing WAN, a lease renewal or a health probe never changes an
 * active paid subscription into an "unpaid" claim. */
function portal_public(defaults, context, wifi, network) {
    let config = context.config, device = context.device, cached = context.cached;
    let subscription = object(cached.subscription), lease = context.lease;
    let now = time();
    let expiry = timestamp(subscription.expires_at);
    let lease_until = timestamp(lease.valid_until);
    let live_lease = config.enabled && lease.country == config.country && now < lease_until && lease_until <= now + 960;
    let paid = subscription.status == 'active' && (!subscription.expires_at || expiry > now);
    let intended = !!(config.enabled || (wifi.Vpn5g && !config.allow_vpn_direct));
    let reason = 'ready', required = false;
    if (intended) {
        if (!device.access_token) reason = 'unpaired';
        else if (cached.access_rejected == 'revoked' || cached.access_rejected == 'denied') reason = 'revoked';
        else if (subscription.expires_at && expiry > 0 && expiry <= now) reason = 'expired';
        else if (subscription.status == 'unpaid') reason = 'unpaid';
        else if (paid || live_lease) reason = context.runtime.connected && context.runtime.checked_at > now - 45
            && context.runtime.checked_at <= now + 5 ? 'ready' : 'offline';
        else reason = cached.error ? 'offline' : 'unknown';
        required = index(['unpaired', 'revoked', 'expired', 'unpaid', 'unknown'], reason) >= 0
            || (reason == 'offline' && !paid && !live_lease);
    }
    let gateway = null, prefix = null;
    for (let address in array(network['ipv4-address'])) {
        let bytes = iptoarr(address.address);
        if (bytes && length(bytes) == 4 && normalize_ip(address.address)
            && type(address.mask) == 'int' && address.mask >= 1 && address.mask <= 32) {
            gateway = arrtoip(bytes); prefix = address.mask; break;
        }
    }
    let website = text(defaults.website_url, 2048);
    // Public action URLs cannot carry credentials, scripts or header controls.
    if (!website || !match(website, /^https:\/\/[a-zA-Z0-9][a-zA-Z0-9.-]*(:[0-9]{1,5})?(\/.*)?$/)
        || match(website, /[[:space:][:cntrl:]]/) || index(website, '\\') >= 0)
        website = 'https://teavpn.cc';
    let notices = {
        unpaired: ['Подписка TeaVPN не подключена', 'Подключите роутер к аккаунту TeaVPN, чтобы использовать интернет через VPN.', 'Подключить TeaVPN'],
        unpaid: ['Нет действующей подписки TeaVPN', 'Подключите или продлите подписку, чтобы пользоваться этой Wi-Fi-сетью через VPN.', 'Подключить или продлить подписку'],
        expired: ['Подписка TeaVPN закончилась', 'Продлите подписку, чтобы снова пользоваться интернетом через VPN.', 'Продлить подписку'],
        revoked: ['Доступ TeaVPN отозван', 'Проверьте подключение роутера и подписку в своём аккаунте TeaVPN.', 'Открыть TeaVPN'],
        unknown: ['Проверяем подписку TeaVPN', 'Пока не удалось подтвердить доступ. Проверьте интернет и подключение роутера к TeaVPN.', 'Открыть TeaVPN'],
        offline: ['TeaVPN временно недоступен', 'Не удалось проверить подключение к TeaVPN. Это не означает, что подписка закончилась.', 'Открыть TeaVPN']
    };
    let notice = notices[reason] || ['TeaVPN подключён', 'Доступ через VPN подтверждён.', 'Открыть TeaVPN'];
    let local_action = reason == 'unpaired';
    if (!intended) {
        notice = ['Интернет доступен без VPN', 'VPN выключен владельцем роутера. Эта сеть использует обычное подключение к интернету.', 'Открыть настройки роутера'];
        local_action = true;
    }
    else if (paid && !config.enabled) {
        notice = ['Подписка TeaVPN активна', 'Включите VPN в настройках роутера, чтобы пользоваться этой сетью через VPN.', 'Включить VPN в настройках'];
        local_action = true;
    }
    return {required, reason, title: notice[0], message: notice[1], actionLabel: notice[2],
        actionUrl: local_action && gateway ? 'http://' + gateway + '/teavpn/' : website,
        portalUrl: gateway ? 'http://' + gateway + ':2080/' : null,
        gateway, prefixLength: prefix, ssid: text(wifi.Vpn5g?.value?.ssid, 128) || 'teavpn_5'};
}

export function refresh(conn, reason) {
    let now = monotonic();
    let defaults = object(bounded_json(CONFIG + '/defaults.json', {}));
    let wan = bus(conn, 'network.interface.wan', 'status');
    let known = type(wan.up) == 'bool';
    let addresses = array(wan['ipv4-address']);
    let routes = filter(array(wan.route), route => route.target == '0.0.0.0' && route.mask == 0);
    let route = object(routes[0]);
    let connected = !!(known && wan.up && length(addresses));
    let error = !known ? 'Не удалось прочитать состояние WAN. Обновите страницу.' : connected && length(routes) ? null
        : connected ? 'Нет маршрута к провайдеру' : wan.up ? 'Кабель WAN подключён, но провайдер не выдал IPv4-адрес'
        : 'Нет подключения к провайдеру. Проверьте кабель и настройки DHCP или PPPoE';
    if (!wifi_cache || reason != 'timer' || now - inventory_at >= 10) {
        wifi_cache = wifi_roles(bus(conn, 'uci', 'get', {config: 'wireless'}).values);
        inventory_cache = collect_devices(conn, wifi_cache);
        portal_network = wifi_cache.Vpn5g ? bus(conn, 'network.interface.teavpn', 'status') : {};
        inventory_at = now;
    }
    let status = {router: {model: text(defaults.model, 128), firmware: 'TeaVPN ' + (text(defaults.version, 64) || ''),
        uptime: int(split(fs.readfile('/proc/uptime', 128) || '0', ' ')[0]),
        wanIp: text(addresses[0]?.address, 128), online: !!(connected && length(routes)), wanConnected: connected, wanKnown: known,
        wanGateway: text(route.nexthop, 128), wanDns: filter(array(wan['dns-server']), value => type(value) == 'string'),
        wanProtocol: text(wan.proto, 32) || 'dhcp', wanError: error, internetVerified: false, traffic: traffic(wan, now)},
        wifi: wifi_public(wifi_cache), devices: inventory_cache || []};
    publish('status', status, now);
    let context = vpn_context();
    publish('vpn', vpn_public(defaults, context), now);
    publish('portal', portal_public(defaults, context, wifi_cache, portal_network), now);
    publish('updates', updates_public(), now);
    return {ok: true, sampledAt: now};
};
