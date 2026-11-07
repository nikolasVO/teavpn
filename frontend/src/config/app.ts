export type DataProviderKind = "mock" | "api";

// mock — по умолчанию демо-данные; api — демо-режим выключен по умолчанию и используется ApiProvider
export const DATA_PROVIDER: DataProviderKind =
  process.env.REACT_APP_DATA_PROVIDER === "api" ? "api" : "mock";

export const API_BASE_URL: string = process.env.REACT_APP_VPN_API_URL || "";

export const DEMO_MODE_DEFAULT = DATA_PROVIDER === "mock";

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
