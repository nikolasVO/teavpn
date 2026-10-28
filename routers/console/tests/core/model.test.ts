import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  createRouterStore, DEFAULT_PLAN, MAX_IMPORT_BYTES, parseIPv4, parseSubnet, STORAGE_KEY, validateImportPlan, validatePlan,
  type RouterPlan, type StorageLike,
} from '../../src/core/model.ts';

function memoryStorage() {
  const data = new Map<string, string>();
  return { data, getItem: (key: string) => data.get(key) ?? null, setItem: (key: string, value: string) => { data.set(key, value); }, removeItem: (key: string) => { data.delete(key); } };
}
function harness(storage: StorageLike = memoryStorage()) {
  let time = 1_800_000_000_000;
  let sequence = 0;
  const callbacks = new Map<number, () => void>();
  const store = createRouterStore(storage, {
    now: () => time,
    schedule(callback) { const id = ++sequence; callbacks.set(id, callback); return id; },
    cancel(handle) { callbacks.delete(handle as number); },
  });
  return { store, storage, callbacks, tick() { time += 1_000; const pending = [...callbacks.values()]; callbacks.clear(); pending.forEach(callback => callback()); } };
}
function save(store: ReturnType<typeof createRouterStore>, name = 'Дом') {
  assert.equal(store.createDraft().ok, true);
  assert.equal(store.updateDraft({ name }).ok, true);
  assert.equal(store.saveDraft().ok, true);
  return store.getSnapshot().activeProfileId!;
}
function plan(patch: Partial<RouterPlan> = {}): RouterPlan { return { ...DEFAULT_PLAN, ...patch }; }
const errorCodes = (value: RouterPlan) => validatePlan(value).diagnostics.filter(item => item.severity === 'error').map(item => item.code);

test('default plan remains a plan awaiting server data; no readiness claims a working VPN', () => {
  assert.equal(validatePlan(plan()).readiness, 'needs-server');
  assert.deepEqual(errorCodes(plan()), []);
  assert.ok(validatePlan(plan()).diagnostics.some(item => item.code === 'server.required'));
  for (const firmware of ['openwrt', 'routeros', 'asuswrt-merlin', 'keenetic', 'pfsense', 'opnsense', 'generic'] as const) {
    for (const vpnProtocol of ['wireguard', 'openvpn', 'vless'] as const) assert.equal(validatePlan(plan({ firmware, vpnProtocol })).readiness, 'needs-server');
  }
});

test('IPv4 parsing rejects URL-style numeric coercion, octal, signed and out-of-range addresses', () => {
  for (const ip of ['127.1', '3232235777', '0xc0a80101', '192.168.01.1', '192.168.1.256', '192.168.1.-1', ' 192.168.1.1', '1.2.3.4.5', '1e2.1.1.1']) assert.equal(parseIPv4(ip), null, ip);
  assert.equal(parseIPv4('192.168.1.1'), 3_232_235_777);
  assert.equal(parseIPv4('255.255.255.255'), 4_294_967_295);
  assert.equal(parseIPv4('0.0.0.0'), 0);
  assert.equal(parseSubnet('192.168.1.1/24')?.canonical, '192.168.1.0/24');
  for (const cidr of ['192.168.1.0', '192.168.1.0/33', '192.168.1.0/-1', '192.168.1.0/024']) assert.equal(parseSubnet(cidr), null);
});

test('LAN must be a canonical private subnet with usable client addresses', () => {
  for (const lanSubnet of ['8.8.8.0/24', '192.168.1.0/31', '192.168.1.1/32', '192.168.0.0/8']) assert.ok(errorCodes(plan({ lanSubnet })).includes('lan.invalid'), lanSubnet);
  assert.ok(errorCodes(plan({ lanSubnet: '192.168.1.1/24' })).includes('lan.network'));
  assert.deepEqual(errorCodes(plan({ lanSubnet: '10.0.0.0/8', managementUrl: 'http://10.0.0.1' })), []);
  assert.deepEqual(errorCodes(plan({ lanSubnet: '172.16.0.0/12', managementUrl: 'http://172.16.0.1' })), []);
});

