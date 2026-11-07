import { SUPPORT_HOURS_RANGE } from "@/config/support";

export type HoursOverride = "online" | "offline" | "auto";

const KEY = "vpnbrand:support-hours-override";
export const HOURS_OVERRIDE_EVENT = "vpnbrand:support-hours-override";

export const moscowHour = (now: Date = new Date()): number => {
  const h = new Intl.DateTimeFormat("ru-RU", { timeZone: SUPPORT_HOURS_RANGE.timeZone, hour: "numeric", hourCycle: "h23" }).format(now);
  return Number(h) % 24;
};

export const readHoursOverride = (): HoursOverride => {
  try {
    const v = localStorage.getItem(KEY);
    return v === "online" || v === "offline" ? v : "auto";
  } catch {
    return "auto";
  }
};

export const writeHoursOverride = (v: HoursOverride): void => {
  localStorage.setItem(KEY, v);
  window.dispatchEvent(new Event(HOURS_OVERRIDE_EVENT));
};

// Демо-переопределение учитывается только если передано (или прочитано в демо-режиме)
export const isSupportOnline = (now: Date = new Date(), override: HoursOverride = readHoursOverride()): boolean => {
  if (override === "online") return true;
  if (override === "offline") return false;
  const h = moscowHour(now);
  return h >= SUPPORT_HOURS_RANGE.start && h < SUPPORT_HOURS_RANGE.end;
};
