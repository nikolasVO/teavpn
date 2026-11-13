const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test, beforeEach } = require('node:test');
const { webcrypto } = require('node:crypto');
const ts = require('typescript');

// Exercise the real service modules with isolated storage and fetch fixtures.
// No network requests or changes to production accounts/payments are performed.
function moduleLoader() {
  const cache = new Map();
  function load(file) {
    const absolute = path.resolve(__dirname, '../src', file);
    const filename = [absolute, `${absolute}.ts`, path.join(absolute, 'index.ts')].find((candidate) => fs.existsSync(candidate) && fs.statSync(candidate).isFile());
    if (!filename) throw new Error(`Missing fixture module: ${file}`);
    if (cache.has(filename)) return cache.get(filename).exports;
    const compiled = { exports: {} };
    cache.set(filename, compiled);
    const output = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
    }).outputText;
    const localRequire = (name) => name.startsWith('@/') ? load(name.slice(2))
      : name.startsWith('.') ? load(path.relative(path.resolve(__dirname, '../src'), path.resolve(path.dirname(filename), name))) : require(name);
    new Function('module', 'exports', 'require', output)(compiled, compiled.exports, localRequire);
    return compiled.exports;
  }
  return load;
}

let load;
let calls;
let replies;
beforeEach(() => {
  const storage = new Map();
  global.localStorage = {
    getItem: (key) => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: (key) => storage.delete(key),
    clear: () => storage.clear(),
    get length() { return storage.size; },
    key: (index) => [...storage.keys()][index] ?? null,
  };
  global.window = Object.assign(new EventTarget(), { location: { origin: 'https://vpn-free.org', protocol: 'https:', search: '' } });
  Object.defineProperty(global, 'crypto', { configurable: true, value: webcrypto });
  calls = [];
  replies = [];
  global.fetch = async (url, options) => {
    const call = { url, ...options, body: options.body ? JSON.parse(options.body) : undefined };
    calls.push(call);
    assert.ok(replies.length, `Unexpected fetch: ${options.method || 'GET'} ${url}`);
    const next = replies.shift();
    if (next instanceof Error) throw next;
    return new Response(next.status === 204 ? null : JSON.stringify(next.body), { status: next.status || 200, headers: { 'Content-Type': 'application/json' } });
  };
  delete process.env.REACT_APP_VPN_API_URL;
  delete process.env.REACT_APP_DATA_PROVIDER;
  load = moduleLoader();
});

const future = () => new Date(Date.now() + 300_000).toISOString();
const jwt = (claims = {}) => [
  Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url'),
  Buffer.from(JSON.stringify({ sub: 'user-1', role: 'user', iss: 'teavpn', aud: 'teavpn-clients', exp: Math.floor(Date.now() / 1000) + 600, ...claims })).toString('base64url'),
  'fixture-signature-not-used-for-server-authentication',
].join('.');
const session = (extra = {}) => ({ user: { id: 'user-1', name: 'Fixture', isDemo: false }, token: jwt(), method: 'email_password', isDemo: false, label: 'Сессия', createdAt: new Date().toISOString(), ...extra });
function signIn(baseUrl = '') { load('services/api/session').persistSession(session(), false, baseUrl); }
const plans = [
  { id: 'actual-30', name: 'TEA PLUS 1 месяц', duration_days: 30, price: 2990, currency: 'KZT', devices_included: 3, active: true },
  { id: 'actual-90', name: 'TEA PLUS 3 месяца', duration_days: 90, price: 7490, currency: 'KZT', devices_included: 3, active: true },
  { id: 'actual-365', name: 'TEA PLUS 12 месяцев', duration_days: 365, price: 24990, currency: 'KZT', devices_included: 3, active: true },
];
const server = { id: 'server-1', name: 'Helsinki', country: 'Финляндия', status: 'active', available_slots: 10 };
const quote = () => ({ amount_minor: 749000, currency: 'KZT', provider_minor: 150000, provider_currency: 'RUB', wallet_minor: 1500, wallet_currency: 'USD', conversion_markup_percent: 5, created_at: new Date().toISOString() });
const account = (overrides = {}) => ({ user: { id: 'user-1', name: 'Fixture' },
  subscription: { status: 'active', plan_name: 'TEA PLUS', expires_at: null, lifetime: true, device_limit: 1 },
  profiles: [{ id: 'profile-1', name: 'VPN', status: 'active', expires_at: null }],
  servers: [{ id: 'FI', available: true }, { id: 'DE', available: false }],
  devices: [{ id: 'device-1', name: 'TeaVPN Web', platform: 'web', current: true, can_revoke: true, last_seen_at: future() }],
  observed_at: new Date().toISOString(), requires_session_upgrade: true, ...overrides });
