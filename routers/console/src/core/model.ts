/** Local router planning only. This module never accesses a network or a VPN engine. */
export type Firmware = 'openwrt' | 'routeros' | 'asuswrt-merlin' | 'keenetic' | 'pfsense' | 'opnsense' | 'generic';
export type VpnProtocol = 'openvpn' | 'wireguard' | 'vless';
export interface RouterPlan {
  name: string;
  firmware: Firmware;
  model: string;
  managementUrl: string;
  lanSubnet: string;
  /** Optional planned VPN network; never a key or a tunnel configuration. */
  vpnSubnet: string;
  vpnProtocol: VpnProtocol;
  routingMode: 'all' | 'selected';
  selectedDevices: readonly string[];
  dnsMode: 'default' | 'vpn' | 'custom';
  dnsServers: readonly string[];
  /** A preference for a future configuration, not an active firewall rule. */
  killSwitch: boolean;
}
export interface RouterProfile extends RouterPlan { id: string; updatedAt: number }
export interface Diagnostic { code: string; field: keyof RouterPlan | 'server'; severity: 'error' | 'warning' | 'info'; message: string }
export interface ValidationResult { readiness: 'invalid' | 'needs-server'; diagnostics: readonly Diagnostic[] }
export interface ActionResult { ok: boolean; error?: string }
export interface JournalEntry { id: number; at: number; message: string }
export interface Snapshot {
  profiles: readonly Readonly<RouterProfile>[];
  activeProfileId: string | null;
  draft: Readonly<{ profileId: string | null; values: Readonly<RouterPlan>; dirty: boolean }> | null;
  demo: Readonly<{ status: 'idle' | 'connecting' | 'demo-active'; profileId: string | null; startedAt: number | null }>;
  journal: readonly Readonly<JournalEntry>[];
  storageError: boolean;
}
export interface StorageLike { getItem(key: string): string | null; setItem(key: string, value: string): void; removeItem(key: string): void }
export interface StoreOptions {
  now?: () => number;
  demoDelayMs?: number;
  /** Inject together for deterministic cancellation tests. */
  schedule?: (callback: () => void, delayMs: number) => unknown;
  cancel?: (handle: unknown) => void;
}
export const STORAGE_KEY = 'tea.router.plans.v1';
export const MAX_IMPORT_BYTES = 128 * 1024;
export const MAX_PROFILES = 20;
export const FIRMWARE_LABELS: Readonly<Record<Firmware, string>> = Object.freeze({
  openwrt: 'OpenWrt', routeros: 'MikroTik RouterOS', 'asuswrt-merlin': 'ASUS / Asuswrt-Merlin',
  keenetic: 'KeeneticOS', pfsense: 'pfSense', opnsense: 'OPNsense', generic: 'Другая прошивка',
});
export const DEFAULT_PLAN: Readonly<RouterPlan> = Object.freeze({
  name: 'Домашний роутер', firmware: 'openwrt', model: '', managementUrl: 'http://192.168.1.1',
  lanSubnet: '192.168.1.0/24', vpnSubnet: '', vpnProtocol: 'wireguard', routingMode: 'all',
  selectedDevices: Object.freeze([]), dnsMode: 'vpn', dnsServers: Object.freeze([]), killSwitch: true,
});
/** Explicit examples, not discovered LAN devices. */
export const SAMPLE_DEVICES = Object.freeze([
  Object.freeze({ name: 'Ноутбук · пример', ip: '192.168.1.10' }),
  Object.freeze({ name: 'Телевизор · пример', ip: '192.168.1.20' }),
  Object.freeze({ name: 'Телефон · пример', ip: '192.168.1.30' }),
]);