test('management URL rejects credentials, insecure public endpoints and ambiguous hosts', () => {
  for (const managementUrl of [
    'javascript:alert(1)', 'file:///etc/passwd', 'http://8.8.8.8', 'http://router.local', 'https://user:password@router.example',
    'https://router.example?token=abc', 'https://router.example/#password', 'http://0xc0a80101', 'http://3232235777',
    'http://192.168.001.1', 'http://127.0.0.1', 'http://169.254.1.1', 'https://224.0.0.1', 'https://router.example:99999',
    'https://router.example\\@evil.example', 'http://192.168.1.1:bad',
  ]) assert.ok(errorCodes(plan({ managementUrl })).includes('management.invalid'), managementUrl);
  for (const managementUrl of ['http://192.168.1.1', 'http://192.168.1.1:8080/cgi-bin/luci', 'https://router.example', 'https://8.8.8.8']) assert.deepEqual(errorCodes(plan({ managementUrl })), [], managementUrl);
});

test('private management IP must be a usable host in the configured LAN', () => {
  for (const managementUrl of ['http://192.168.2.1', 'https://192.168.1.0', 'http://192.168.1.255']) assert.ok(errorCodes(plan({ managementUrl })).includes('management.outside-lan'));
});

test('VPN subnet rejects overlaps including containment and invalid network addresses', () => {
  for (const vpnSubnet of ['192.168.1.0/24', '192.168.0.0/16', '192.168.1.128/25']) assert.ok(errorCodes(plan({ vpnSubnet })).includes('subnets.overlap'));
  assert.ok(errorCodes(plan({ vpnSubnet: '10.10.0.1/24' })).includes('vpn-subnet.network'));
  assert.ok(errorCodes(plan({ vpnSubnet: '224.0.0.0/24' })).includes('vpn-subnet.invalid'));
  assert.deepEqual(errorCodes(plan({ vpnSubnet: '10.10.0.0/24' })), []);
});

test('selected routing requires client IPs and excludes router, subnet endpoints and duplicates', () => {
  assert.ok(errorCodes(plan({ routingMode: 'selected' })).includes('devices.required'));
  for (const ip of ['192.168.2.10', '192.168.1.0', '192.168.1.255', 'no-ip']) assert.ok(errorCodes(plan({ routingMode: 'selected', selectedDevices: [ip] })).includes('devices.outside-lan'));
  assert.ok(errorCodes(plan({ selectedDevices: ['192.168.1.1'] })).includes('devices.router'));
  assert.ok(errorCodes(plan({ selectedDevices: ['192.168.1.10', '192.168.1.10'] })).includes('devices.duplicate'));
  assert.deepEqual(errorCodes(plan({ routingMode: 'selected', selectedDevices: ['192.168.1.10', '192.168.1.20'] })), []);
});

test('custom DNS validates count, unicast IPv4 and duplicates', () => {
  assert.ok(errorCodes(plan({ dnsMode: 'custom' })).includes('dns.required'));
  for (const ip of ['127.0.0.1', '0.0.0.0', '224.1.1.1', '255.255.255.255', '::1', '1.1.1.256']) assert.ok(errorCodes(plan({ dnsMode: 'custom', dnsServers: [ip] })).includes('dns.invalid'));
  assert.ok(errorCodes(plan({ dnsServers: ['1.1.1.1', '1.1.1.1'] })).includes('dns.duplicate'));
  assert.deepEqual(errorCodes(plan({ dnsMode: 'custom', dnsServers: ['1.1.1.1', '8.8.8.8'] })), []);
  assert.ok(errorCodes(plan({ dnsServers: ['1.1.1.1', '8.8.8.8', '9.9.9.9', '4.4.4.4'] })).includes('schema'));
});

