import type { Subscription } from "@/types";

export type EffectiveStatus = Subscription["status"];

// Истёкшая по дате подписка считается expired, даже если данные говорят active/expiring
export const getEffectiveStatus = (s: Subscription): EffectiveStatus =>
  (s.status === "active" || s.status === "expiring") && s.expiresAt && new Date(s.expiresAt).getTime() <= Date.now() ? "expired" : s.status;

export const isExpiredSub = (s: Subscription): boolean => getEffectiveStatus(s) === "expired";

export const canConnect = (s: Subscription): boolean => {
  const st = getEffectiveStatus(s);
  return st === "active" || st === "expiring";
};
