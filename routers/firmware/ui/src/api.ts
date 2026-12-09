export interface Bootstrap { authenticated: boolean; setupRequired: boolean; csrfToken?: string }
export type WifiSecurity = 'open' | 'protected';
export interface WifiUpdate {
  ssid2g: string; ssid5g: string; ssidVpn5g?: string;
  security2g?: WifiSecurity; password2g?: string;
  security5g?: WifiSecurity; password5g?: string;
  securityVpn5g?: WifiSecurity; passwordVpn5g?: string;
}
export interface RouterTraffic {
  downloadMbps: number | null; uploadMbps: number | null;
  sampleSeconds: number; windowSeconds: 60; available: boolean;
}
export type DeviceWifi = '2g' | '5g' | 'Vpn5g';
export interface Device {
  name: string; ip: string; mac: string; connection: string;
  ips?: string[]; online?: boolean; internetBlocked?: boolean;
  allowedWifi?: DeviceWifi[]; isCurrent?: boolean; currentWifi?: DeviceWifi | null;
}
export interface DeviceUpdate {
  mac: string; name: string; internetBlocked: boolean; allowedWifi: DeviceWifi[];
}
export interface RouterStatus {
  router: {
    model: string; firmware: string; uptime: number; wanIp: string | null; online: boolean;
    wanGateway?: string | null; wanDns?: string[]; wanProtocol?: string; wanConnected?: boolean; wanKnown?: boolean;
    internetVerified?: boolean; wanError?: string | null; traffic?: RouterTraffic;
  };
  wifi: {
    ssid2g: string; ssid5g: string; ssidVpn5g?: string; splitConfigured?: boolean;
    security2g?: WifiSecurity; security5g?: WifiSecurity; securityVpn5g?: WifiSecurity;
    hasPassword2g?: boolean; hasPassword5g?: boolean; hasPasswordVpn5g?: boolean;
  };
  devices: Device[];
}
export interface Country { id: string; name: string; flag?: string }
export interface LanState { networks: { split_configured: boolean; ssid_2g: string; ssid_5g: string; ssid_vpn: string; lan_vpn: boolean | null } }
export interface VpnState {
  strictPolicy?: { enrolled?: boolean; received_policy_version?: number; applied_policy_version?: number; policy_application_status?: string; routing_scope?: 'all_public_ru_safe' | 'pinned_ru_split' };
  enabled: boolean;
  connected: boolean;
  directAllowed?: boolean;
  error?: string | null;
  selectedCountry: string | null;
  effectiveCountry?: string | null;
  failoverActive?: boolean;
  directFallbackActive?: boolean;
  russianServicesAvailable?: boolean | null;
  countries: Country[];
  subscription: { status: 'lifetime' | 'annual' | 'unpaid' | 'active' | 'unknown'; expired?: boolean; label?: string; expiresAt?: string | null; paymentUrl?: string };
  pairing: Pairing;
  bypassDomains: string[];
}
export interface Pairing { paired: boolean; code?: string | null; userCode?: string | null; verificationUri?: string; verificationUriComplete?: string; expiresAt?: string | null; interval?: number }
export interface LuciSession { authenticated: true; url: '/cgi-bin/luci/admin/status/overview' }
export interface UpdatePolicy {
  mode: 'automatic' | 'notify' | 'manual'; channel: 'pilot' | 'stable'; window_start: number; window_end: number;
}
export interface UpdateState {
  release_id?: string; campaign_id?: string;
  state?: 'idle' | 'downloading' | 'verified' | 'installing' | 'awaiting_health' | 'healthy' | 'rolled_back' | 'failed' | 'deferred';
  error_code?: string; attempts?: number; next_attempt_at?: number; installed_sequence?: number;
}
export interface RouterUpdates {
  policy: UpdatePolicy; status: UpdateState; enrolled: boolean; updaterAvailable: boolean;
  offer?: { release_id: string; campaign_id: string; channel: 'pilot' | 'stable' } | null;
}
export interface UpdateInstall { ok: true; scheduled: boolean; release_id?: string; reason?: string }
export class ApiError extends Error {
  constructor(message: string, public status = 0) { super(message); }
}
const demo = new URLSearchParams(window.location.search).get('demo') === '1';
export const isDemo = demo;

