import test from 'node:test';
import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';
import {
  createAppStore, DEFAULT_SETTINGS, SERVERS, STORAGE_KEY,
  formatDuration, resolveLanguage, selectedServer, validateAuth, validateEmail,
  type StorageLike,
} from '../../src/core/model.ts';

class MemoryStorage implements StorageLike {
  values = new Map<string, string>();
  getItem(key: string) { return this.values.get(key) ?? null; }
  setItem(key: string, value: string) { this.values.set(key, value); }
  removeItem(key: string) { this.values.delete(key); }
}
function fixture(storage = new MemoryStorage()) {
  let time = 1_700_000_000_000;
  const store = createAppStore(storage, { now: () => time, connectionDelayMs: 5 });
  return { store, storage, advance: (ms: number) => { time += ms; } };
}

test('first launch persists a stable example date and never restores a connection', () => {
  const { store, storage, advance } = fixture();
  const expiry = store.getSnapshot().exampleExpiry;
  store.enterDemo();
  store.selectServer('de');
  store.acceptExplanation();
  assert.equal(store.getSnapshot().connection.phase, 'connecting');
  advance(12345);
  const restored = fixture(storage).store;
  assert.equal(restored.getSnapshot().exampleExpiry, expiry);
  assert.equal(restored.getSnapshot().inDemo, false);
  assert.equal(restored.getSnapshot().route, 'welcome');
  assert.equal(restored.getSnapshot().connection.phase, 'disconnected');
  assert.equal(restored.getSnapshot().consentAccepted, true);
  assert.equal(selectedServer(restored.getSnapshot()).id, 'de');
  store.dispose(); restored.dispose();
});

test('saved demo changes survive recreation while the simulated error does not', () => {
  const { store, storage } = fixture();
  store.setAccess('expired'); store.removeOtherDevices(); store.setScenario('offline');
  store.updateSettings({ theme: 'light', language: 'en' });
  const restored = fixture(storage).store;
  assert.equal(restored.getSnapshot().access, 'expired');
  assert.equal(restored.getSnapshot().devicesRemoved, true);
  assert.equal(restored.getSnapshot().scenario, 'normal');
  assert.equal(restored.getSnapshot().settings.theme, 'light');
  assert.equal(restored.getSnapshot().settings.language, 'en');
  store.dispose(); restored.dispose();
});

test('connect requires entry, access and an acknowledged demo explanation', async () => {
  const { store } = fixture();
  store.requestConnection(); store.acceptExplanation();
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  assert.equal(store.getSnapshot().consentAccepted, false);
  store.enterDemo(); store.requestConnection();
  assert.equal(store.getSnapshot().route, 'permission');
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  store.setAccess('expired'); store.acceptExplanation();
  assert.equal(store.getSnapshot().route, 'subscription');
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  store.setAccess('active'); store.navigate('home'); store.requestConnection();
  await delay(20);
  assert.equal(store.getSnapshot().connection.phase, 'demoActive');
  assert.equal(store.getSnapshot().connection.serverId, 'nl');
  assert.equal(store.getSnapshot().connection.startedAt, 1_700_000_000_000);
  store.requestConnection();
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  store.dispose();
});

test('a cancelled attempt cannot become active after its timer fires', async () => {
  const { store } = fixture();
  store.enterDemo(); store.acceptExplanation(); store.disconnect();
  await delay(20);
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  assert.equal(store.getSnapshot().connection.startedAt, null);
  store.dispose();
});

test('changing a server cancels pending work and the next attempt uses the new server', async () => {
  const { store } = fixture();
  store.enterDemo(); store.acceptExplanation(); store.selectServer('de');
  await delay(20);
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  store.requestConnection(); await delay(20);
  assert.equal(store.getSnapshot().connection.serverId, 'de');
  store.selectServer(null);
  assert.equal(selectedServer(store.getSnapshot()).id, 'nl');
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  store.dispose();
});

test('settings that change server selection cancel a pending connection', async () => {
  const { store } = fixture();
  store.enterDemo(); store.selectServer('de'); store.acceptExplanation();
  store.updateSettings({ autoServer: true });
  await delay(20);
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  assert.equal(selectedServer(store.getSnapshot()).id, 'nl');
  store.dispose();
});

test('offline and error simulations never acquire a connection timer', async () => {
  const { store } = fixture();
  store.enterDemo(); store.setScenario('offline'); store.acceptExplanation();
  assert.equal(store.getSnapshot().connection.phase, 'offline');
  await delay(20);
  assert.equal(store.getSnapshot().connection.phase, 'offline');
  store.setScenario('error'); store.requestConnection(); await delay(20);
  assert.equal(store.getSnapshot().connection.phase, 'error');
  assert.equal(store.getSnapshot().connection.startedAt, null);
  store.dispose();
});

test('revoking access cancels an attempt and subsequent connect goes to subscription', async () => {
  const { store } = fixture();
  store.enterDemo(); store.acceptExplanation(); store.setAccess('none');
  await delay(20);
  store.requestConnection();
  assert.equal(store.getSnapshot().route, 'subscription');
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  store.dispose();
});