const handoff = () => ({ request_id: `mra_${'a'.repeat(24)}`, device_code: `mdd_${'b'.repeat(43)}`, user_code: '12AB-34CD', verification_url: `https://vpntea.store/api/mobile/v1/auth/telegram/open/mra_${'a'.repeat(24)}`, expires_at: future(), interval: 3, purpose: 'user' });

test('real API and same-origin gateway are the default; only explicit preview selects mock', () => {
  const config = load('config/app');
  assert.equal(config.DATA_PROVIDER, 'api');
  assert.equal(config.API_BASE_URL, '');
  assert.equal(config.DEMO_MODE_DEFAULT, false);
  window.location.search = '?preview=1';
  assert.equal(moduleLoader()('config/app').DEMO_MODE_DEFAULT, true);
});

test('API catalog preserves actual identifiers, KZT totals and only supported durations', async () => {
  replies.push({ body: plans });
  const tariffs = await new (load('services/ApiProvider').ApiProvider)('').getTariffs();
  assert.deepEqual(tariffs.map((row) => [row.id, row.backendPlanId, row.periodMonths, row.price, row.currency]), [
    ['actual-30', 'actual-30', 1, 2990, 'KZT'], ['actual-90', 'actual-90', 3, 7490, 'KZT'], ['actual-365', 'actual-365', 12, 24990, 'KZT'],
  ]);
  assert.ok(tariffs.every((row) => row.name === 'MAX' && row.category === 'standard'));
  assert.equal(tariffs.some((row) => row.periodMonths === 6 || row.category === 'vip'), false);
  assert.equal(calls[0].url, '/api/plans');
  assert.equal(calls[0].headers.has('Authorization'), false);
});

test('preview sessions, API origins and invalid JWT identities cannot cross namespaces', () => {
  const { persistSession, readSession, sessionKey } = load('services/api/session');
  const demo = session({ isDemo: true, token: 'demo-preview', user: { id: 'preview-1', isDemo: true } });
  persistSession(demo, true);
  persistSession(session(), false);
  assert.notEqual(sessionKey(true), sessionKey(false));
  assert.equal(readSession(true).token, 'demo-preview');
  assert.equal(readSession(false).user.id, 'user-1');
  assert.equal(readSession(false, 'https://different-api.example/api'), null);
  assert.throws(() => persistSession(demo, false));
  for (const token of [jwt({ role: 'superadmin' }), jwt({ sub: 'another-user' }), jwt({ iss: 'other' }), jwt({ aud: 'other' }), jwt({ exp: 1 }), 'demo-token']) {
    persistSession(session({ token }), false);
    assert.equal(readSession(false), null);
  }
});