let csrfToken = '';
const object = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value);
const text = (value: unknown, max = 1024): value is string => typeof value === 'string' && value.length <= max;
function validPairing(value: unknown): boolean {
  return object(value) && typeof value.paired === 'boolean'
    && ['code', 'userCode', 'verificationUri', 'verificationUriComplete', 'expiresAt'].every(key => value[key] == null || text(value[key]));
}
function validWifi(value: unknown): boolean {
  return object(value) && text(value.ssid2g) && text(value.ssid5g)
    && (value.ssidVpn5g === undefined || text(value.ssidVpn5g))
    && (value.splitConfigured === undefined || typeof value.splitConfigured === 'boolean')
    && ['security2g', 'security5g', 'securityVpn5g'].every(key => value[key] === undefined || value[key] === 'open' || value[key] === 'protected')
    && ['hasPassword2g', 'hasPassword5g', 'hasPasswordVpn5g'].every(key => value[key] === undefined || typeof value[key] === 'boolean');
}
function validTraffic(value: unknown): boolean {
  return object(value) && typeof value.available === 'boolean' && value.windowSeconds === 60
    && typeof value.sampleSeconds === 'number' && Number.isFinite(value.sampleSeconds) && value.sampleSeconds >= 0
    && ['downloadMbps', 'uploadMbps'].every(key => value[key] === null || typeof value[key] === 'number' && Number.isFinite(value[key]) && value[key] >= 0)
    && (!value.available || value.sampleSeconds > 0 && typeof value.downloadMbps === 'number' && typeof value.uploadMbps === 'number');
}
function validDevices(value: unknown): boolean {
  return Array.isArray(value) && value.length <= 4096 && value.every(item => object(item)
    && ['name', 'ip', 'mac', 'connection'].every(key => text(item[key]))
    && ['online', 'internetBlocked', 'isCurrent'].every(key => item[key] === undefined || typeof item[key] === 'boolean')
    && (item.currentWifi == null || ['2g', '5g', 'Vpn5g'].includes(String(item.currentWifi)))
    && (item.ips === undefined || Array.isArray(item.ips) && item.ips.length <= 32 && item.ips.every(ip => text(ip, 128)))
    && (item.allowedWifi === undefined || Array.isArray(item.allowedWifi) && item.allowedWifi.length <= 3
      && new Set(item.allowedWifi).size === item.allowedWifi.length && item.allowedWifi.every(key => ['2g', '5g', 'Vpn5g'].includes(String(key)))));
}
function validResponse(path: string, value: Record<string, unknown>): boolean {
  if (path === 'lan') return object(value.networks) && typeof value.networks.split_configured === 'boolean'
    && ['ssid_2g', 'ssid_5g', 'ssid_vpn'].every(key => text((value.networks as Record<string, unknown>)[key], 32))
    && (value.networks.lan_vpn === null || typeof value.networks.lan_vpn === 'boolean');
  if (path === 'updates/install') return value.ok === true && typeof value.scheduled === 'boolean'
    && (value.release_id === undefined || text(value.release_id, 96) && /^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(value.release_id))
    && (!value.scheduled || typeof value.release_id === 'string')
    && (value.reason === undefined || ['already_installed', 'quarantined', 'retry_scheduled', 'already_running', 'management_disabled', 'updater_unavailable', 'no_offer', 'policy_deferred', 'channel_mismatch'].includes(String(value.reason)));
  if (path === 'updates') return object(value.policy) && typeof value.enrolled === 'boolean' && typeof value.updaterAvailable === 'boolean'
    && ['automatic', 'notify', 'manual'].includes(String(value.policy.mode)) && ['pilot', 'stable'].includes(String(value.policy.channel))
    && ['window_start', 'window_end'].every(key => Number.isInteger((value.policy as Record<string, unknown>)[key]) && Number((value.policy as Record<string, unknown>)[key]) >= 0 && Number((value.policy as Record<string, unknown>)[key]) <= 23)
    && object(value.status)
    && (value.status.state === undefined || ['idle', 'downloading', 'verified', 'installing', 'awaiting_health', 'healthy', 'rolled_back', 'failed', 'deferred'].includes(String(value.status.state)))
    && ['release_id', 'campaign_id'].every(key => (value.status as Record<string, unknown>)[key] === undefined || typeof (value.status as Record<string, unknown>)[key] === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(String((value.status as Record<string, unknown>)[key])))
    && (value.status.error_code === undefined || text(value.status.error_code, 64) && /^[A-Z][A-Z0-9_]*$/.test(value.status.error_code))
    && ['attempts', 'installed_sequence'].every(key => (value.status as Record<string, unknown>)[key] === undefined || Number.isInteger((value.status as Record<string, unknown>)[key]) && Number((value.status as Record<string, unknown>)[key]) >= 0 && Number((value.status as Record<string, unknown>)[key]) <= 2147483647)
    && (value.status.next_attempt_at === undefined || typeof value.status.next_attempt_at === 'number' && Number.isFinite(value.status.next_attempt_at) && value.status.next_attempt_at >= 0 && value.status.next_attempt_at <= 32503680000)
    && (value.offer == null || object(value.offer) && ['pilot', 'stable'].includes(String(value.offer.channel))
      && ['release_id', 'campaign_id'].every(key => typeof (value.offer as Record<string, unknown>)[key] === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(String((value.offer as Record<string, unknown>)[key]))));
  if (path === 'luci-session') return value.authenticated === true && value.url === '/cgi-bin/luci/admin/status/overview';
  if (['bootstrap', 'login', 'setup', 'logout'].includes(path)) return typeof value.authenticated === 'boolean' && typeof value.setupRequired === 'boolean';
  if (path === 'pair') return validPairing(value);
  if (path === 'wifi' || path === 'wifi/ensure' || path === 'wan') return value.ok === true;
  if (path === 'devices') return value.ok === true && validDevices(value.devices);
  if (path === 'status') return object(value.router) && text(value.router.model) && text(value.router.firmware)
    && typeof value.router.uptime === 'number' && Number.isFinite(value.router.uptime) && value.router.uptime >= 0
    && (value.router.wanIp == null || text(value.router.wanIp)) && typeof value.router.online === 'boolean'
    && ['wanGateway', 'wanProtocol', 'wanError'].every(key => value.router && ((value.router as Record<string, unknown>)[key] == null || text((value.router as Record<string, unknown>)[key])))
    && ['wanConnected', 'wanKnown', 'internetVerified'].every(key => value.router && ((value.router as Record<string, unknown>)[key] === undefined || typeof (value.router as Record<string, unknown>)[key] === 'boolean'))
    && (value.router.wanDns === undefined || Array.isArray(value.router.wanDns) && value.router.wanDns.length <= 32 && value.router.wanDns.every(item => text(item, 128)))
    && (value.router.traffic === undefined || validTraffic(value.router.traffic))
    && validWifi(value.wifi)
    && validDevices(value.devices);
  return typeof value.enabled === 'boolean' && typeof value.connected === 'boolean'
    && (value.directAllowed === undefined || typeof value.directAllowed === 'boolean')
    && (value.error == null || text(value.error)) && (value.selectedCountry == null || text(value.selectedCountry))
    && (value.effectiveCountry == null || typeof value.effectiveCountry === 'string' && /^[A-Z]{2}$/.test(value.effectiveCountry))
    && (value.failoverActive === undefined || typeof value.failoverActive === 'boolean')
    && (value.directFallbackActive === undefined || typeof value.directFallbackActive === 'boolean')
    && (value.russianServicesAvailable == null || typeof value.russianServicesAvailable === 'boolean')
    && Array.isArray(value.countries) && value.countries.length <= 300
    && value.countries.every(item => object(item) && text(item.id) && text(item.name) && (item.flag == null || text(item.flag, 32)))
    && object(value.subscription) && ['lifetime', 'annual', 'unpaid', 'active', 'unknown'].includes(String(value.subscription.status))
    && (value.subscription.expired === undefined || typeof value.subscription.expired === 'boolean')
    && ['label', 'expiresAt', 'paymentUrl'].every(key => (value.subscription as Record<string, unknown>)[key] == null || text((value.subscription as Record<string, unknown>)[key]))
    && validPairing(value.pairing) && Array.isArray(value.bypassDomains) && value.bypassDomains.length <= 1000
    && value.bypassDomains.every(item => text(item, 253));
}
async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  if (demo) return demoRequest(path, method, body) as Promise<T>;
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 15_000);
  try {
    const response = await fetch(`/cgi-bin/teavpn/${path}`, {
      method, credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
      headers: { Accept: 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}), ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {}) },
      ...(method !== 'GET' ? { body: JSON.stringify({ ...(object(body) ? body : {}), _csrf: csrfToken }) } : {}),
    });
    const value = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(text(value?.error?.message) ? value.error.message : text(value?.error) ? value.error : `Роутер вернул ошибку (${response.status}).`, response.status);
    if (!object(value) || !validResponse(path, value)) throw new ApiError('Роутер вернул некорректный ответ.');
    if (typeof value.csrfToken === 'string') csrfToken = value.csrfToken;
    return value as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError('Нет связи с роутером. Проверьте подключение к его сети и повторите попытку.');
  } finally { clearTimeout(timeout); }
}