test('logout invalidates timers and demo data while retaining UI preferences', async () => {
  const { store, storage, advance } = fixture();
  store.updateSettings({ theme: 'light', language: 'en', autoConnect: true });
  store.enterDemo(); store.acceptExplanation(); store.removeOtherDevices();
  store.setScenario('error'); store.requestConnection();
  const previousExpiry = store.getSnapshot().exampleExpiry;
  advance(50); store.logout(); await delay(20);
  const value = store.getSnapshot();
  assert.equal(value.connection.phase, 'disconnected');
  assert.equal(value.route, 'welcome'); assert.equal(value.inDemo, false);
  assert.equal(value.settings.theme, 'light'); assert.equal(value.settings.language, 'en');
  assert.equal(value.consentAccepted, false); assert.equal(value.devicesRemoved, false);
  assert.equal(value.scenario, 'normal'); assert.equal(value.access, 'active');
  assert.equal(value.exampleExpiry, previousExpiry + 50);
  const restored = fixture(storage).store;
  restored.enterDemo();
  assert.equal(restored.getSnapshot().route, 'permission');
  assert.equal(restored.getSnapshot().connection.phase, 'disconnected');
  store.dispose(); restored.dispose();
});

test('autoconnect honors restored consent and expired access', () => {
  const { store, storage } = fixture();
  store.updateSettings({ autoConnect: true });
  store.enterDemo(); assert.equal(store.getSnapshot().route, 'permission');
  store.acceptExplanation(); store.disconnect();
  const restored = fixture(storage).store;
  restored.enterDemo(); assert.equal(restored.getSnapshot().connection.phase, 'connecting');
  restored.setAccess('expired'); restored.dispose();
  const expired = fixture(storage).store;
  expired.enterDemo();
  assert.equal(expired.getSnapshot().route, 'subscription');
  assert.equal(expired.getSnapshot().connection.phase, 'disconnected');
  store.dispose(); expired.dispose();
});

test('reset settings stops the connection without erasing the demo access or devices', () => {
  const { store, storage } = fixture();
  store.enterDemo(); store.acceptExplanation();
  store.updateSettings({ theme: 'light', language: 'en' });
  store.setAccess('expired'); store.removeOtherDevices();
  store.resetSettings();
  assert.deepEqual(store.getSnapshot().settings, DEFAULT_SETTINGS);
  assert.equal(store.getSnapshot().connection.phase, 'disconnected');
  assert.equal(store.getSnapshot().access, 'expired');
  assert.equal(store.getSnapshot().devicesRemoved, true);
  assert.deepEqual(fixture(storage).store.getSnapshot().settings, DEFAULT_SETTINGS);
  store.dispose();
});

test('auth sibling switches stay one level deep and recovery returns to login', () => {
  const { store } = fixture();
  store.navigate('register'); store.navigate('login'); store.navigate('register'); store.navigate('login');
  assert.deepEqual(store.getSnapshot().history, ['welcome']);
  store.navigate('forgot');
  assert.deepEqual(store.getSnapshot().history, ['welcome', 'login']);
  store.back(); assert.equal(store.getSnapshot().route, 'login');
  store.back(); assert.equal(store.getSnapshot().route, 'welcome');
  store.back(); assert.equal(store.getSnapshot().route, 'welcome');
  store.dispose();
});

test('tab switches clear details rather than inserting another root screen', () => {
  const { store } = fixture();
  store.enterDemo(); store.navigate('subscription'); store.navigate('devices');
  assert.equal(store.getSnapshot().activeTab, 'settings');
  store.back(); assert.equal(store.getSnapshot().route, 'subscription');
  store.navigate('demo'); store.navigate('home');
  assert.deepEqual(store.getSnapshot().history, []);
  store.back(); assert.equal(store.getSnapshot().route, 'home');
  store.navigate('settings'); store.navigate('appearance'); store.navigate('help');
  assert.equal(store.getSnapshot().activeTab, 'settings');
  assert.deepEqual(store.getSnapshot().history, ['settings', 'appearance']);
  store.navigate('router');
  assert.equal(store.getSnapshot().activeTab, 'router');
  assert.deepEqual(store.getSnapshot().history, []);
  store.navigate('home'); store.navigate('servers');
  assert.equal(store.getSnapshot().activeTab, 'home');
  store.back(); assert.equal(store.getSnapshot().route, 'home');
  store.dispose();
});

test('unauthorized or unknown routes and unknown servers leave state intact', () => {
  const { store } = fixture();
  const before = store.getSnapshot();
  store.navigate('profile'); store.selectServer('missing');
  assert.equal(store.getSnapshot(), before);
  store.enterDemo();
  store.navigate('login');
  assert.equal(store.getSnapshot().route, 'home');
  // Validate untyped IPC/UI input at runtime as well as the TypeScript contract.
  store.navigate('missing' as never);
  store.setAccess('paid' as never); store.setScenario('protected' as never);
  assert.equal(store.getSnapshot().access, 'active');
  assert.equal(store.getSnapshot().scenario, 'normal');
  store.dispose();
});