test('gateway paths compose /api once and never forward a caller or preview credential', async () => {
  const { ApiClient } = load('services/api/http');
  for (const [base, expected] of [['', '/api/plans'], ['/api/', '/api/plans'], ['https://api.example/gateway/api', 'https://api.example/gateway/api/plans']]) {
    replies.push({ body: plans });
    await new ApiClient(base).request('/plans', { headers: { Authorization: 'Bearer accidental-secret' } }, false);
    const call = calls.at(-1);
    assert.equal(call.url, expected);
    assert.equal(call.headers.has('Authorization'), false);
    assert.equal(call.credentials, 'omit');
    assert.equal(call.redirect, 'error');
    assert.equal(call.cache, 'no-store');
  }
  await assert.rejects(new ApiClient('').request('/mobile/v1/account'), (error) => error.status === 401);
  await assert.rejects(new ApiClient('http://api.example').request('/plans', {}, false), (error) => error.status === 400);
  await assert.rejects(new ApiClient('').request('//example.com/steal', {}, false), (error) => error.status === 400);
  assert.equal(calls.length, 3);
});

test('bearer auth follows the API origin; a 401 clears only that session', async () => {
  const { ApiClient } = load('services/api/http');
  const { persistSession, readSession } = load('services/api/session');
  signIn();
  persistSession(session(), false, 'https://another.example');
  replies.push({ status: 401, body: { detail: 'Session revoked' } });
  await assert.rejects(new ApiClient('').request('/mobile/v1/account'), (error) => error.status === 401);
  assert.equal(calls[0].headers.get('Authorization'), `Bearer ${session().token}`);
  assert.equal(readSession(false), null);
  assert.ok(readSession(false, 'https://another.example'));
});

test('email uses the supported legacy web endpoint and does not invent a mobile device', async () => {
  replies.push({ body: { token: jwt(), user: { id: 'user-1', email: 'owner@example.com' } } });
  const auth = new (load('services/auth/ApiAuthProvider').ApiAuthProvider)('');
  const result = await auth.loginWithEmailPassword(' OWNER@Example.COM ', 'fixture-password');
  assert.equal(calls[0].url, '/api/auth/login-email');
  assert.deepEqual(calls[0].body, { email: 'owner@example.com', password: 'fixture-password' });
  assert.equal(result.isDemo, false);
  assert.equal(result.deviceId, undefined);
  load('services/api/session').persistSession(result, false);
  await auth.logout();
  assert.equal(calls.length, 1);
  assert.equal(load('services/api/session').readSession(false), null);
});