export const api = {
  bootstrap: () => request<Bootstrap>('bootstrap'),
  login: (password: string) => request<Bootstrap>('login', 'POST', { password }),
  setup: (password: string) => request<Bootstrap>('setup', 'POST', { password }),
  logout: () => request<Bootstrap>('logout', 'POST', {}),
  status: () => request<RouterStatus>('status'),
  lan: () => request<LanState>('lan'),
  updateLan: (vpn: boolean) => request<LanState>('lan', 'POST', { vpn }),
  updates: () => request<RouterUpdates>('updates'),
  updateUpdates: (values: UpdatePolicy) => request<RouterUpdates>('updates', 'POST', values),
  installUpdate: (release_id: string) => request<UpdateInstall>('updates/install', 'POST', { release_id }),
  updateDevice: (values: DeviceUpdate) => request<{ ok: true; devices: Device[] }>('devices', 'POST', values),
  luciSession: () => request<LuciSession>('luci-session', 'POST', {}),
  vpn: () => request<VpnState>('vpn'),
  updateVpn: (patch: { enabled?: boolean; country?: string }) => request<VpnState>('vpn', 'POST', patch),
  pair: () => request<Pairing>('pair', 'POST', {}),
  unpair: () => request<VpnState>('unpair', 'POST', {}),
  addBypass: (domain: string) => request<VpnState>('bypass', 'POST', { domain }),
  removeBypass: (domain: string) => request<VpnState>('bypass', 'DELETE', { domain }),
  wifi: (values: WifiUpdate) => request<{ ok: boolean }>('wifi', 'POST', values),
  ensureWifi: () => request<{ ok: boolean }>('wifi/ensure', 'POST', {}),
  wan: (values: { mode: 'dhcp' | 'pppoe'; username?: string; password?: string }) => request<{ ok: boolean }>('wan', 'POST', values),
};