test('draft validation prevents invalid saves and protects unsaved work across actions', () => {
  const { store } = harness();
  const first = save(store);
  assert.equal(store.createDraft('routeros').ok, true);
  store.updateDraft({ name: '', lanSubnet: 'broken' });
  assert.equal(store.saveDraft().ok, false);
  for (const result of [store.createDraft(), store.editProfile(first), store.deleteProfile(first), store.importPlan(store.exportPlan()), store.startDemo()]) assert.equal(result.ok, false);
  assert.equal(store.getSnapshot().profiles.length, 1);
  assert.equal(store.getSnapshot().draft?.values.lanSubnet, 'broken');
  store.discardDraft();
  assert.equal(store.editProfile(first).ok, true);
  store.updateDraft({ name: '  Обновлённый  ' });
  assert.equal(store.saveDraft().ok, true);
  assert.equal(store.getSnapshot().profiles[0]?.name, 'Обновлённый');
  assert.equal(store.getSnapshot().profiles[0]?.id, first);
});

test('input arrays are copied and nested snapshots immutable for external-store consumers', () => {
  const { store } = harness();
  let notifications = 0;
  const unsubscribe = store.subscribe(() => { notifications++; });
  store.createDraft();
  const addresses = ['192.168.1.10'];
  store.updateDraft({ selectedDevices: addresses });
  addresses.push('192.168.1.20');
  const snapshot = store.getSnapshot();
  assert.deepEqual(snapshot.draft?.values.selectedDevices, ['192.168.1.10']);
  assert.equal(store.getSnapshot(), snapshot);
  assert.throws(() => { (snapshot.draft!.values.selectedDevices as string[]).push('192.168.1.30'); });
  assert.throws(() => { (snapshot.draft!.values as RouterPlan).name = 'mutation'; });
  unsubscribe();
  store.discardDraft();
  assert.equal(notifications, 2);
});

test('restoring a plan never restores a demo, draft or session journal', () => {
  const storage = memoryStorage();
  const first = harness(storage);
  save(first.store);
  first.store.startDemo();
  first.tick();
  assert.equal(first.store.getSnapshot().demo.status, 'demo-active');
  first.store.editProfile(first.store.getSnapshot().activeProfileId!);
  first.store.updateDraft({ model: 'unsaved model' });
  const second = harness(storage);
  assert.equal(second.store.getSnapshot().profiles.length, 1);
  assert.equal(second.store.getSnapshot().profiles[0]?.model, '');
  assert.equal(second.store.getSnapshot().draft, null);
  assert.equal(second.store.getSnapshot().demo.status, 'idle');
  assert.deepEqual(second.store.getSnapshot().journal, []);
  assert.deepEqual(Object.keys(JSON.parse(storage.data.get(STORAGE_KEY)!)).sort(), ['activeProfileId', 'kind', 'profiles', 'version']);
});

test('versioned export roundtrips metadata and import deliberately replaces the saved list', () => {
  const first = harness();
  save(first.store, 'Гостиная');
  const secondId = save(first.store, 'Офис');
  first.store.editProfile(secondId);
  first.store.updateDraft({ firmware: 'opnsense', model: 'Local model', routingMode: 'selected', selectedDevices: ['192.168.1.20'], vpnSubnet: '10.20.0.0/24' });
  first.store.saveDraft();
  const second = harness();
  save(second.store, 'Старый план');
  assert.equal(second.store.importPlan(first.store.exportPlan()).ok, true);
  assert.deepEqual(second.store.getSnapshot().profiles, first.store.getSnapshot().profiles);
  assert.equal(second.store.getSnapshot().activeProfileId, secondId);
  assert.equal(second.store.getSnapshot().demo.status, 'idle');
});

test('import preflight validates without touching plans or a draft before user confirmation', () => {
  const { store } = harness();
  save(store);
  const exported = store.exportPlan();
  store.createDraft();
  const before = store.getSnapshot();
  assert.deepEqual(validateImportPlan(exported), { ok: true });
  assert.equal(validateImportPlan('{"secret":"forbidden"}').ok, false);
  assert.equal(store.getSnapshot(), before);
});

