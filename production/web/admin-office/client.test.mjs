import test from 'node:test';
import assert from 'node:assert/strict';
import { webcrypto } from 'node:crypto';
globalThis.crypto ??= webcrypto;
const storage = new Map();
globalThis.sessionStorage = { getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key) };
globalThis.window = { dispatchEvent() {} };
const { write, setToken, api, query } = await import('./client.mjs');

test('uncertain writes reuse one UUID and never persist the request body', async () => {
  setToken('fixture');
  const calls = [];
  globalThis.fetch = async (path, options) => {
    calls.push(options);
    if (calls.length === 1) throw new TypeError('Synthetic network failure');
    return new Response(JSON.stringify({ id: 'one' }), { status: 201 });
  };
  await assert.rejects(write('/staff', { password: 'test-password', reason: 'Fixture' }));
  await write('/staff', { password: 'test-password', reason: 'Fixture' });
  assert.equal(calls[0].headers['Idempotency-Key'], calls[1].headers['Idempotency-Key']);
  assert.equal([...storage.values()].includes('test-password'), false);
});

test('router command header and body share a stable UUID after a lost reply', async () => {
  setToken('fixture');
  const calls = [];
  globalThis.fetch = async (path, options) => {
    calls.push(options);
    if (calls.length === 1) throw new TypeError('Synthetic network failure');
    return new Response('{}');
  };
  const body = { reason: 'Диагностика', job: { router_ids: ['one'], action: 'diagnostics', parameters: {}, idempotency_key: 'first-unused-key' } };
  await assert.rejects(write('/router-commands', body));
  await write('/router-commands', { ...body, job: { ...body.job, idempotency_key: 'second-unused-key' } });
  assert.equal(calls[0].headers['Idempotency-Key'], calls[1].headers['Idempotency-Key']);
  assert.equal(JSON.parse(calls[0].body).job.idempotency_key, calls[0].headers['Idempotency-Key']);
});

test('a changed session rejects a stale response', async () => {
  setToken('first');
  let release;
  globalThis.fetch = () => new Promise(resolve => { release = resolve; });
  const pending = api('/customers');
  setToken('second');
  release(new Response('{}'));
  await assert.rejects(pending, /Сессия изменилась/);
});

test('issuance retry after reload keeps its UUID without storing customer data', async () => {
  setToken('reload-fixture');
  const keys = [];
  globalThis.fetch = async (path, options) => {
    keys.push(options.headers['Idempotency-Key']);
    if (keys.length === 1) throw new TypeError('Synthetic lost response');
    return new Response('{"id":"one"}');
  };
  const body = { name: 'Private fixture name', reason: 'Private fixture reason', user_id: 'private-fixture-customer' };
  await assert.rejects(write('/subscriptions', body));
  const stored = sessionStorage.getItem('teavpn_office_pending');
  assert.ok(stored && !stored.includes(body.name) && !stored.includes(body.reason) && !stored.includes(body.user_id));
  const reloaded = await import('./client.mjs?reload-fixture');
  await reloaded.write('/subscriptions', body);
  assert.equal(keys[0], keys[1]);
});

test('query safely encodes filters and preserves zero offsets', () => {
  assert.equal(query({ search: 'a&b', offset: 0, empty: '', absent: null }), '?search=a%26b&offset=0');
});