/** Normalize an exact DNS name; URLs, IP literals, wildcard and paths are not accepted. */
export function normalizeDomain(input: string): string | null {
  const raw = input.trim().toLowerCase().replace(/\.$/, '');
  if (!raw || raw.length > 253 || /[\s/:@?#*\\]/.test(raw)) return null;
  let domain: string;
  try { domain = new URL(`http://${raw}`).hostname; } catch { return null; }
  if (/^\d+(?:\.\d+){3}$/.test(domain) || !domain.includes('.') || domain.length > 253) return null;
  if (!domain.split('.').every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))) return null;
  if (/^\d+$/.test(domain.split('.').at(-1)!)) return null;
  return domain;
}

const demoStatus: RouterStatus = {
  router: { model: 'Xiaomi Router AX3000T · RD23', firmware: 'TeaVPN 0.1.0', uptime: 138420, wanIp: '192.0.2.14', online: true, traffic: { downloadMbps: 24.8, uploadMbps: 3.2, sampleSeconds: 60, windowSeconds: 60, available: true } },
  wifi: { ssid2g: 'tea_2.4', ssid5g: 'tea_5', ssidVpn5g: 'teavpn_5', splitConfigured: true, security2g: 'protected', security5g: 'protected', securityVpn5g: 'protected', hasPassword2g: true, hasPassword5g: true, hasPasswordVpn5g: true },
  devices: [
    { name: 'MacBook Pro', ip: '192.168.32.142', ips: ['192.168.32.142', 'fe80::1234'], mac: '02:00:00:00:00:01', connection: 'Wi-Fi · VPN', isCurrent: true, online: true },
    { name: 'iPhone', ip: '192.168.1.164', mac: '02:00:00:00:00:02', connection: 'Wi-Fi 5 ГГц' },
    { name: 'Телевизор', ip: '192.168.1.168', mac: '02:00:00:00:00:03', connection: 'Ethernet' },
  ],
};
let demoVpn: VpnState = {
  enabled: false, connected: false, selectedCountry: 'nl', countries: [
    { id: 'nl', name: 'Нидерланды', flag: '🇳🇱' }, { id: 'de', name: 'Германия', flag: '🇩🇪' }, { id: 'fi', name: 'Финляндия', flag: '🇫🇮' },
  ],
  subscription: { status: 'annual', expiresAt: '2027-11-05T00:00:00Z' },
  pairing: { paired: true }, bypassDomains: ['gosuslugi.ru', 'sberbank.ru'],
};
let demoUpdates: RouterUpdates = { policy: { mode: 'automatic', channel: 'stable', window_start: 3, window_end: 5 },
  status: { state: 'healthy', release_id: 'runtime-demo-01', installed_sequence: 1 }, enrolled: true, updaterAvailable: true };