test('import rejects secrets and unknown fields atomically without cancelling a running demo', () => {
  const { store } = harness();
  save(store);
  store.startDemo();
  const original = store.exportPlan();
  const snapshot = store.getSnapshot();
  const mutations = [
    (data: any) => { data.password = 'forbidden'; },
    (data: any) => { data.profiles[0].PrivateKey = 'forbidden'; },
    (data: any) => { data.profiles[0].config = 'client config'; },
    (data: any) => { data.profiles[0].unrecognized = true; },
    (data: any) => { data.profiles[0].managementUrl = 'https://user:secret@router.example'; },
    (data: any) => { data.profiles[0].model = '-----BEGIN PRIVATE KEY-----'; },
    (data: any) => { data.profiles[0].model = '[Interface] PrivateKey=abc'; },
    (data: any) => { data.version = 2; },
    (data: any) => { data.activeProfileId = 'missing'; },
    (data: any) => { data.profiles[0].updatedAt = -1; },
    (data: any) => { data.profiles[0].lanSubnet = '8.8.8.0/24'; },
    (data: any) => { data.profiles.push({ ...data.profiles[0] }); },
  ];
  for (const mutate of mutations) {
    const data = JSON.parse(original);
    mutate(data);
    assert.equal(store.importPlan(JSON.stringify(data)).ok, false);
    assert.equal(store.getSnapshot(), snapshot);
    assert.equal(store.exportPlan(), original);
  }
  assert.equal(store.importPlan('{"__proto__":{"polluted":true}}').ok, false);
  assert.equal(({} as any).polluted, undefined);
});

test('import limits byte size, nesting, profile count and identifiers', () => {
  const { store } = harness();
  save(store);
  const exported = JSON.parse(store.exportPlan());
  for (const raw of ['no json', ' '.repeat(MAX_IMPORT_BYTES + 1), JSON.stringify({ a: { b: { c: { d: { e: { f: {} } } } } } })]) assert.equal(store.importPlan(raw).ok, false);
  const unicode = JSON.stringify({ extra: 'я'.repeat(MAX_IMPORT_BYTES / 2) });
  assert.ok(unicode.length < MAX_IMPORT_BYTES);
  assert.equal(store.importPlan(unicode).ok, false);
  exported.profiles = Array.from({ length: 21 }, (_, index) => ({ ...exported.profiles[0], id: `router_${index}` }));
  exported.activeProfileId = 'router_0';
  assert.equal(store.importPlan(JSON.stringify(exported)).ok, false);
  exported.profiles = [exported.profiles[0]];
  exported.profiles[0].id = '<unsafe-id>';
  exported.activeProfileId = '<unsafe-id>';
  assert.equal(store.importPlan(JSON.stringify(exported)).ok, false);
});

test('unsupported and secret draft fields are rejected rather than persisted or exported', () => {
  const { store } = harness();
  store.createDraft();
  const before = store.getSnapshot();
  for (const patch of [{ password: 'abc' }, { privateKey: 'abc' }, { model: '<key>secret</key>' }, { firmware: 'unsupported' }, { name: 'a'.repeat(65) }, { managementUrl: 'first\nsecond' }]) assert.equal(store.updateDraft(patch as Partial<RouterPlan>).ok, false);
  assert.equal(store.getSnapshot(), before);
  store.saveDraft();
  assert.ok(!store.exportPlan().includes('secret'));
});

test('demo cancellation ignores an already queued completion after stopping', () => {
  const { store, callbacks } = harness();
  save(store);
  store.startDemo();
  const staleCompletion = [...callbacks.values()][0]!;
  store.stopDemo();
  staleCompletion();
  assert.equal(store.getSnapshot().demo.status, 'idle');
});

