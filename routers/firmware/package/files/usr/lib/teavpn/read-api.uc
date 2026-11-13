/* GET status/vpn/updates: native rpcd authentication and prepared JSON. There is
 * no configuration/inventory collection or child process on a browser poll. */
import * as fs from 'fs';
import { connect } from 'ubus';

function error(message, status) { return {status: status || 503, data: {error: {message}}}; }
function private_address(value) {
    let bytes = iptoarr(value);
    if (!bytes) return false;
    if (length(bytes) == 16) {
        let mapped = true;
        for (let i = 0; i < 10; i++) if (bytes[i] != 0) mapped = false;
        if (mapped && bytes[10] == 255 && bytes[11] == 255) bytes = slice(bytes, 12);
    }
    if (length(bytes) == 4) return bytes[0] == 10 || bytes[0] == 127
        || (bytes[0] == 172 && bytes[1] >= 16 && bytes[1] <= 31)
        || (bytes[0] == 192 && bytes[1] == 168) || (bytes[0] == 169 && bytes[1] == 254);
    if ((bytes[0] & 254) == 252 || (bytes[0] == 254 && (bytes[1] & 192) == 128)) return true;
    for (let i = 0; i < 15; i++) if (bytes[i] != 0) return false;
    return bytes[15] == 1;
}
function origin_valid(env) {
    let host = env.HTTP_HOST || '';
    let parsed = match(host, /^(\[([a-fA-F0-9:.]+)\]|([a-zA-Z0-9.-]+))(:([0-9]{1,5}))?$/);
    if (!parsed || (parsed[5] && (+parsed[5] < 1 || +parsed[5] > 65535))) return false;
    let name = lc(parsed[2] || parsed[3]);
    if (index(['teavpn.lan', 'openwrt.lan', 'router.lan', 'miwifi.com', 'router.miwifi.com'], name) < 0 && !private_address(name)) return false;
    if (!private_address(env.REMOTE_ADDR)) return false;
    if (env.HTTP_ORIGIN && env.HTTP_ORIGIN != (env.HTTPS == 'on' ? 'https' : 'http') + '://' + host) return false;
    return env.HTTP_SEC_FETCH_SITE != 'cross-site';
}
function session_id(env) {
    for (let part in split(env.HTTP_COOKIE || '', ';')) {
        let parts = split(trim(part), '=', 2);
        if (parts[0] == 'teavpn_session' && type(parts[1]) == 'string' && match(parts[1], /^[a-f0-9]{32}$/)) return parts[1];
    }
    return null;
}
function stale(data, path) {
    if (path == 'vpn') {
        data.connected = false;
        data.error = 'Состояние VPN не обновлено. Обновите страницу.';
    } else {
        data.router.online = false;
        data.router.wanKnown = false;
        data.router.wanConnected = false;
        data.router.wanIp = null;
        data.router.wanError = 'Состояние WAN не обновлено. Обновите страницу.';
        data.router.traffic = {downloadMbps: null, uploadMbps: null, sampleSeconds: 0, windowSeconds: 60, available: false};
        for (let device in data.devices || []) device.online = false;
    }
    return data;
}
/* Kept separate from the CGI entrypoint for native fixture tests. */
function handle(env, conn) {
    if (!origin_valid(env)) return error('Панель доступна только из локальной сети; запрос с другого сайта запрещён', 403);
    if ((env.REQUEST_METHOD || 'GET') != 'GET') return error('Метод не поддерживается', 405);
    let path = replace(env.PATH_INFO || '', /^\/+|\/+$/g, '');
    if (path != 'status' && path != 'vpn' && path != 'updates') return error('Неизвестный запрос', 404);
    let sid = session_id(env);
    if (!sid) return error('Войдите в панель роутера', 401);
    let session = null;
    try { session = conn?.call('session', 'list', {ubus_rpc_session: sid}); } catch (e) {}
    if (session?.ubus_rpc_session != sid || session?.data?.username != 'root') return error('Войдите в панель роутера', 401);
    let raw = fs.readfile('/tmp/teavpn/public-' + path + '.json', 524289);
    if (raw == null || length(raw) > 524288) return error('Состояние роутера готовится. Обновите страницу.', 503);
    let snapshot;
    try { snapshot = json(raw); } catch (e) { return error('Состояние роутера временно недоступно', 503); }
    let clock_value = clock(true);
    let now = clock_value ? clock_value[0] + clock_value[1] / 1000000000.0 : 0;
    if (snapshot?.version != 1 || type(snapshot.data) != 'object' || (type(snapshot.sampledAt) != 'int' && type(snapshot.sampledAt) != 'double')
        || snapshot.sampledAt < 0 || snapshot.sampledAt > now + 1 || (path == 'status' && (type(snapshot.data.router) != 'object' || type(snapshot.data.devices) != 'array')))
        return error('Состояние роутера временно недоступно', 503);
    if (path == 'updates') {
        if (snapshot.data.error) return error('Не удалось прочитать настройки обновлений', 503);
        if (now - snapshot.sampledAt > 20) return error('Состояние обновлений не обновлено. Обновите страницу.', 503);
        if (type(snapshot.data.policy) != 'object' || type(snapshot.data.status) != 'object'
            || type(snapshot.data.enrolled) != 'bool' || type(snapshot.data.updaterAvailable) != 'bool'
            || (snapshot.data.offer != null && type(snapshot.data.offer) != 'object'))
            return error('Состояние обновлений временно недоступно', 503);
        return {status: 200, data: snapshot.data};
    }
    let data = now - snapshot.sampledAt > 20 ? stale(snapshot.data, path) : snapshot.data;
    if (path == 'status') {
        let current = iptoarr(env.REMOTE_ADDR);
        let address = current ? arrtoip(current) : null;
        for (let device in data.devices) {
            device.isCurrent = !!(address && index(device.ips || [], address) >= 0);
            device.currentWifi = device.isCurrent && index(['2g', '5g', 'Vpn5g'], device.wifiRole) >= 0 ? device.wifiRole : null;
        }
    }
    return {status: 200, data};
}

/* CGI entrypoint. Errors never include a raw exception or private file data. */
let reply;
let connection;
try { connection = connect(null, 2); reply = handle(getenv(), connection); }
catch (e) { reply = error('Служба TeaVPN временно недоступна', 503); }
connection?.disconnect();
let phrase = ({'200': 'OK', '401': 'Unauthorized', '403': 'Forbidden', '404': 'Not Found', '405': 'Method Not Allowed', '503': 'Service Unavailable'})[reply.status] || 'Error';
printf('Status: %d %s\r\nContent-Type: application/json; charset=utf-8\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nReferrer-Policy: same-origin\r\n\r\n%J', reply.status, phrase, reply.data);