let demoLanVpn = false;
async function demoRequest(path: string, method: string, body?: unknown): Promise<unknown> {
  await new Promise(resolve => window.setTimeout(resolve, 250));
  const value = body as Record<string, unknown> | undefined;
  if (path === 'bootstrap' || path === 'login' || path === 'setup') return { authenticated: true, setupRequired: false };
  if (path === 'logout') return { authenticated: false, setupRequired: false };
  if (path === 'status') return structuredClone(demoStatus);
  if (path === 'lan') {
    if (method === 'POST' && typeof value?.vpn === 'boolean') demoLanVpn = value.vpn;
    return { networks: { split_configured: true, ssid_2g: demoStatus.wifi.ssid2g, ssid_5g: demoStatus.wifi.ssid5g, ssid_vpn: demoStatus.wifi.ssidVpn5g, lan_vpn: demoLanVpn } };
  }
  if (path === 'updates') {
    if (method === 'POST' && value) demoUpdates = { ...demoUpdates, policy: value as unknown as UpdatePolicy };
    return structuredClone(demoUpdates);
  }
  if (path === 'updates/install') {
    if (!demoUpdates.offer || demoUpdates.offer.release_id !== value?.release_id) return { ok: true, scheduled: false, reason: 'no_offer' };
    demoUpdates = { ...demoUpdates, status: { state: 'downloading', release_id: demoUpdates.offer.release_id } };
    return { ok: true, scheduled: true, release_id: value.release_id };
  }
  if (path === 'devices' && value) {
    demoStatus.devices = demoStatus.devices.map(device => device.mac === value.mac ? { ...device, name: String(value.name), internetBlocked: value.internetBlocked === true, allowedWifi: value.allowedWifi as DeviceWifi[] } : device);
    return { ok: true, devices: structuredClone(demoStatus.devices) };
  }
  if (path === 'luci-session') return { authenticated: true, url: '/cgi-bin/luci/admin/status/overview' };
  if (path === 'vpn' && method === 'POST') demoVpn = { ...demoVpn, ...(typeof value?.enabled === 'boolean' ? { enabled: value.enabled, connected: value.enabled } : {}), ...(typeof value?.country === 'string' ? { selectedCountry: value.country } : {}) };
  if (path === 'pair') { demoVpn = { ...demoVpn, pairing: { paired: false, userCode: 'TEA-4821', verificationUri: 'https://vpntea.store/router/activate', expiresAt: new Date(Date.now() + 600_000).toISOString() } }; return demoVpn.pairing; }
  if (path === 'unpair') demoVpn = { ...demoVpn, enabled: false, connected: false, pairing: { paired: false }, subscription: { status: 'unpaid' }, countries: [], selectedCountry: null };
  if (path === 'bypass') {
    const domain = String(value?.domain);
    demoVpn = { ...demoVpn, bypassDomains: method === 'DELETE' ? demoVpn.bypassDomains.filter(item => item !== domain) : [...demoVpn.bypassDomains, domain] };
  }
  if (path === 'wifi' && value) {
    for (const suffix of ['2g', '5g', 'Vpn5g'] as const) {
      const ssidKey = `ssid${suffix}` as const, securityKey = `security${suffix}` as const;
      if (typeof value[ssidKey] === 'string') demoStatus.wifi[ssidKey] = String(value[ssidKey]);
      if (value[securityKey] === 'open' || value[securityKey] === 'protected') demoStatus.wifi[securityKey] = value[securityKey];
      if (value[securityKey] === 'open') demoStatus.wifi[`hasPassword${suffix}`] = false;
      else if (typeof value[`password${suffix}`] === 'string') demoStatus.wifi[`hasPassword${suffix}`] = true;
    }
  }
  if (path === 'wifi' || path === 'wifi/ensure' || path === 'wan') return { ok: true };
  return structuredClone(demoVpn);
}