test('corrupt, future-version and malformed saved preferences recover safely', () => {
  for (const raw of ['{broken', 'null', '[]', '{"version":999,"settings":{"theme":"light"}}']) {
    const storage = new MemoryStorage(); storage.setItem(STORAGE_KEY, raw);
    const { store } = fixture(storage);
    assert.deepEqual(store.getSnapshot().settings, DEFAULT_SETTINGS);
    assert.equal(store.getSnapshot().route, 'welcome');
    assert.equal(JSON.parse(storage.getItem(STORAGE_KEY)!).version, 1);
    store.dispose();
  }
  const storage = new MemoryStorage();
  storage.setItem(STORAGE_KEY, JSON.stringify({ version: 1,
    settings: { theme: 'light', language: 'xx', autoConnect: 'true', selectedServerId: 'missing', injectedPassword: 'not-a-secret' },
    demo: { access: 'paid', devicesRemoved: 'true', consentAccepted: [], exampleExpiry: -1 },
  }));
  const { store } = fixture(storage);
  assert.equal(store.getSnapshot().settings.theme, 'light');
  assert.equal(store.getSnapshot().settings.language, 'ru');
  assert.equal(store.getSnapshot().settings.autoConnect, false);
  assert.equal(store.getSnapshot().settings.selectedServerId, 'nl');
  assert.equal(store.getSnapshot().access, 'active');
  assert.equal(store.getSnapshot().consentAccepted, false);
  assert.ok(!storage.getItem(STORAGE_KEY)!.includes('injectedPassword'));
  store.dispose();
});

test('unavailable persistence is nonfatal and exposes an actionable state flag', () => {
  let fail = true;
  const storage: StorageLike = {
    getItem() { throw new Error('denied'); }, removeItem() {},
    setItem() { if (fail) throw new Error('quota'); },
  };
  const store = createAppStore(storage);
  assert.equal(store.getSnapshot().storageError, true);
  store.enterDemo(); store.updateSettings({ theme: 'light' });
  assert.equal(store.getSnapshot().settings.theme, 'light');
  fail = false; store.updateSettings({ language: 'en' });
  assert.equal(store.getSnapshot().storageError, false);
  store.dispose();
});

test('persisted data excludes session, routes, errors and connection status', () => {
  const { store, storage } = fixture();
  store.enterDemo(); store.navigate('demo'); store.setScenario('error'); store.acceptExplanation();
  const data = JSON.parse(storage.getItem(STORAGE_KEY)!);
  assert.deepEqual(Object.keys(data).sort(), ['demo', 'settings', 'version']);
  assert.deepEqual(Object.keys(data.demo).sort(), ['access', 'consentAccepted', 'devicesRemoved', 'exampleExpiry']);
  assert.ok(!('connection' in data)); assert.ok(!('scenario' in data)); assert.ok(!('route' in data));
  store.dispose();
});

test('snapshots remain stable until updates and disposed stores produce no callbacks', async () => {
  const { store } = fixture();
  const before = store.getSnapshot();
  assert.equal(before, store.getSnapshot());
  let updates = 0;
  const unsubscribe = store.subscribe(() => { updates++; });
  store.enterDemo();
  assert.notEqual(before, store.getSnapshot());
  assert.equal(before.inDemo, false);
  assert.equal(Object.isFrozen(store.getSnapshot().settings), true);
  unsubscribe(); const count = updates;
  store.acceptExplanation(); store.dispose();
  await delay(20);
  store.updateSettings({ theme: 'light' });
  assert.equal(updates, count);
});

test('catalog, language and timer formatting match the offline desktop contract', () => {
  assert.deepEqual(SERVERS.map(server => server.id), ['nl', 'de', 'fi', 'pl', 'fr']);
  assert.equal(resolveLanguage('system', 'ru-RU'), 'ru');
  assert.equal(resolveLanguage('system', 'de-DE'), 'en');
  assert.equal(resolveLanguage('ru', 'en'), 'ru');
  assert.equal(formatDuration(-1), '00:00:00');
  assert.equal(formatDuration(3661), '01:01:01');
  assert.equal(formatDuration(Number.NaN), '00:00:00');
  assert.equal(formatDuration(1_000_000), '99:59:59');
});

test('local auth validation rejects malformed addresses and password boundary violations', () => {
  for (const email of ['plain', 'a@@b.com', 'a@-host.com', 'a@host-.com', 'a b@example.com']) assert.equal(validateEmail(email), false);
  assert.equal(validateEmail(' demo@example.com '), true);
  assert.equal(validateAuth('demo@example.com', 'a'.repeat(7)), 'password');
  assert.equal(validateAuth('demo@example.com', 'a'.repeat(8)), null);
  assert.equal(validateAuth('demo@example.com', 'a'.repeat(128)), null);
  assert.equal(validateAuth('demo@example.com', 'a'.repeat(129)), 'password');
  assert.equal(validateAuth('demo@example.com', 'abcdefgh', 'abcdabcd'), 'passwordMismatch');
  assert.equal(validateAuth('bad', 'abcdefgh'), 'email');
});
