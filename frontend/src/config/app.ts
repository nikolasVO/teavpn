export type DataProviderKind = "mock" | "api";

// A real account is always the default. Preview must be explicitly requested.
export const DATA_PROVIDER: DataProviderKind =
  process.env.REACT_APP_DATA_PROVIDER === "mock" ? "mock" : "api";

export const API_BASE_URL: string = process.env.REACT_APP_VPN_API_URL || "";

export const DEMO_MODE_DEFAULT = DATA_PROVIDER === "mock" ||
  (typeof window !== "undefined" && new URLSearchParams(window.location.search).get("preview") === "1");

export const STORAGE_KEYS = {
  theme: "vpnbrand:theme",
  demoMode: "vpnbrand:demo-mode",
  session: "vpnbrand:session",
  renewalDismissed: "vpnbrand:renewal-dismissed",
  supportPreview: "vpnbrand:support-preview",
  tgSplash: "vpnbrand:tg-splash-shown",
} as const;

// За сколько дней до окончания показывать напоминание о продлении
export const renewalReminderDays = 7;

// Демо-подписка в макете телефона на главной
export const HERO_DEMO = { tariffId: "standard-3m", daysLeft: 62 } as const;

export const BUILD_RUNTIME_MODE = DATA_PROVIDER === "api" && !API_BASE_URL
  ? "teavpn-runtime:api:same-origin:v1"
  : "teavpn-runtime:explicit-preview-or-external:v1";
