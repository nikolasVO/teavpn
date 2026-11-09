export interface Bootstrap { authenticated: boolean; setupRequired: boolean; csrfToken?: string }
export type WifiSecurity = 'open' | 'protected';
export interface WifiUpdate { ssid2g: string; ssid5g: string; security?: WifiSecurity; password?: string }
export interface RouterStatus {
  router: { model: string; firmware: string; uptime: number; wanIp: string | null; online: boolean };
  wifi: { ssid2g: string; ssid5g: string; security2g?: WifiSecurity; security5g?: WifiSecurity; hasPassword2g?: boolean; hasPassword5g?: boolean };
  devices: { name: string; ip: string; mac: string; connection: string }[];
}
export interface Country { id: string; name: string; flag?: string }
export interface VpnState {
  enabled: boolean;
  connected: boolean;
  error?: string | null;
  selectedCountry: string | null;
  countries: Country[];
  subscription: { status: 'lifetime' | 'annual' | 'unpaid' | 'active' | 'unknown'; label?: string; expiresAt?: string | null; paymentUrl?: string };
  pairing: Pairing;
  bypassDomains: string[];
}
export interface Pairing { paired: boolean; code?: string | null; userCode?: string | null; verificationUri?: string; verificationUriComplete?: string; expiresAt?: string | null; interval?: number }
export interface LuciSession { authenticated: true; url: '/cgi-bin/luci/admin/status/overview' }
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
    && ['security2g', 'security5g'].every(key => value[key] === undefined || value[key] === 'open' || value[key] === 'protected')
    && ['hasPassword2g', 'hasPassword5g'].every(key => value[key] === undefined || typeof value[key] === 'boolean');
}
function validResponse(path: string, value: Record<string, unknown>): boolean {
  if (path === 'luci-session') return value.authenticated === true && value.url === '/cgi-bin/luci/admin/status/overview';
  if (['bootstrap', 'login', 'setup', 'logout'].includes(path)) return typeof value.authenticated === 'boolean' && typeof value.setupRequired === 'boolean';
  if (path === 'pair') return validPairing(value);
  if (path === 'wifi' || path === 'wan') return value.ok === true;
  if (path === 'status') return object(value.router) && text(value.router.model) && text(value.router.firmware)
    && typeof value.router.uptime === 'number' && Number.isFinite(value.router.uptime) && value.router.uptime >= 0
    && (value.router.wanIp == null || text(value.router.wanIp)) && typeof value.router.online === 'boolean'
    && validWifi(value.wifi)
    && Array.isArray(value.devices) && value.devices.length <= 4096
    && value.devices.every(item => object(item) && ['name', 'ip', 'mac', 'connection'].every(key => text(item[key])));
  return typeof value.enabled === 'boolean' && typeof value.connected === 'boolean'
    && (value.error == null || text(value.error)) && (value.selectedCountry == null || text(value.selectedCountry))
    && Array.isArray(value.countries) && value.countries.length <= 300
    && value.countries.every(item => object(item) && text(item.id) && text(item.name) && (item.flag == null || text(item.flag, 32)))
    && object(value.subscription) && ['lifetime', 'annual', 'unpaid', 'active', 'unknown'].includes(String(value.subscription.status))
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
  luciSession: () => request<LuciSession>('luci-session', 'POST', {}),
  vpn: () => request<VpnState>('vpn'),
  updateVpn: (patch: { enabled?: boolean; country?: string }) => request<VpnState>('vpn', 'POST', patch),
  pair: () => request<Pairing>('pair', 'POST', {}),
  unpair: () => request<VpnState>('unpair', 'POST', {}),
  addBypass: (domain: string) => request<VpnState>('bypass', 'POST', { domain }),
  removeBypass: (domain: string) => request<VpnState>('bypass', 'DELETE', { domain }),
  wifi: (values: WifiUpdate) => request<{ ok: boolean }>('wifi', 'POST', values),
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
  router: { model: 'Xiaomi Router AX3000T · RD23', firmware: 'TeaVPN 0.1.0', uptime: 138420, wanIp: '192.0.2.14', online: true },
  wifi: { ssid2g: 'Xiaomi_TeaVPN', ssid5g: 'Xiaomi_TeaVPN_5G', security2g: 'protected', security5g: 'protected', hasPassword2g: true, hasPassword5g: true },
  devices: [
    { name: 'MacBook Pro', ip: '192.168.1.142', mac: '02:00:00:00:00:01', connection: 'Wi-Fi 5 ГГц' },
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
async function demoRequest(path: string, method: string, body?: unknown): Promise<unknown> {
  await new Promise(resolve => window.setTimeout(resolve, 250));
  const value = body as Record<string, unknown> | undefined;
  if (path === 'bootstrap' || path === 'login' || path === 'setup') return { authenticated: true, setupRequired: false };
  if (path === 'logout') return { authenticated: false, setupRequired: false };
  if (path === 'status') return structuredClone(demoStatus);
  if (path === 'luci-session') return { authenticated: true, url: '/cgi-bin/luci/admin/status/overview' };
  if (path === 'vpn' && method === 'POST') demoVpn = { ...demoVpn, ...(typeof value?.enabled === 'boolean' ? { enabled: value.enabled, connected: value.enabled } : {}), ...(typeof value?.country === 'string' ? { selectedCountry: value.country } : {}) };
  if (path === 'pair') { demoVpn = { ...demoVpn, pairing: { paired: false, userCode: 'TEA-4821', verificationUri: 'https://vpntea.store/router/activate', expiresAt: new Date(Date.now() + 600_000).toISOString() } }; return demoVpn.pairing; }
  if (path === 'unpair') demoVpn = { ...demoVpn, enabled: false, connected: false, pairing: { paired: false }, subscription: { status: 'unpaid' }, countries: [], selectedCountry: null };
  if (path === 'bypass') {
    const domain = String(value?.domain);
    demoVpn = { ...demoVpn, bypassDomains: method === 'DELETE' ? demoVpn.bypassDomains.filter(item => item !== domain) : [...demoVpn.bypassDomains, domain] };
  }
  if (path === 'wifi' || path === 'wan') return { ok: true };
  return structuredClone(demoVpn);
}
