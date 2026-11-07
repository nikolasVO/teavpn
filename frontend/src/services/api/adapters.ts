import type { Order, Payment, Subscription, Tariff, User } from "@/types";
import { ApiError } from "../errors";
import type { BackendAccount, BackendCertificate, BackendOrder, BackendPlan, BackendUser } from "./contracts";

export const categoryFor = (name: string): Tariff["category"] => /vip|ultra/i.test(name) ? "vip" : "standard";
export const displayPlanName = (name: string) => name.replace(/TEA\s*PLUS/gi, "MAX").replace(/\bVIP\b/gi, "ULTRA");
export const monthsForDays = (days: number): number => ({ 28: 1, 29: 1, 30: 1, 31: 1, 90: 3, 91: 3, 180: 6, 182: 6, 183: 6, 365: 12, 366: 12 }[days] ?? 0);

export function mapUser(row: BackendUser): User {
  if (!row?.id) throw new ApiError("В ответе сервера отсутствует аккаунт", 502);
  return { id: row.id, name: row.name || row.first_name || row.username || row.email || "TeaVPN", email: row.email || undefined,
    telegramUsername: row.username || undefined, createdAt: row.created_at || "", isDemo: false };
}

export function mapPlan(row: BackendPlan): Tariff {
  if (!row.id || !Number.isFinite(row.price) || row.price < 0 || !/^(RUB|USD|KZT)$/.test(row.currency)) throw new ApiError("Стоимость тарифа не подтверждена сервером", 502);
  const category = categoryFor([row.category, row.tier, row.name].join(" "));
  const periodMonths = monthsForDays(row.duration_days);
  return { id: row.id, backendPlanId: row.id, name: category === "vip" ? "ULTRA" : "MAX", category, periodMonths,
    durationDays: row.duration_days, price: row.price, currency: row.currency, available: row.active !== false && periodMonths > 0,
    devicesLimit: row.devices_included, recommended: row.popular, description: displayPlanName(row.name), features: (row.features || []).map(displayPlanName) };
}

export function mapSubscriptions(account: BackendAccount, certificates: BackendCertificate[] = []): Subscription[] {
  return account.profiles.map((row) => {
    const active = row.status === "active";
    const certificate = certificates.find((item) => item.id === row.id);
    const expires = row.expires_at ? Date.parse(row.expires_at) : null;
    return { id: row.id, tariffId: certificate?.plan_id || "", tariffName: displayPlanName(account.subscription.plan_name), category: categoryFor(account.subscription.plan_name),
      status: active ? expires && expires > Date.now() && expires - Date.now() < 7 * 86400000 ? "expiring" : "active" : row.status === "expired" ? "expired" : "pending",
      startedAt: certificate?.issued_at || null, expiresAt: row.expires_at, devicesLimit: account.subscription.device_limit,
      devicesUsed: account.devices.length, serversAvailable: account.servers.filter((s) => s.available).length, subscriptionUrl: "", isDemo: false,
      lifetime: account.subscription.lifetime === true && active && !row.expires_at,
      autoRenew: certificate?.auto_renew, canAutoRenew: !!certificate?.plan_id && active,
      ...(certificate ? { renewalSource: "wallet_only" as const } : {}) };
  });
}

export function mapOrder(row: BackendOrder): Order {
  return { id: row.id, kind: "new", tariffId: row.plan_id || "", tariffName: displayPlanName(row.plan_name || "VPN"),
    periodMonths: monthsForDays(row.duration_days || 0), amount: row.amount, currency: row.currency,
    status: /^(paid|delivered)$/.test(row.status) ? "paid" : /^(failed|cancelled|expired)$/.test(row.status) ? row.status === "failed" ? "failed" : "cancelled" : "awaiting_payment",
    createdAt: row.created_at || "", quote: row.quote, serverId: row.server_id,
    paymentMethod: row.payment_method === "sbp" ? "sbp" : undefined };
}

export function mapPayment(row: BackendOrder): Payment {
  const order = mapOrder(row);
  return { id: row.id, orderId: row.id, amount: row.amount, currency: row.currency,
    method: "sbp", methodConfirmed: row.payment_method === "sbp", status: order.status === "paid" ? "success" : order.status === "failed" || order.status === "cancelled" ? "failed" : "pending",
    description: order.tariffName, createdAt: order.createdAt };
}
