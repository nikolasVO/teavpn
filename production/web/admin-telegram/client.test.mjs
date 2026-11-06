import test from 'node:test';
import assert from 'node:assert/strict';
import { webcrypto, createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { buildSync } from 'esbuild';
import { ORIGIN, PENDING_KEY, proof, validatePending, pendingFromResponse, adminResponse, post, pollBody, failureMessage } from './client.mjs';

const requestId = 'mra_' + 'r'.repeat(24);
const privateCode = 'mdd_' + 'd'.repeat(43);
const verifier = 'v'.repeat(43);
function response(overrides = {}) {
  return { purpose: 'admin', request_id: requestId, device_code: privateCode, user_code: 'A1B2-C3D4',
    verification_url: ORIGIN + '/api/mobile/v1/auth/telegram/open/' + requestId,
    expires_at: new Date(Date.now() + 590_000).toISOString(), interval: 3, auth_flow: 'bot', ...overrides };
}
const token = 'header.payload.signature';
const approval = () => ({ status: 'approved', token, admin: { id: 'admin-test', username: 'admin-test', role: 'superadmin' }, expires_at: new Date(Date.now() + 3600_000).toISOString() });

test('PKCE uses independent secure random verifiers and a matching S256 challenge', async () => {
  const a = await proof(webcrypto), b = await proof(webcrypto);
  assert.match(a.verifier, /^[A-Za-z0-9_-]{43}$/);
  assert.notEqual(a.verifier, b.verifier);
  assert.equal(a.challenge, createHash('sha256').update(a.verifier).digest('base64url'));
});

test('pending state accepts only admin bot requests with a fixed exact same-origin public link', () => {
  const pending = pendingFromResponse(response(), verifier);
  assert.equal(pending.purpose, 'admin');
  assert.equal(pending.verification_url.includes(verifier), false);
  assert.equal(pending.verification_url.includes(privateCode), false);
  for (const change of [{ purpose: 'user' }, { verification_url: 'https://evil.test/' },
    { verification_url: pending.verification_url + '?token=secret' }, { device_code: 'broken' },
    { user_code: '<script>' }, { expires_at: new Date(Date.now() - 1).toISOString() }, { auth_flow: 'webapp' }]) {
    assert.throws(() => pendingFromResponse(response(change), verifier));
  }
  assert.equal(validatePending({ ...pending, deadline: Date.now() + 601_000 }), null);
  assert.equal(validatePending({ ...pending, verifier: 'x' }), null);
  assert.deepEqual(pollBody(pending), { request_id: requestId, device_code: privateCode, code_verifier: verifier });
});

test('user login responses cannot become admin sessions', () => {
  assert.equal(adminResponse(approval()).token, token);
  for (const value of [{ status: 'approved', token, user: { id: 'user' } },
    { ...approval(), admin: { id: '1', username: 'user', role: 'user' } },
    { ...approval(), token: 'not-a-jwt' }, { ...approval(), expires_at: new Date(0).toISOString() }]) {
    assert.throws(() => adminResponse(value));
  }
});

test('API POST never follows redirects or carries cookies or browser tokens', async () => {
  let captured;
  const result = await post(async (url, options) => { captured = { url, options }; return { ok: true, text: async () => '{"status":"pending"}' }; }, 'poll', { device_code: privateCode });
  assert.equal(result.status, 'pending');
  assert.equal(captured.url, ORIGIN + '/api/mobile/v1/auth/telegram/poll');
  assert.equal(captured.options.credentials, 'omit'); assert.equal(captured.options.redirect, 'error');
  assert.equal(captured.options.mode, 'same-origin'); assert.equal(captured.options.cache, 'no-store');
  assert.equal(captured.options.headers.Authorization, undefined);
  await assert.rejects(post(() => assert.fail('No request expected'), 'https://evil.test/', {}));
  await assert.rejects(post(async () => ({ ok: true, text: async () => 'x'.repeat(65537) }), 'poll', {}));
  await assert.rejects(post(async () => ({ ok: false, status: 429, headers: new Headers({ 'Retry-After': '999' }) }), 'poll', {}), error => error.status === 429 && error.retryAfter === 30);
  assert.match(failureMessage({ status: 403 }), /доступа администратора/);
});

const compiled = buildSync({ entryPoints: [new URL('./app.mjs', import.meta.url).pathname], bundle: true, write: false, format: 'iife' }).outputFiles[0].text;
function harness(replies, origin = ORIGIN, pendingSeed = []) {
  const nodes = new Map(), events = new Map(), timers = new Map(), calls = [], storage = new Map(), session = new Map(pendingSeed);
  let timerId = 0, replaced;
  for (const id of ['status', 'start', 'pending', 'code', 'open-bot', 'cancel']) nodes.set(id, {
    hidden: false, disabled: false, textContent: '', listeners: new Map(),
    addEventListener(type, callback) { this.listeners.set(type, callback); },
    removeAttribute(name) { delete this[name]; },
  });
  const asStorage = map => ({ getItem: key => map.get(key) ?? null, setItem: (key, value) => map.set(key, value), removeItem: key => map.delete(key) });
  const context = vm.createContext({ document: { getElementById: id => nodes.get(id) },
    location: { origin, replace: path => { replaced = path; } }, crypto: webcrypto, TextEncoder, Uint8Array, btoa, AbortController,
    Date, JSON, sessionStorage: asStorage(session), localStorage: asStorage(storage),
    setTimeout: (callback, delay) => { timers.set(++timerId, { callback, delay }); return timerId; },
    clearTimeout: id => timers.delete(id), addEventListener: (type, callback) => events.set(type, callback),
    fetch: async (url, options) => { calls.push({ url, options }); const next = await replies.shift(); if (next instanceof Error) throw next;
      return { ok: next?.httpStatus === undefined || next.httpStatus === 200, status: next?.httpStatus || 200,
        headers: new Headers(next?.headers), text: async () => JSON.stringify(next) }; },
  });
  vm.runInContext(compiled, context);
  return { nodes, events, timers, calls, storage, session, get replaced() { return replaced; },
    async click(id) { await nodes.get(id).listeners.get('click')(); },
    async poll() { const entry = [...timers].find(([, value]) => value.delay !== 15_000); assert.ok(entry, 'A poll is scheduled');
      timers.delete(entry[0]); entry[1].callback(); for (let i = 0; i < 4; i++) await new Promise(resolve => setImmediate(resolve)); },
  };
}

test('browser handoff stores a validated admin token then reloads the existing panel', async () => {
  const browser = harness([response(), approval()]);
  browser.storage.set('vpn_token', 'existing-customer-token');
  await browser.click('start');
  const body = JSON.parse(browser.calls[0].options.body);
  assert.equal(body.purpose, 'admin'); assert.equal(body.platform, 'web'); assert.match(body.code_challenge, /^[A-Za-z0-9_-]{43}$/);
  assert.match(body.installation_id, /^[a-f0-9-]{36}$/);
  assert.equal(browser.nodes.get('code').textContent, 'A1B2-C3D4');
  assert.equal(browser.nodes.get('open-bot').href, response().verification_url);
  assert.ok(browser.session.has(PENDING_KEY)); assert.equal(browser.storage.has('vpn_admin_token'), false);
  await browser.poll();
  assert.equal(browser.storage.get('vpn_admin_token'), token); assert.equal(browser.storage.get('vpn_token'), 'existing-customer-token');
  assert.equal(browser.session.has(PENDING_KEY), false); assert.equal(browser.replaced, '/admin');
});

test('denial clears pending proof without overwriting an existing admin session', async () => {
  const browser = harness([response(), { httpStatus: 403 }]);
  browser.storage.set('vpn_admin_token', 'existing-admin');
  await browser.click('start'); await browser.poll();
  assert.equal(browser.session.has(PENDING_KEY), false); assert.equal(browser.storage.get('vpn_admin_token'), 'existing-admin');
  assert.equal(browser.replaced, undefined); assert.match(browser.nodes.get('status').textContent, /доступа администратора/);
});

test('reload resumes the same private PKCE proof from tab-only storage', async () => {
  const initial = harness([response()]); await initial.click('start');
  const previous = JSON.parse(initial.session.get(PENDING_KEY));
  initial.events.get('pagehide')();
  const resumed = harness([approval()], ORIGIN, [[PENDING_KEY, initial.session.get(PENDING_KEY)]]);
  assert.equal(resumed.nodes.get('code').textContent, previous.user_code);
  await resumed.poll();
  const body = JSON.parse(resumed.calls[0].options.body);
  assert.equal(body.code_verifier, previous.verifier); assert.equal(body.device_code, previous.device_code);
  assert.equal(resumed.calls.length, 1); assert.equal(resumed.replaced, '/admin');
});

test('cancel and leaving the page stop polling and discard stale completions', async () => {
  const browser = harness([response(), approval()]); await browser.click('start');
  await browser.click('cancel'); assert.equal(browser.timers.size, 0); assert.equal(browser.session.has(PENDING_KEY), false);
  assert.equal(browser.storage.has('vpn_admin_token'), false);
  const leaving = harness([response(), approval()]); await leaving.click('start');
  leaving.events.get('pagehide')(); assert.equal(leaving.timers.size, 0); assert.equal(leaving.storage.has('vpn_admin_token'), false);
});

test('a poll response arriving after cancellation cannot restore admin access', async () => {
  let approve;
  const late = new Promise(resolve => { approve = resolve; });
  const browser = harness([response(), late]); await browser.click('start'); await browser.poll();
  await browser.click('cancel'); approve(approval());
  for (let i = 0; i < 4; i++) await new Promise(resolve => setImmediate(resolve));
  assert.equal(browser.storage.has('vpn_admin_token'), false); assert.equal(browser.replaced, undefined);
});

test('429 is retried at a bounded interval without exposing the proof', async () => {
  const browser = harness([response(), { httpStatus: 429, headers: { 'Retry-After': '25' } }, { status: 'pending' }]);
  await browser.click('start'); await browser.poll();
  assert.equal([...browser.timers.values()][0].delay, 25_000);
  assert.equal(browser.nodes.get('status').textContent.includes(privateCode), false);
  await browser.poll(); assert.equal([...browser.timers.values()][0].delay, 3000);
});

test('untrusted origin disables the browser flow before any requests', () => {
  const browser = harness([], 'https://evil.test');
  assert.equal(browser.nodes.get('start').disabled, true); assert.equal(browser.calls.length, 0);
});

test('sidecar enforces a self-only CSP and navigation adds a same-origin link without changing login', () => {
  const html = readFileSync(new URL('./index.html', import.meta.url), 'utf8');
  assert.match(html, /script-src 'self'/); assert.match(html, /connect-src 'self'/); assert.match(html, /name="referrer" content="no-referrer"/);
  assert.equal(html.includes('telegram.org/js'), false);
  const script = readFileSync(new URL('../admin-telegram-navigation.js', import.meta.url), 'utf8');
  assert.match(script, /link\.href = '\/admin\/telegram\/'/); assert.equal(script.includes('localStorage'), false); assert.equal(script.includes('fetch('), false);
});