const PLAN_KEYS = ['name', 'firmware', 'model', 'managementUrl', 'lanSubnet', 'vpnSubnet', 'vpnProtocol', 'routingMode', 'selectedDevices', 'dnsMode', 'dnsServers', 'killSwitch'] as const;
const PROFILE_KEYS = [...PLAN_KEYS, 'id', 'updatedAt'];
const ok = (): ActionResult => ({ ok: true });
const fail = (error: string): ActionResult => ({ ok: false, error });
const idle = (): Snapshot['demo'] => ({ status: 'idle', profileId: null, startedAt: null });
const record = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value) && Object.getPrototypeOf(value) === Object.prototype;
const exactKeys = (value: Record<string, unknown>, keys: readonly string[]) => Object.keys(value).length === keys.length && Object.keys(value).every(key => keys.includes(key));
const textValue = (value: unknown, max: number): value is string => typeof value === 'string' && value.length <= max && !/[\u0000-\u001f\u007f]/.test(value);
const addresses = (value: unknown, max: number): value is string[] => Array.isArray(value) && value.length <= max && value.every(ip => textValue(ip, 45));
const privateMaterial = (value: string) => /-----BEGIN\s+(?:[A-Z ]*PRIVATE KEY|CERTIFICATE)-----|\[Interface\]|<\/?(?:key|cert|tls-auth|tls-crypt)>|(?:^|\s)(?:PrivateKey|PresharedKey)\s*=/i.test(value);

function planShape(value: unknown, profile = false): value is RouterPlan {
  if (!record(value) || !exactKeys(value, profile ? PROFILE_KEYS : PLAN_KEYS)) return false;
  if (!textValue(value.name, 64) || !textValue(value.model, 100) || !textValue(value.managementUrl, 512) || !textValue(value.lanSubnet, 45) || !textValue(value.vpnSubnet, 45)) return false;
  if (Object.values(value).some(item => typeof item === 'string' && privateMaterial(item))) return false;
  return typeof value.firmware === 'string' && Object.hasOwn(FIRMWARE_LABELS, value.firmware)
    && ['openvpn', 'wireguard', 'vless'].includes(value.vpnProtocol as string)
    && ['all', 'selected'].includes(value.routingMode as string)
    && ['default', 'vpn', 'custom'].includes(value.dnsMode as string)
    && addresses(value.selectedDevices, 64) && addresses(value.dnsServers, 3) && typeof value.killSwitch === 'boolean';
}
function copyPlan(value: RouterPlan): RouterPlan {
  return { name: value.name, firmware: value.firmware, model: value.model, managementUrl: value.managementUrl,
    lanSubnet: value.lanSubnet, vpnSubnet: value.vpnSubnet, vpnProtocol: value.vpnProtocol,
    routingMode: value.routingMode, selectedDevices: [...value.selectedDevices], dnsMode: value.dnsMode,
    dnsServers: [...value.dnsServers], killSwitch: value.killSwitch };
}
function cleanPlan(value: RouterPlan): RouterPlan {
  return { ...copyPlan(value), name: value.name.trim(), model: value.model.trim(), managementUrl: value.managementUrl.trim(),
    lanSubnet: value.lanSubnet.trim(), vpnSubnet: value.vpnSubnet.trim(),
    selectedDevices: value.selectedDevices.map(ip => ip.trim()), dnsServers: value.dnsServers.map(ip => ip.trim()) };
}
function freezePlan<T extends RouterPlan>(value: T): Readonly<T> {
  return Object.freeze({ ...value, selectedDevices: Object.freeze([...value.selectedDevices]), dnsServers: Object.freeze([...value.dnsServers]) });
}
function immutable(value: Snapshot): Snapshot {
  return Object.freeze({ ...value, profiles: Object.freeze(value.profiles.map(freezePlan)),
    draft: value.draft ? Object.freeze({ ...value.draft, values: freezePlan(value.draft.values) }) : null,
    demo: Object.freeze({ ...value.demo }), journal: Object.freeze(value.journal.map(entry => Object.freeze({ ...entry }))) });
}

/** Strict dotted decimal: no shorthand, octal, hex or leading zeroes. */
export function parseIPv4(input: string): number | null {
  if (!/^(?:0|[1-9]\d{0,2})(?:\.(?:0|[1-9]\d{0,2})){3}$/.test(input)) return null;
  const octets = input.split('.').map(Number);
  return octets.some(part => part > 255) ? null : octets.reduce((address, part) => address * 256 + part, 0);
}
const ipText = (ip: number) => [24, 16, 8, 0].map(shift => (ip >>> shift) & 255).join('.');
const isPrivate = (ip: number) => (ip >= 0x0a000000 && ip <= 0x0affffff) || (ip >= 0xac100000 && ip <= 0xac1fffff) || (ip >= 0xc0a80000 && ip <= 0xc0a8ffff);
const isUnicast = (ip: number) => ip >= 0x01000000 && ip < 0xe0000000 && !(ip >= 0x7f000000 && ip <= 0x7fffffff) && !(ip >= 0xa9fe0000 && ip <= 0xa9feffff);
export interface Subnet { address: number; network: number; broadcast: number; prefix: number; canonical: string }
export function parseSubnet(input: string): Subnet | null {
  const parts = input.split('/');
  if (parts.length !== 2 || !/^(?:0|[1-9]\d?)$/.test(parts[1]!)) return null;
  const address = parseIPv4(parts[0]!);
  const prefix = Number(parts[1]);
  if (address === null || prefix > 32) return null;
  const size = 2 ** (32 - prefix);
  const network = Math.floor(address / size) * size;
  return { address, network, broadcast: network + size - 1, prefix, canonical: `${ipText(network)}/${prefix}` };
}
const hostInSubnet = (ip: number, subnet: Subnet) => ip > subnet.network && ip < subnet.broadcast;
const overlap = (a: Subnet, b: Subnet) => a.network <= b.broadcast && b.network <= a.broadcast;

