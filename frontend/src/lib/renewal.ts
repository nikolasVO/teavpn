import { STORAGE_KEYS, renewalReminderDays } from "@/config/app";
import { getTariffById } from "@/config/pricing";
import { daysLeft } from "@/lib/utils";
import { isExpiredSub } from "@/lib/subscription";
import type { StandardPeriod, Subscription } from "@/types";

export type ReminderKind = "expiring" | "expired";

export interface RenewalReminder {
  sub: Subscription;
  kind: ReminderKind;
  days: number;
  others: number;
}

const time = (s: Subscription): number => new Date(s.expiresAt as string).getTime();
const isExpired = isExpiredSub;

export function getRenewalReminder(subs: Subscription[], days = renewalReminderDays): RenewalReminder | null {
  const dated = subs.filter((s) => s.expiresAt && s.status !== "pending");
  const expiring = dated.filter((s) => !isExpired(s) && !s.autoRenew && daysLeft(s.expiresAt) <= days).sort((a, b) => time(a) - time(b));
  const expired = dated.filter(isExpired).sort((a, b) => time(b) - time(a));
  const all = [...expiring, ...expired];
  if (!all.length) return null;
  const sub = all[0];
  return { sub, kind: isExpired(sub) ? "expired" : "expiring", days: daysLeft(sub.expiresAt), others: all.length - 1 };
}

export const renewalPeriod = (s: Subscription): StandardPeriod => {
  const p = getTariffById(s.tariffId)?.periodMonths;
  return p === 3 || p === 12 ? p : 1;
};

export const pluralRu = (n: number, forms: [string, string, string]): string => {
  const m10 = n % 10;
  const m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return forms[0];
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return forms[1];
  return forms[2];
};

const today = (): string => new Date().toLocaleDateString("sv-SE");
// Дата окончания с точностью до дня: демо-данные пересчитывают время при каждой загрузке
const fingerprint = (s: Subscription): string => `${s.id}|${s.status}|${s.expiresAt?.slice(0, 10) ?? ""}`;

// Скрыто до смены состояния подписки или до следующего дня
export const isReminderDismissed = (s: Subscription): boolean => {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEYS.renewalDismissed) ?? "null") as { fp: string; day: string } | null;
    return saved?.fp === fingerprint(s) && saved.day === today();
  } catch {
    return false;
  }
};

export const dismissReminder = (s: Subscription): void => {
  localStorage.setItem(STORAGE_KEYS.renewalDismissed, JSON.stringify({ fp: fingerprint(s), day: today() }));
};
