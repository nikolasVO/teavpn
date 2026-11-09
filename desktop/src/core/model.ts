/** Offline UI model shared by the desktop renderer and deterministic tests.
 * No network calls, credentials, system VPN configuration or real entitlement.
 */
export type Theme = 'dark' | 'light' | 'system';
export type Language = 'ru' | 'en' | 'system';
export type Access = 'active' | 'expired' | 'none';
export type Scenario = 'normal' | 'error' | 'offline';
export type Phase = 'disconnected' | 'connecting' | 'demoActive' | 'error' | 'offline';
export type Tab = 'home' | 'router' | 'settings';
export type Route = Tab | 'servers' | 'subscription' | 'profile' | 'help' | 'welcome' | 'login' | 'register' | 'forgot' | 'devices' |
  'appearance' | 'language' | 'vpn' | 'notifications' | 'about' | 'demo' | 'permission' | 'activated';
export interface Server {
  readonly id: string;
  readonly countryRu: string;
  readonly countryEn: string;
  readonly cityRu: string;
  readonly cityEn: string;
  readonly flag: string;
}
export const SERVERS: readonly Server[] = Object.freeze([
  { id: 'nl', countryRu: 'Нидерланды', countryEn: 'Netherlands', cityRu: 'Амстердам', cityEn: 'Amsterdam', flag: 'flag_nl' },
  { id: 'de', countryRu: 'Германия', countryEn: 'Germany', cityRu: 'Франкфурт', cityEn: 'Frankfurt', flag: 'flag_de' },
  { id: 'fi', countryRu: 'Финляндия', countryEn: 'Finland', cityRu: 'Хельсинки', cityEn: 'Helsinki', flag: 'flag_fi' },
  { id: 'pl', countryRu: 'Польша', countryEn: 'Poland', cityRu: 'Варшава', cityEn: 'Warsaw', flag: 'flag_pl' },
  { id: 'fr', countryRu: 'Франция', countryEn: 'France', cityRu: 'Париж', cityEn: 'Paris', flag: 'flag_fr' },
].map(server => Object.freeze(server)));
export interface Settings {
  readonly theme: Theme;
  readonly language: Language;
  readonly autoConnect: boolean;
  readonly reconnect: boolean;
  readonly notifyExpiry: boolean;
  readonly notifyErrors: boolean;
  readonly notifyStatus: boolean;
  readonly autoServer: boolean;
  readonly selectedServerId: string;
}
export const DEFAULT_SETTINGS: Readonly<Settings> = Object.freeze({
  theme: 'dark', language: 'ru', autoConnect: false, reconnect: true,
  notifyExpiry: true, notifyErrors: true, notifyStatus: false, autoServer: true, selectedServerId: 'nl',
});
export interface Connection {
  readonly phase: Phase;
  readonly serverId: string | null;
  readonly startedAt: number | null;
}
export interface Snapshot {
  readonly inDemo: boolean;
  readonly route: Route;
  /** Back destinations, excluding the current route. Tab switches clear this stack. */
  readonly history: readonly Route[];
  readonly activeTab: Tab;
  readonly settings: Readonly<Settings>;
  readonly connection: Readonly<Connection>;
  readonly access: Access;
  readonly scenario: Scenario;
  readonly devicesRemoved: boolean;
  readonly consentAccepted: boolean;
  readonly exampleExpiry: number;
  /** Non-fatal: changes remain usable in memory if local storage is unavailable. */
  readonly storageError: boolean;
}
export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}
export interface StoreOptions {
  now?: () => number;
  connectionDelayMs?: number;
}
export const STORAGE_KEY = 'tea.desktop.offline.v1';
const DAY = 24 * 60 * 60 * 1000;
const TABS: readonly Tab[] = ['home', 'router', 'settings'];
const isTab = (route: Route): route is Tab => (TABS as readonly Route[]).includes(route);
const parentTab = (route: Route): Tab => ['home', 'servers', 'permission', 'activated'].includes(route) ? 'home' : route === 'router' ? 'router' : 'settings';
const AUTH: readonly Route[] = ['welcome', 'login', 'register', 'forgot'];
const ROUTES: readonly Route[] = [...TABS, ...AUTH, 'servers', 'subscription', 'profile', 'help', 'devices', 'appearance', 'language', 'vpn', 'notifications', 'about', 'demo', 'permission', 'activated'];
const disconnected = (): Connection => ({ phase: 'disconnected', serverId: null, startedAt: null });
const object = (value: unknown): Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
const member = <T extends string>(value: unknown, allowed: readonly T[], fallback: T): T =>
  typeof value === 'string' && allowed.includes(value as T) ? value as T : fallback;