test('editing the active plan stops the simulated connection and cannot restart until saved', () => {
  const { store, tick } = harness();
  const id = save(store);
  store.startDemo();
  tick();
  assert.equal(store.getSnapshot().demo.status, 'demo-active');
  store.editProfile(id);
  assert.equal(store.getSnapshot().demo.status, 'demo-active');
  store.updateDraft({ killSwitch: false });
  assert.equal(store.getSnapshot().demo.status, 'idle');
  assert.equal(store.startDemo().ok, false);
  assert.equal(store.saveDraft().ok, true);
  assert.equal(store.startDemo().ok, true);
});

test('profile switch, deletion and successful import invalidate queued demo completions', () => {
  for (const action of ['switch', 'delete', 'import'] as const) {
    const { store, callbacks } = harness();
    const first = save(store, 'Первый');
    const second = save(store, 'Второй');
    store.startDemo();
    const staleCompletion = [...callbacks.values()][0]!;
    const result = action === 'switch' ? store.selectProfile(first) : action === 'delete' ? store.deleteProfile(second) : store.importPlan(store.exportPlan());
    assert.equal(result.ok, true);
    staleCompletion();
    assert.equal(store.getSnapshot().demo.status, 'idle');
  }
});

test('reset erases saved metadata and blocks queued timer resurrection', () => {
  const storage = memoryStorage();
  const { store, callbacks } = harness(storage);
  save(store);
  store.startDemo();
  const staleCompletion = [...callbacks.values()][0]!;
  store.reset();
  staleCompletion();
  assert.equal(storage.getItem(STORAGE_KEY), null);
  assert.deepEqual(store.getSnapshot().profiles, []);
  assert.deepEqual(store.getSnapshot().journal, []);
  assert.equal(store.getSnapshot().draft, null);
  assert.equal(store.getSnapshot().demo.status, 'idle');
  assert.equal(store.startDemo().ok, false);
});

test('dispose cancels pending work and prevents further state mutation', () => {
  const { store, callbacks } = harness();
  const id = save(store);
  store.startDemo();
  const staleCompletion = [...callbacks.values()][0]!;
  store.dispose();
  const state = store.getSnapshot();
  staleCompletion();
  assert.equal(store.editProfile(id).ok, false);
  assert.equal(store.deleteProfile(id).ok, false);
  assert.equal(store.createDraft().ok, false);
  store.reset();
  assert.equal(store.getSnapshot(), state);
});

test('storage denial preserves usable in-memory plans and reports persistence failure', () => {
  const denied: StorageLike = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); }, removeItem() { throw new Error('blocked'); } };
  const { store } = harness(denied);
  assert.equal(store.getSnapshot().storageError, true);
  save(store);
  assert.equal(store.getSnapshot().profiles.length, 1);
  assert.equal(store.getSnapshot().storageError, true);
  assert.equal(JSON.parse(store.exportPlan()).profiles.length, 1);
  store.reset();
  assert.equal(store.getSnapshot().profiles.length, 0);
  assert.equal(store.getSnapshot().storageError, true);
});

test('corrupt persisted data is not partially restored or silently rewritten', () => {
  const storage = memoryStorage();
  const original = '{"password":"never-load"}';
  storage.setItem(STORAGE_KEY, original);
  const { store } = harness(storage);
  assert.deepEqual(store.getSnapshot().profiles, []);
  assert.equal(store.getSnapshot().storageError, true);
  assert.equal(storage.getItem(STORAGE_KEY), original);
});

test('deleting the final profile clears selection and repeated saves never duplicate an ID', () => {
  const { store } = harness();
  const first = save(store);
  store.editProfile(first);
  store.updateDraft({ name: 'Новое название' });
  store.saveDraft();
  assert.equal(store.getSnapshot().profiles.length, 1);
  assert.equal(store.deleteProfile(first).ok, true);
  assert.equal(store.getSnapshot().activeProfileId, null);
  assert.equal(store.analyze().readiness, 'invalid');
  assert.equal(JSON.parse(store.exportPlan()).activeProfileId, null);
});