function managementAddress(raw: string): { ip: number | null; error?: string } {
  const match = /^https?:\/\/([^/?#]+)(?:\/[^?#]*)?$/.exec(raw);
  if (!match || raw.includes('@') || /\s|\\/.test(raw)) return { ip: null, error: 'Укажите HTTP(S)-адрес без логина, пароля, параметров и фрагмента.' };
  try {
    const url = new URL(raw);
    const authority = match[1]!;
    const originalHost = authority.replace(/:\d+$/, '');
    if (originalHost.toLowerCase() !== url.hostname.toLowerCase()) return { ip: null, error: 'Используйте полный IPv4-адрес или обычное доменное имя.' };
    const ip = parseIPv4(url.hostname);
    if (ip !== null) {
      if (!isUnicast(ip)) return { ip: null, error: 'Адрес управления должен вести на роутер, а не на loopback, multicast или служебный адрес.' };
      if (url.protocol === 'http:' && !isPrivate(ip)) return { ip: null, error: 'HTTP разрешён только для частного адреса локальной сети. Для других адресов укажите HTTPS.' };
      return { ip };
    }
    if (url.protocol !== 'https:') return { ip: null, error: 'Для HTTP укажите частный IPv4-адрес. Для доменного имени используйте HTTPS.' };
    if (url.hostname.length > 253 || !/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(url.hostname)) return { ip: null, error: 'Укажите корректное доменное имя или IPv4-адрес роутера.' };
    return { ip: null };
  } catch { return { ip: null, error: 'Адрес управления некорректен. Пример: http://192.168.1.1.' }; }
}

export function validatePlan(input: RouterPlan): ValidationResult {
  const diagnostics: Diagnostic[] = [];
  const add = (severity: Diagnostic['severity'], code: string, field: Diagnostic['field'], message: string) => diagnostics.push({ severity, code, field, message });
  if (!planShape(copyPlan(input))) {
    add('error', 'schema', 'name', 'План содержит неподдерживаемые значения. Используйте только параметры формы; VPN-ключи и конфигурации здесь не принимаются.');
    return { readiness: 'invalid', diagnostics };
  }
  const plan = cleanPlan(input);
  if (!plan.name) add('error', 'name.required', 'name', 'Укажите название профиля.');
  if (!plan.model) add('warning', 'model.unknown', 'model', 'Добавьте модель и версию прошивки перед настройкой устройства: доступность VPN зависит от них.');
  const lan = parseSubnet(plan.lanSubnet);
  const usableLan = lan && lan.prefix >= 8 && lan.prefix <= 30 && isPrivate(lan.network) && isPrivate(lan.broadcast);
  if (!usableLan) add('error', 'lan.invalid', 'lanSubnet', 'Укажите частную IPv4-подсеть LAN с маской от /8 до /30, например 192.168.1.0/24.');
  else if (lan.address !== lan.network) add('error', 'lan.network', 'lanSubnet', `Нужен адрес сети: ${lan.canonical}.`);
  const management = managementAddress(plan.managementUrl);
  if (management.error) add('error', 'management.invalid', 'managementUrl', management.error);
  else if (management.ip !== null && isPrivate(management.ip) && usableLan && !hostInSubnet(management.ip, lan)) add('error', 'management.outside-lan', 'managementUrl', 'Частный адрес управления должен быть адресом устройства внутри выбранной LAN-подсети.');
  else if (management.ip === null || !isPrivate(management.ip)) add('warning', 'management.unverified', 'managementUrl', 'Соответствие внешнего адреса или домена вашему роутеру нужно проверить вручную. Приложение не обращается к этому адресу.');
  if (plan.vpnSubnet) {
    const vpn = parseSubnet(plan.vpnSubnet);
    if (!vpn || vpn.prefix < 1 || vpn.prefix > 30 || !isUnicast(vpn.network) || !isUnicast(vpn.broadcast)) add('error', 'vpn-subnet.invalid', 'vpnSubnet', 'Укажите корректную IPv4-сеть VPN с маской /1–/30 либо оставьте поле пустым до получения данных сервера.');
    else if (vpn.address !== vpn.network) add('error', 'vpn-subnet.network', 'vpnSubnet', `Нужен адрес VPN-сети: ${vpn.canonical}.`);
    else if (lan && overlap(lan, vpn)) add('error', 'subnets.overlap', 'vpnSubnet', 'Сети LAN и VPN пересекаются. Для будущего туннеля нужна другая подсеть.');
  }
  if (plan.routingMode === 'selected' && plan.selectedDevices.length === 0) add('error', 'devices.required', 'selectedDevices', 'Добавьте хотя бы один IPv4-адрес устройства для выборочной маршрутизации.');
  const seenDevices = new Set<string>();
  for (const address of plan.selectedDevices) {
    const ip = parseIPv4(address);
    if (ip === null || !usableLan || !hostInSubnet(ip, lan)) add('error', 'devices.outside-lan', 'selectedDevices', `Устройство ${address || '(пустой адрес)'} должно иметь обычный IPv4-адрес внутри LAN.`);
    else if (ip === management.ip) add('error', 'devices.router', 'selectedDevices', 'Адрес самого роутера нельзя добавить как клиентское устройство.');
    if (seenDevices.has(address)) add('error', 'devices.duplicate', 'selectedDevices', `Адрес ${address} повторяется.`);
    seenDevices.add(address);
  }
  if (plan.routingMode === 'selected') add('info', 'devices.static-lease', 'selectedDevices', 'Закрепите адреса выбранных устройств в DHCP роутера перед применением будущей конфигурации.');
  if (plan.dnsMode === 'custom' && plan.dnsServers.length === 0) add('error', 'dns.required', 'dnsServers', 'Укажите от одного до трёх IPv4-адресов DNS.');
  const seenDns = new Set<string>();
  for (const address of plan.dnsServers) {
    const ip = parseIPv4(address);
    if (ip === null || !isUnicast(ip)) add('error', 'dns.invalid', 'dnsServers', `DNS ${address || '(пустой адрес)'} должен быть корректным IPv4-адресом сервера.`);
    if (seenDns.has(address)) add('error', 'dns.duplicate', 'dnsServers', `DNS ${address} повторяется.`);
    seenDns.add(address);
  }
  if (plan.dnsMode === 'default') add('warning', 'dns.default', 'dnsMode', 'DNS роутера может проходить вне будущего VPN. Проверка маршрута DNS потребуется на устройстве.');
  if (plan.vpnProtocol === 'vless') add('warning', 'protocol.vless', 'vpnProtocol', 'VLESS требует отдельного совместимого движка и проверки режима TUN/маршрутизации. Стандартный VPN-клиент прошивки может его не поддерживать.');
  else add('warning', 'protocol.verify', 'vpnProtocol', `Поддержку ${plan.vpnProtocol === 'wireguard' ? 'WireGuard' : 'OpenVPN'}, нужные пакеты и ограничения проверьте для вашей модели и версии ${FIRMWARE_LABELS[plan.firmware]}.`);
  if (plan.killSwitch) add('info', 'firewall.planned', 'killSwitch', 'Блокировка трафика при разрыве пока только запланирована. Правила firewall на роутере не изменены.');
  add('info', 'server.required', 'server', 'Нужны данные VPN-сервера и проверка на устройстве. План не подключает VPN и не меняет настройки роутера.');
  return { readiness: diagnostics.some(item => item.severity === 'error') ? 'invalid' : 'needs-server', diagnostics };
}

interface Backup { kind: 'tea-router-plan'; version: 1; profiles: RouterProfile[]; activeProfileId: string | null }
function parseBackup(raw: string): Backup {
  if (raw.length > MAX_IMPORT_BYTES || new TextEncoder().encode(raw).byteLength > MAX_IMPORT_BYTES) throw new Error('Файл плана слишком большой. Максимум — 128 КБ.');
  let input: unknown;
  try { input = JSON.parse(raw); } catch { throw new Error('Файл должен содержать корректный JSON-план TEA VPN.'); }
  function depth(value: unknown, level: number): void {
    if (level > 5) throw new Error('Вложенность файла превышает допустимую.');
    if (value !== null && typeof value === 'object') {
      for (const [key, child] of Object.entries(value)) {
        if (/password|passwd|secret|private.?key|preshared|credential|token|certificate|^config$|^ovpn$|^__proto__$|^constructor$|^prototype$/i.test(key)) throw new Error('Файл содержит ключи, пароли или неподдерживаемые данные. Импортируйте только локальный план TEA VPN.');
        depth(child, level + 1);
      }
    } else if (typeof value === 'string' && privateMaterial(value)) throw new Error('VPN-ключи и конфигурации нельзя хранить в локальном плане.');
  }
  depth(input, 0);
  if (!record(input) || !exactKeys(input, ['kind', 'version', 'profiles', 'activeProfileId']) || input.kind !== 'tea-router-plan' || input.version !== 1 || !Array.isArray(input.profiles) || input.profiles.length > MAX_PROFILES) throw new Error('Неизвестный формат плана. Нужен экспорт TEA VPN версии 1, до 20 профилей.');
  const ids = new Set<string>();
  const profiles = input.profiles.map((value): RouterProfile => {
    if (!planShape(value, true) || !record(value) || typeof value.id !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(value.id) || typeof value.updatedAt !== 'number' || !Number.isSafeInteger(value.updatedAt) || value.updatedAt < 0 || value.updatedAt > 8.64e15) throw new Error('Один из профилей содержит недопустимые поля.');
    if (ids.has(value.id)) throw new Error('В файле повторяются идентификаторы профилей.');
    ids.add(value.id);
    const plan = cleanPlan(value);
    const validation = validatePlan(plan);
    if (validation.readiness === 'invalid') throw new Error(`Профиль «${plan.name || 'без названия'}»: ${validation.diagnostics.find(item => item.severity === 'error')!.message}`);
    return { ...plan, id: value.id, updatedAt: value.updatedAt };
  });
  if (input.activeProfileId !== null && (typeof input.activeProfileId !== 'string' || !ids.has(input.activeProfileId))) throw new Error('Активный профиль отсутствует в файле.');
  if (profiles.length > 0 && input.activeProfileId === null) throw new Error('В файле не выбран активный профиль.');
  return { kind: 'tea-router-plan', version: 1, profiles, activeProfileId: input.activeProfileId as string | null };
}

/** Inspect an upload before asking the user to replace their saved plans. */
export function validateImportPlan(raw: string): ActionResult {
  try { parseBackup(raw); return ok(); }
  catch (error) { return fail(error instanceof Error ? error.message : 'Не удалось прочитать файл плана.'); }
}

export function createRouterStore(storage: StorageLike, options: StoreOptions = {}) {
  const now = options.now ?? Date.now;
  const schedule = options.schedule ?? ((callback: () => void, delay: number) => setTimeout(callback, delay));
  const cancel = options.cancel ?? (handle => clearTimeout(handle as ReturnType<typeof setTimeout>));
  const timestamp = () => Math.max(0, Math.min(8.64e15, Math.trunc(now()) || 0));
  const listeners = new Set<() => void>();
  let timer: unknown;
  let generation = 0;
  let sequence = 0;
  let disposed = false;
  let snapshot: Snapshot = immutable({ profiles: [], activeProfileId: null, draft: null, demo: idle(), journal: [], storageError: false });
  const backup = (): Backup => ({ kind: 'tea-router-plan', version: 1,
    profiles: snapshot.profiles.map(profile => ({ ...copyPlan(profile), id: profile.id, updatedAt: profile.updatedAt })), activeProfileId: snapshot.activeProfileId });
  function publish(next: Snapshot, persist = false) {
    if (disposed) return;
    snapshot = immutable(next);
    if (persist) {
      try { storage.setItem(STORAGE_KEY, JSON.stringify(backup())); snapshot = immutable({ ...snapshot, storageError: false }); }
      catch { snapshot = immutable({ ...snapshot, storageError: true }); }
    }
    for (const listener of listeners) listener();
  }
  function journal(message: string): readonly JournalEntry[] {
    return [...snapshot.journal, { id: ++sequence, at: timestamp(), message }].slice(-60);
  }
  function stopTimer() { generation++; if (timer !== undefined) { cancel(timer); timer = undefined; } }
  function active() { return snapshot.profiles.find(profile => profile.id === snapshot.activeProfileId) ?? null; }
  function newId() {
    let id: string;
    do { id = `router_${timestamp().toString(36)}_${(++sequence).toString(36)}`; } while (snapshot.profiles.some(profile => profile.id === id));
    return id;
  }
  try {
    const saved = storage.getItem(STORAGE_KEY);
    if (saved !== null) { const data = parseBackup(saved); snapshot = immutable({ ...snapshot, profiles: data.profiles, activeProfileId: data.activeProfileId }); }
  } catch { snapshot = immutable({ ...snapshot, storageError: true, journal: journal('Сохранённый план не загружен: данные повреждены или локальное хранилище недоступно.') }); }

  return {
    getSnapshot: () => snapshot,
    subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    createDraft(firmware: Firmware = 'openwrt'): ActionResult {
      if (disposed) return fail('Панель закрыта.');
      if (!Object.hasOwn(FIRMWARE_LABELS, firmware)) return fail('Неизвестное семейство прошивки.');
      if (snapshot.profiles.length >= MAX_PROFILES) return fail('Можно сохранить не больше 20 профилей.');
      if (snapshot.draft?.dirty) return fail('Сначала сохраните или отмените текущий черновик.');
      stopTimer();
      publish({ ...snapshot, draft: { profileId: null, values: { ...copyPlan(DEFAULT_PLAN), firmware }, dirty: true }, demo: idle() });
      return ok();
    },
    editProfile(id: string): ActionResult {
      if (disposed) return fail('Панель закрыта.');
      const profile = snapshot.profiles.find(item => item.id === id);
      if (!profile) return fail('Профиль не найден.');
      if (snapshot.draft?.dirty) return fail('Сначала сохраните или отмените текущий черновик.');
      publish({ ...snapshot, draft: { profileId: id, values: copyPlan(profile), dirty: false } });
      return ok();
    },
    updateDraft(patch: Partial<RouterPlan>): ActionResult {
      if (disposed || !snapshot.draft) return fail('Сначала создайте или откройте черновик.');
      if (!record(patch) || Object.keys(patch).some(key => !PLAN_KEYS.includes(key as keyof RouterPlan))) return fail('Черновик содержит неподдерживаемое поле.');
      const values = { ...copyPlan(snapshot.draft.values), ...patch };
      if (!planShape(values)) return fail('Недопустимый формат полей: проверьте длину текста и список адресов.');
      if (JSON.stringify(values) === JSON.stringify(snapshot.draft.values)) return ok();
      stopTimer();
      const saved = snapshot.profiles.find(profile => profile.id === snapshot.draft!.profileId);
      publish({ ...snapshot, draft: { ...snapshot.draft, values, dirty: !saved || JSON.stringify(values) !== JSON.stringify(copyPlan(saved)) }, demo: idle() });
      return ok();
    },
    discardDraft() { if (!disposed) publish({ ...snapshot, draft: null }); },
    saveDraft(): ActionResult {
      if (disposed || !snapshot.draft) return fail('Нет черновика для сохранения.');
      const values = cleanPlan(snapshot.draft.values);
      const result = validatePlan(values);
      if (result.readiness === 'invalid') return fail(result.diagnostics.find(item => item.severity === 'error')!.message);
      const id = snapshot.draft.profileId ?? newId();
      const profile: RouterProfile = { ...values, id, updatedAt: timestamp() };
      const exists = snapshot.profiles.some(item => item.id === id);
      if (!exists && snapshot.profiles.length >= MAX_PROFILES) return fail('Можно сохранить не больше 20 профилей.');
      const profiles = exists ? snapshot.profiles.map(item => item.id === id ? profile : item) : [...snapshot.profiles, profile];
      stopTimer();
      publish({ ...snapshot, profiles, activeProfileId: id, draft: null, demo: idle(), journal: journal(`Локальный план «${profile.name}» сохранён. Настройки устройства не изменены.`) }, true);
      return ok();
    },
    selectProfile(id: string): ActionResult {
      if (disposed) return fail('Панель закрыта.');
      if (!snapshot.profiles.some(item => item.id === id)) return fail('Профиль не найден.');
      if (id === snapshot.activeProfileId) return ok();
      if (snapshot.draft?.dirty) return fail('Сначала сохраните или отмените текущий черновик.');
      stopTimer();
      publish({ ...snapshot, activeProfileId: id, draft: null, demo: idle() }, true);
      return ok();
    },
    deleteProfile(id: string): ActionResult {
      if (disposed) return fail('Панель закрыта.');
      const profile = snapshot.profiles.find(item => item.id === id);
      if (!profile) return fail('Профиль не найден.');
      if (snapshot.draft?.dirty) return fail('Сначала сохраните или отмените текущий черновик.');
      const profiles = snapshot.profiles.filter(item => item.id !== id);
      stopTimer();
      publish({ ...snapshot, profiles, activeProfileId: snapshot.activeProfileId === id ? profiles[0]?.id ?? null : snapshot.activeProfileId,
        draft: snapshot.draft?.profileId === id ? null : snapshot.draft, demo: idle(), journal: journal(`Локальный план «${profile.name}» удалён.`) }, true);
      return ok();
    },
    analyze(): ValidationResult {
      const plan = snapshot.draft?.values ?? active();
      return plan ? validatePlan(plan) : { readiness: 'invalid', diagnostics: [{ code: 'profile.required', severity: 'error', field: 'name', message: 'Создайте профиль роутера для проверки плана.' }] };
    },
    startDemo(): ActionResult {
      if (disposed) return fail('Панель закрыта.');
      if (snapshot.draft?.dirty) return fail('Сначала сохраните или отмените черновик. Демонстрация использует сохранённый план.');
      const profile = active();
      if (!profile) return fail('Сначала сохраните профиль роутера.');
      const validation = validatePlan(profile);
      if (validation.readiness === 'invalid') return fail('Исправьте ошибки плана перед демонстрацией.');
      if (snapshot.demo.status !== 'idle') return ok();
      stopTimer();
      const ticket = generation;
      publish({ ...snapshot, demo: { status: 'connecting', profileId: profile.id, startedAt: null }, journal: journal('Запущена локальная демонстрация сценария. Сетевых запросов нет.') });
      timer = schedule(() => {
        if (disposed || ticket !== generation || snapshot.activeProfileId !== profile.id) return;
        timer = undefined;
        publish({ ...snapshot, demo: { status: 'demo-active', profileId: profile.id, startedAt: timestamp() }, journal: journal('Демонстрация активна. VPN не подключён, трафик устройства не защищён этим планом.') });
      }, Math.max(0, Math.min(options.demoDelayMs ?? 900, 30_000)));
      return ok();
    },
    stopDemo() {
      stopTimer();
      if (!disposed && snapshot.demo.status !== 'idle') publish({ ...snapshot, demo: idle(), journal: journal('Локальная демонстрация остановлена.') });
    },
    exportPlan(): string { return JSON.stringify(backup(), null, 2); },
    importPlan(raw: string): ActionResult {
      if (disposed) return fail('Панель закрыта.');
      if (snapshot.draft?.dirty) return fail('Сначала сохраните или отмените текущий черновик.');
      let data: Backup;
      try { data = parseBackup(raw); } catch (error) { return fail(error instanceof Error ? error.message : 'Не удалось прочитать файл плана.'); }
      stopTimer();
      publish({ ...snapshot, profiles: data.profiles, activeProfileId: data.activeProfileId, draft: null, demo: idle(), journal: journal(`Импортирован локальный план: профилей ${data.profiles.length}. Настройки устройства не изменены.`) }, true);
      return ok();
    },
    clearJournal() { if (!disposed) publish({ ...snapshot, journal: [] }); },
    /** Caller must request explicit confirmation in the interface. */
    reset() {
      if (disposed) return;
      stopTimer();
      let storageError = false;
      try { storage.removeItem(STORAGE_KEY); } catch { storageError = true; }
      publish({ profiles: [], activeProfileId: null, draft: null, demo: idle(), journal: [], storageError });
    },
    dispose() { stopTimer(); disposed = true; listeners.clear(); },
  };
}
export type RouterStore = ReturnType<typeof createRouterStore>;