const boolean = (value: unknown, fallback: boolean): boolean => typeof value === 'boolean' ? value : fallback;
function normalizedSettings(input: unknown, fallback: Settings = DEFAULT_SETTINGS): Settings {
  const value = object(input);
  return {
    theme: member(value.theme, ['dark', 'light', 'system'], fallback.theme),
    language: member(value.language, ['ru', 'en', 'system'], fallback.language),
    autoConnect: boolean(value.autoConnect, fallback.autoConnect),
    reconnect: boolean(value.reconnect, fallback.reconnect),
    notifyExpiry: boolean(value.notifyExpiry, fallback.notifyExpiry),
    notifyErrors: boolean(value.notifyErrors, fallback.notifyErrors),
    notifyStatus: boolean(value.notifyStatus, fallback.notifyStatus),
    autoServer: boolean(value.autoServer, fallback.autoServer),
    selectedServerId: SERVERS.some(server => server.id === value.selectedServerId) ? value.selectedServerId as string : fallback.selectedServerId,
  };
}
function immutable(snapshot: Snapshot): Snapshot {
  return Object.freeze({ ...snapshot, settings: Object.freeze({ ...snapshot.settings }),
    connection: Object.freeze({ ...snapshot.connection }), history: Object.freeze([...snapshot.history]) });
}
export function resolveLanguage(language: Language, systemLanguage = 'en'): 'ru' | 'en' {
  return language === 'system' ? (systemLanguage.toLowerCase().startsWith('ru') ? 'ru' : 'en') : language;
}
export function validateEmail(value: string): boolean {
  const clean = value.trim();
  return clean.length <= 254 && /^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?)+$/i.test(clean);
}
export function validateAuth(email: string, password: string, confirmation?: string): 'email' | 'password' | 'passwordMismatch' | null {
  if (!validateEmail(email)) return 'email';
  if (password.length < 8 || password.length > 128) return 'password';
  if (confirmation !== undefined && password !== confirmation) return 'passwordMismatch';
  return null;
}
export function formatDuration(seconds: number): string {
  const value = Number.isFinite(seconds) ? Math.min(359_999, Math.max(0, Math.floor(seconds))) : 0;
  return [Math.floor(value / 3600), Math.floor(value / 60) % 60, value % 60].map(n => String(n).padStart(2, '0')).join(':');
}
export function selectedServer(state: Snapshot): Server {
  return SERVERS.find(server => server.id === (state.settings.autoServer ? 'nl' : state.settings.selectedServerId)) ?? SERVERS[0]!;
}
export function createAppStore(storage: StorageLike, options: StoreOptions = {}) {
  const now = options.now ?? Date.now;
  const delay = Number.isFinite(options.connectionDelayMs) ? Math.max(0, options.connectionDelayMs!) : 1200;
  let storageError = false;
  let saved: Record<string, unknown> = {};
  try {
    const raw = storage.getItem(STORAGE_KEY);
    if (raw) {
      try { saved = object(JSON.parse(raw)); } catch { /* Malformed data is replaced with defaults. */ }
    }
  } catch { storageError = true; }
  if (saved.version !== 1) saved = {};
  const storedDemo = object(saved.demo);
  const freshExpiry = () => now() + 30 * DAY;
  let state = immutable({
    inDemo: false, route: 'welcome', history: [], activeTab: 'home', settings: normalizedSettings(saved.settings),
    connection: disconnected(), access: member(storedDemo.access, ['active', 'expired', 'none'], 'active'),
    scenario: 'normal', devicesRemoved: boolean(storedDemo.devicesRemoved, false),
    consentAccepted: boolean(storedDemo.consentAccepted, false),
    exampleExpiry: typeof storedDemo.exampleExpiry === 'number' && storedDemo.exampleExpiry > 0 && storedDemo.exampleExpiry <= 8.64e15
      ? storedDemo.exampleExpiry : freshExpiry(), storageError,
  });
  const listeners = new Set<() => void>();
  let pending: ReturnType<typeof setTimeout> | null = null;
  let revision = 0;
  let disposed = false;
  function save(): void {
    try {
      storage.setItem(STORAGE_KEY, JSON.stringify({ version: 1, settings: state.settings, demo: {
        access: state.access, devicesRemoved: state.devicesRemoved, consentAccepted: state.consentAccepted,
        exampleExpiry: state.exampleExpiry,
      } }));
      if (state.storageError) state = immutable({ ...state, storageError: false });
    } catch { if (!state.storageError) state = immutable({ ...state, storageError: true }); }
  }
  function update(patch: Partial<Snapshot>, persist = false): void {
    if (disposed) return;
    state = immutable({ ...state, ...patch });
    if (persist) save();
    listeners.forEach(listener => listener());
  }
  function cancel(): void {
    revision += 1;
    if (pending !== null) clearTimeout(pending);
    pending = null;
  }
  function disconnect(): void {
    if (disposed) return;
    cancel();
    update({ connection: disconnected() });
  }
  function navigate(route: Route): void {
    if (disposed || !ROUTES.includes(route) || route === state.route) return;
    if (!state.inDemo && !AUTH.includes(route)) return;
    if (state.inDemo && AUTH.includes(route)) return;
    if (isTab(route)) {
      update({ route, activeTab: route, history: [] });
      return;
    }
    if (route === 'welcome') { update({ route, history: [] }); return; }
    if (route === 'login' || route === 'register') {
      update({ route, history: ['welcome'] });
      return;
    }
    const activeTab = state.inDemo ? parentTab(route) : state.activeTab;
    update({ route, activeTab, history: activeTab !== state.activeTab ? [activeTab] : [...state.history, state.route] });
  }
  function begin(): void {
    if (disposed || !state.inDemo || state.access !== 'active' || !state.consentAccepted) return;
    cancel();
    const serverId = selectedServer(state).id;
    if (state.scenario === 'offline') {
      update({ connection: { phase: 'offline', serverId, startedAt: null } });
      return;
    }
    const ticket = revision;
    const scenario = state.scenario;
    update({ connection: { phase: 'connecting', serverId, startedAt: null } });
    pending = setTimeout(() => {
      if (disposed || revision !== ticket || !state.inDemo || state.access !== 'active') return;
      pending = null;
      update({ connection: { phase: scenario === 'error' ? 'error' : 'demoActive', serverId,
        startedAt: scenario === 'error' ? null : now() } });
    }, delay);
  }
  function requestConnection(): void {
    if (disposed || !state.inDemo) return;
    if (state.connection.phase === 'connecting' || state.connection.phase === 'demoActive') { disconnect(); return; }
    if (state.access !== 'active') { navigate('subscription'); return; }
    if (!state.consentAccepted) { navigate('permission'); return; }
    begin();
  }
  save(); // Persist the initial example expiry once, not a rolling 30-day period.
  return {
    getSnapshot: (): Snapshot => state,
    subscribe(listener: () => void): () => void {
      if (disposed) return () => {};
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    enterDemo(): void {
      if (disposed || state.inDemo) return;
      update({ inDemo: true, route: 'home', history: [], activeTab: 'home' });
      if (state.settings.autoConnect) requestConnection();
    },
    logout(): void {
      if (disposed) return;
      cancel();
      update({ inDemo: false, route: 'welcome', history: [], activeTab: 'home', connection: disconnected(),
        access: 'active', scenario: 'normal', devicesRemoved: false, consentAccepted: false, exampleExpiry: freshExpiry() }, true);
    },
    navigate,
    back(): void {
      if (disposed || state.history.length === 0) return;
      const route = state.history[state.history.length - 1]!;
      update({ route, history: state.history.slice(0, -1), ...(isTab(route) ? { activeTab: route } : {}) });
    },
    selectServer(id: string | null): void {
      if (disposed || (id !== null && !SERVERS.some(server => server.id === id))) return;
      cancel();
      update({ settings: { ...state.settings, autoServer: id === null, selectedServerId: id ?? 'nl' },
        connection: disconnected() }, true);
      if (state.inDemo) navigate('home');
    },
    requestConnection,
    acceptExplanation(): void {
      if (disposed || !state.inDemo) return;
      update({ consentAccepted: true }, true);
      navigate('home');
      if (state.access !== 'active') { navigate('subscription'); return; }
      begin();
    },
    disconnect,
    setAccess(access: Access): void {
      if (disposed || !['active', 'expired', 'none'].includes(access)) return;
      cancel();
      update({ access, connection: disconnected() }, true);
    },
    setScenario(scenario: Scenario): void {
      if (disposed || !['normal', 'error', 'offline'].includes(scenario)) return;
      cancel();
      update({ scenario, connection: disconnected() });
    },
    updateSettings(patch: Partial<Settings>): void {
      if (disposed) return;
      const settings = normalizedSettings({ ...state.settings, ...patch }, state.settings);
      const serverChanged = settings.autoServer !== state.settings.autoServer || settings.selectedServerId !== state.settings.selectedServerId;
      if (serverChanged) cancel();
      update({ settings, ...(serverChanged ? { connection: disconnected() } : {}) }, true);
    },
    resetSettings(): void {
      if (disposed) return;
      cancel();
      update({ settings: DEFAULT_SETTINGS, connection: disconnected() }, true);
    },
    removeOtherDevices(): void {
      if (disposed) return;
      update({ devicesRemoved: true }, true);
    },
    dispose(): void {
      cancel();
      disposed = true;
      listeners.clear();
    },
  };
}
export type AppStore = ReturnType<typeof createAppStore>;