test('PKCE matches RFC 7636; browser handoff keeps verifier and device code private', async () => {
  const { ApiAuthProvider, pkceChallenge } = load('services/auth/ApiAuthProvider');
  assert.equal(await pkceChallenge('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'), 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM');
  const auth = new ApiAuthProvider('');
  const request = handoff();
  replies.push({ body: request }, { body: { status: 'pending' } });
  const publicRequest = await auth.startBotLogin();
  assert.deepEqual(Object.keys(calls[0].body).sort(), ['code_challenge', 'device_name', 'installation_id', 'platform', 'purpose']);
  assert.equal(calls[0].body.platform, 'web');
  assert.equal(calls[0].body.purpose, 'user');
  assert.match(calls[0].body.installation_id, /^[a-f0-9-]{36}$/);
  assert.equal(JSON.stringify(publicRequest).includes(request.device_code), false);
  assert.equal(localStorage.length, 1);
  assert.equal(await auth.checkBotLogin(request.request_id), null);
  assert.equal(calls[1].body.device_code, request.device_code);
  assert.equal(await pkceChallenge(calls[1].body.code_verifier), calls[0].body.code_challenge);
  assert.equal(calls[1].headers.has('Authorization'), false);
  const deviceId = 'bb3303c8-6f65-432a-b3c8-0346724f7bef';
  replies.push({ body: { status: 'approved', token: jwt({ mobile_sid: `mbs_${'c'.repeat(43)}` }), device_id: deviceId, user: { id: 'user-1' } } });
  const approved = await auth.checkBotLogin(request.request_id);
  assert.equal(approved.deviceId, deviceId);
  load('services/api/session').persistSession(approved, false);
  await assert.rejects(auth.checkBotLogin(request.request_id), (error) => error.status === 410);
  replies.push({ body: { revoked: true } });
  await auth.logout();
  assert.equal(calls.at(-1).method, 'DELETE');
  assert.equal(calls.at(-1).url, `/api/mobile/v1/devices/${deviceId}`);
});

test('Telegram start and approval reject expired, administrator or non-device sessions', async () => {
  const { ApiAuthProvider } = load('services/auth/ApiAuthProvider');
  for (const invalid of [{ purpose: 'admin' }, { expires_at: '2000-01-01T00:00:00Z' }, { device_code: 'short' }, { user_code: 'invalid' }]) {
    replies.push({ body: { ...handoff(), ...invalid } });
    await assert.rejects(new ApiAuthProvider('').startBotLogin(), (error) => error.status === 502);
  }
  for (const response of [
    { token: jwt({ role: 'superadmin' }), device_id: 'bb3303c8-6f65-432a-b3c8-0346724f7bef' },
    { token: jwt(), device_id: 'bb3303c8-6f65-432a-b3c8-0346724f7bef' },
    { token: jwt({ mobile_sid: `mbs_${'c'.repeat(43)}` }) },
  ]) {
    const auth = new ApiAuthProvider('');
    replies.push({ body: handoff() }, { body: { status: 'approved', user: { id: 'user-1' }, ...response } });
    await auth.startBotLogin();
    await assert.rejects(auth.checkBotLogin(handoff().request_id), (error) => error.status === 502);
  }
  assert.equal(localStorage.length, 1);
});

test('Mini App handoff confirmation binds signed start parameter, consent and entered code', async () => {
  const { handoffRequestId, getTelegramHandoff, confirmTelegramHandoff } = load('services/auth/telegramHandoff');
  const id = handoff().request_id;
  const initData = new URLSearchParams({ start_param: `mobile_${id}`, auth_date: 'fixture-signed-by-backend' }).toString();
  assert.equal(handoffRequestId(initData), id);
  assert.equal(handoffRequestId('', `?tgWebAppStartParam=mobile_${id}`), id);
  assert.equal(handoffRequestId('', `?teavpn_login=${id}`), id);
  assert.equal(handoffRequestId('start_param=mobile_invalid'), null);
  replies.push({ body: { ...handoff(), device_name: 'TeaVPN Web', platform: 'web', status: 'pending' } });
  assert.equal((await getTelegramHandoff(id)).request_id, id);
  for (const args of [[id, initData, '12AB-34CD', false], [id, '', '12AB-34CD', true], [id, initData, 'bad-code', true], [`mra_${'z'.repeat(24)}`, initData, '12AB-34CD', true]]) {
    await assert.rejects(confirmTelegramHandoff(...args), (error) => error.status === 400);
  }
  assert.equal(calls.length, 1);
  replies.push({ body: { confirmed: true } });
  await confirmTelegramHandoff(id, initData, '12AB-34CD', true);
  assert.deepEqual(calls.at(-1).body, { request_id: id, init_data: initData, user_code: '12AB-34CD', consent: true });
  assert.equal(calls.at(-1).headers.has('Authorization'), false);
  replies.push({ body: { ...handoff(), purpose: 'admin' } });
  await assert.rejects(getTelegramHandoff(id), (error) => error.status === 410);
});

test('subscription adapter preserves lifetime, wallet renewal state and unknown certificate state', () => {
  const { mapSubscriptions } = load('services/api/adapters');
  const [grant] = mapSubscriptions(account());
  assert.equal(grant.lifetime, true);
  assert.equal(grant.expiresAt, null);
  assert.equal(grant.autoRenew, undefined);
  assert.equal(grant.canAutoRenew, false);
  assert.equal(grant.renewalSource, undefined);
  const [paid] = mapSubscriptions(account({ profiles: [{ id: 'profile-1', status: 'active', expires_at: future() }] }), [{ id: 'profile-1', plan_id: 'actual-90', auto_renew: false }]);
  assert.equal(paid.lifetime, false);
  assert.equal(paid.status, 'expiring');
  assert.equal(paid.autoRenew, false);
  assert.equal(paid.canAutoRenew, true);
  assert.equal(paid.renewalSource, 'wallet_only');
  assert.equal(paid.tariffName, 'MAX');
  assert.equal(paid.serversAvailable, 1);
});

test('wallet auto-renew calls the actual certificate endpoint and refetches the confirmed state', async () => {
  signIn();
  const service = new (load('services/ApiProvider').ApiProvider)('');
  replies.push({ body: account() }, { body: [{ id: 'profile-1', plan_id: 'actual-90', auto_renew: false }] },
    { body: { success: true, auto_renew: true, source: 'wallet_only' } },
    { body: account() }, { body: [{ id: 'profile-1', plan_id: 'actual-90', auto_renew: true }] });
  const result = await service.setAutoRenew('profile-1', true);
  assert.equal(result.autoRenew, true);
  assert.equal(result.renewalSource, 'wallet_only');
  assert.equal(calls[2].url, '/api/certificates/profile-1/auto-renew?enabled=true');
  assert.equal(calls[2].method, 'POST');
  assert.equal(calls[2].body, undefined);
  replies.push({ body: account() }, { body: [] });
  await assert.rejects(service.setAutoRenew('profile-1', true), (error) => error.status === 409);
  assert.equal(calls.length, 7);
});

test('private subscription link is requested only for the authenticated active profile', async () => {
  signIn();
  const service = new (load('services/ApiProvider').ApiProvider)('');
  replies.push({ body: account() });
  await assert.rejects(service.getSubscriptionLink('someone-elses-profile'), (error) => error.status === 403);
  assert.equal(calls.length, 1);
  replies.push({ body: account() }, { body: [{ id: 'profile-1', name: 'VPN', subscription_url: 'https://vpntea.store/api/sub/fixture-private-link' }] });
  const result = await service.getSubscriptionLink('profile-1');
  assert.equal(result.isDemo, false);
  assert.equal(result.url, result.qrValue);
});

test('order creation uses the exact catalog plan and location without submitting client prices', async () => {
  signIn();
  const service = new (load('services/ApiProvider').ApiProvider)('');
  for (const input of [{ tariffId: 'actual-90', periodMonths: 6 }, { tariffId: 'vip-personal', periodMonths: 1 }]) {
    replies.push({ body: plans });
    await assert.rejects(service.createOrder({ ...input, serverId: 'server-1' }), (error) => error.status === 409);
  }
  replies.push({ body: plans }, { body: [server] }, { body: { id: 'order-1', amount: 7490, currency: 'KZT', status: 'pending', quote: quote() } });
  const order = await service.createOrder({ tariffId: 'actual-90', periodMonths: 3, serverId: 'server-1', amount: 1, currency: 'RUB' });
  assert.deepEqual(calls.at(-1).body, { plan_id: 'actual-90', server_id: 'server-1', devices: 3 });
  assert.equal(order.tariffId, 'actual-90');
  assert.equal(order.amount, 7490);
  assert.equal(order.currency, 'KZT');
  assert.equal(order.periodMonths, 3);
  assert.equal(order.status, 'awaiting_payment');
});

test('checkout validates the frozen quote, opens only HTTPS and keeps provider redirects pending', async () => {
  signIn();
  const service = new (load('services/ApiProvider').ApiProvider)('');
  const methods = { methods: [{ id: 'sbp', available: true }] };
  replies.push({ body: methods }, { body: quote() }, { body: { success: true, payment_url: 'https://pay.example/invoice-1', status: 'paid' } });
  const result = await service.payOrder({ orderId: 'order-1', method: 'sbp', demoOutcome: 'success' });
  assert.equal(result.status, 'pending');
  assert.equal(result.paymentUrl, 'https://pay.example/invoice-1');
  assert.equal(calls[1].url, '/api/payment/quote/order-1');
  assert.deepEqual(calls[2].body, { order_id: 'order-1', payment_method: 'sbp' });
  replies.push({ body: methods }, { body: quote() }, { body: { payment_url: 'http://pay.example/unsafe' } });
  await assert.rejects(service.payOrder({ orderId: 'order-1', method: 'sbp' }), (error) => error.status === 502);
  replies.push({ body: methods }, { body: { ...quote(), provider_minor: -1 } });
  await assert.rejects(service.payOrder({ orderId: 'order-1', method: 'sbp' }));
  assert.equal(calls.length, 8);
});

test('a payment response without a URL never grants access without independent order confirmation', async () => {
  signIn();
  const service = new (load('services/ApiProvider').ApiProvider)('');
  for (const [status, expected] of [['pending', 'pending'], ['delivered', 'success'], ['cancelled', 'failed']]) {
    replies.push({ body: { methods: [{ id: 'sbp', available: true }] } }, { body: quote() }, { body: { success: true, status: 'paid' } },
      { body: [{ id: 'order-1', amount: 7490, currency: 'KZT', status }] });
    assert.equal((await service.payOrder({ orderId: 'order-1', method: 'sbp' })).status, expected);
    assert.equal(calls.at(-1).url, '/api/user/orders');
  }
});

test('quote validation rejects malformed amounts and unknown conversion fields; payment URLs reject credentials', () => {
  const { validateQuote } = load('services/checkout');
  const frozen = quote();
  assert.equal(validateQuote(frozen), frozen);
  for (const extra of [{ amount_minor: 1.5 }, { amount_minor: NaN }, { wallet_minor: -1 }, { wallet_currency: 'RUB' }, { provider_currency: 'USD' }, { currency: 'XTR' }, { conversion_markup_percent: NaN }, { created_at: 'never' }]) {
    assert.throws(() => validateQuote({ ...frozen, ...extra }));
  }
  const { verifiedPaymentUrl } = load('services/api/http');
  for (const value of ['javascript:alert(1)', 'http://pay.example', 'https://owner:secret@pay.example', '/relative', null]) {
    assert.throws(() => verifiedPaymentUrl(value), (error) => error.status === 502);
  }
  assert.equal(verifiedPaymentUrl('https://pay.example/invoice?token=fixture'), 'https://pay.example/invoice?token=fixture');
});

test('router networks preserve observed LAN mode and use owner-scoped idempotent commands', async () => {
  signIn();
  const networks = { split_configured: true, ssid_2g: 'tea_2.4', ssid_5g: 'tea_5', ssid_vpn: 'teavpn_5', lan_vpn: false };
  replies.push({ body: { routers: [{ id: 'router-1', name: 'Home', model: 'RD23', online: true, management_available: true,
    can_set_lan_vpn: true, enabled: false, connected: false, country: 'NL', countries: [], observed_at: future(), networks,
    private_token: 'must-not-reach-ui' }] } });
  const api = load('services/routerAccount');
  const rows = await api.getAccountRouters();
  assert.deepEqual(rows[0].networks, networks);
  assert.equal(rows[0].can_set_lan_vpn, true);
  assert.equal(rows[0].private_token, undefined);
  const key = crypto.randomUUID();
  replies.push({ body: { command: { id: 'lan-job', action: 'lan_vpn_enable', status: 'queued' } } });
  await api.setRouterLan('router-1', 'lan_vpn_enable', key);
  assert.equal(calls.at(-1).url, '/api/router/v1/account/routers/router-1/commands');
  assert.deepEqual(calls.at(-1).body, { action: 'lan_vpn_enable', parameters: {}, idempotency_key: key });
  assert.equal(rows[0].networks.lan_vpn, false);
  await assert.rejects(() => api.getAccountRouter('../admin'));
});
