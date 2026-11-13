/* A public, read-only captive-portal view. No account data or credentials are
 * exposed, and no cloud request or child process runs for a browser poll. */
import * as fs from 'fs';

function error(message, status) { return {status, data: {error: {message}}}; }
function ipv4(value) {
    let bytes = iptoarr(value);
    if (!bytes) return null;
    if (length(bytes) == 16) {
        for (let i = 0; i < 10; i++) if (bytes[i] != 0) return null;
        if (bytes[10] != 255 || bytes[11] != 255) return null;
        bytes = slice(bytes, 12);
    }
    return length(bytes) == 4 ? bytes : null;
}
function network_metadata(data) {
    let bytes = ipv4(data?.gateway), prefix = data?.prefixLength;
    if (!bytes || type(prefix) != 'int' || prefix < 16 || prefix > 30
        || !(bytes[0] == 10 || (bytes[0] == 172 && bytes[1] >= 16 && bytes[1] <= 31)
            || (bytes[0] == 192 && bytes[1] == 168))) return null;
    return {gateway: arrtoip(bytes), bytes, prefix};
}
function vpn_client(value, network) {
    let bytes = ipv4(value);
    if (!bytes || !network || arrtoip(bytes) == network.gateway) return false;
    let remaining = network.prefix, is_network = true, is_broadcast = true;
    for (let i = 0; i < 4; i++) {
        let bits = remaining > 8 ? 8 : remaining > 0 ? remaining : 0;
        let mask = (255 << (8 - bits)) & 255;
        if ((bytes[i] & mask) != (network.bytes[i] & mask)) return false;
        if ((bytes[i] & (255 ^ mask)) != 0) is_network = false;
        if ((bytes[i] & (255 ^ mask)) != (255 ^ mask)) is_broadcast = false;
        remaining -= bits;
    }
    return !is_network && !is_broadcast;
}
function origin_valid(env, network) {
    let host = env.HTTP_HOST || '';
    /* This endpoint belongs to the isolated VPN subnet, not arbitrary private
     * hosts. Refuse DNS rebinding, other LANs, WAN and redirected foreign Host. */
    if (!network || index([network.gateway, network.gateway + ':80', network.gateway + ':2080'], host) < 0
        || !vpn_client(env.REMOTE_ADDR, network)) return false;
    if (env.HTTP_ORIGIN && env.HTTP_ORIGIN != (env.HTTPS == 'on' ? 'https' : 'http') + '://' + host) return false;
    return env.HTTP_SEC_FETCH_SITE != 'cross-site';
}
function text(value, limit) {
    return type(value) == 'string' && length(value) <= limit && !match(value, /[[:cntrl:]]/) ? value : '';
}
function action_url(value, network) {
    if (type(value) != 'string' || length(value) > 2048 || match(value, /[[:space:][:cntrl:]]/) || index(value, '\\') >= 0) return null;
    let admin = 'http://' + network.gateway + '/teavpn/';
    if (value == '/teavpn/' || value == admin) return admin;
    /* Only the actual TeaVPN site may receive a renewal action. No userinfo,
     * arbitrary ports, suffix domains, scheme-relative URLs or redirects. */
    if (match(value, /^https:\/\/vpntea\.store(\/.*)?$/)) return value;
    return null;
}
function unavailable(network, reason) {
    return {required: false, reason: reason || 'unknown',
        title: 'Проверяем доступ к TeaVPN',
        message: 'Сейчас роутер не может подтвердить состояние VPN. Это не означает, что подписка закончилась. Для обычного интернета подключитесь к сети без VPN.',
        actionLabel: 'Открыть настройки роутера', actionUrl: 'http://' + network.gateway + '/teavpn/',
        portalUrl: 'http://' + network.gateway + ':2080/', ssid: ''};
}
/* Kept separate from the CGI entrypoint for isolated native fixture tests. */
function handle(env) {
    if ((env.REQUEST_METHOD || 'GET') != 'GET') return error('Метод не поддерживается', 405);
    let raw = fs.readfile('/tmp/teavpn/public-portal.json', 16385);
    if (raw == null || length(raw) > 16384) return error('Состояние TeaVPN пока недоступно', 503);
    let snapshot;
    try { snapshot = json(raw); } catch (e) { return error('Состояние TeaVPN пока недоступно', 503); }
    let network = network_metadata(snapshot?.data);
    if (snapshot?.version != 1 || !network) return error('Состояние TeaVPN пока недоступно', 503);
    if (env.TEAVPN_PORTAL_REDIRECT == '1') {
        if (!vpn_client(env.REMOTE_ADDR, network)) return error('Страница доступна из Wi-Fi-сети TeaVPN', 403);
        /* Captive HTTP probes intentionally have a foreign Host. Redirect only:
         * never echo the requested URL, Host, Origin, cookies or account data. */
        return {status: 302, location: 'http://' + network.gateway + ':2080/index.html', data: {}};
    }
    if (!origin_valid(env, network)) return error('Страница доступна из Wi-Fi-сети TeaVPN', 403);
    if (replace(env.PATH_INFO || '', /^\/+|\/+$/g, '') != 'status') return error('Неизвестный запрос', 404);
    let clock_value = clock(true);
    let now = clock_value ? clock_value[0] + clock_value[1] / 1000000000.0 : 0;
    if (snapshot?.version != 1 || type(snapshot.data) != 'object'
        || (type(snapshot.sampledAt) != 'int' && type(snapshot.sampledAt) != 'double')
        || snapshot.sampledAt < 0 || snapshot.sampledAt > now + 1 || now - snapshot.sampledAt > 20)
        return {status: 200, data: unavailable(network)};
    let data = snapshot.data;
    if (index(['unpaired', 'unpaid', 'expired', 'revoked', 'unknown', 'offline', 'ready'], data.reason) < 0
        || type(data.required) != 'bool'
        || (index(['unpaired', 'unpaid', 'expired', 'revoked'], data.reason) >= 0 && !data.required)
        || (data.reason == 'ready' && data.required))
        return {status: 200, data: unavailable(network)};
    let title = text(data.title, 256), message = text(data.message, 2048), label = text(data.actionLabel, 128);
    if (!title || !message || !label) return {status: 200, data: unavailable(network)};
    /* Construct a narrow view instead of returning the producer object: future
     * private fields can never accidentally become a public account endpoint. */
    return {status: 200, data: {required: data.required, reason: data.reason, title, message,
        actionLabel: label, actionUrl: action_url(data.actionUrl, network) || 'http://' + network.gateway + '/teavpn/',
        portalUrl: 'http://' + network.gateway + ':2080/', ssid: text(data.ssid, 128)}};
}

/* CGI entrypoint: errors never include raw exceptions or private file data. */
let reply;
try { reply = handle(getenv()); }
catch (e) { reply = error('Состояние TeaVPN пока недоступно', 503); }
let phrase = ({'200': 'OK', '302': 'Found', '403': 'Forbidden', '404': 'Not Found', '405': 'Method Not Allowed', '503': 'Service Unavailable'})[reply.status] || 'Error';
printf('Status: %d %s\r\n', reply.status, phrase);
if (reply.location) printf('Location: %s\r\n', reply.location);
printf('Content-Type: application/json; charset=utf-8\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\nContent-Security-Policy: default-src \'none\'; frame-ancestors \'none\'\r\n\r\n%J', reply.data);
