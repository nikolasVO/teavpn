import type { Tariff, TariffCategory } from "@/types";

// Presentation only: backend identifiers retain their meaning.
export const subscriptionPresentation = {
  standard: { name: "MAX", speed: 350, code: "01", description: "Работа, фильмы и повседневная жизнь. Один доступ для ваших устройств." },
  vip: { name: "ULTRA", speed: 1000, code: "02", description: "Для тех, кому нужна максимальная доступная скорость подключения." },
} as const;

export const subscriptionName = (category: TariffCategory): "MAX" | "ULTRA" => subscriptionPresentation[category].name;
export const SUBSCRIPTION_DURATIONS = [1, 3, 6, 12] as const;
export type SubscriptionDuration = (typeof SUBSCRIPTION_DURATIONS)[number];

export function isCatalogTariff(tariff: Tariff): boolean {
  return Number.isFinite(tariff.price) && tariff.price >= 0
    && Number.isInteger(tariff.periodMonths) && tariff.periodMonths > 0;
}

// A selected duration must resolve to exactly that duration. In particular, a
// missing six-month offer must never silently purchase a one-month offer.
export function getSubscriptionOffer(tariffs: readonly Tariff[], category: TariffCategory, period: SubscriptionDuration) {
  const available = tariffs.filter((tariff) => isCatalogTariff(tariff) && tariff.available !== false);
  const tariff = available.find((item) => item.category === category && item.periodMonths === period);
  const currency = tariff?.currency ?? "RUB";
  const monthly = available.find((item) => item.category === category && item.periodMonths === 1
    && (item.currency ?? "RUB") === currency && item.devicesLimit === tariff?.devicesLimit);
  const saving = tariff && monthly && !tariff.priceIsFrom && !monthly.priceIsFrom
    ? Math.max(0, monthly.price * period - tariff.price) : 0;
  return { tariff, currency, monthlyPrice: tariff ? tariff.price / period : null, saving };
}

export function formatCatalogMoney(value: number, currency = "RUB"): string {
  try {
    return new Intl.NumberFormat("ru-RU", { style: "currency", currency, maximumFractionDigits: 2 }).format(value);
  } catch {
    return `${new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(value)} ${currency}`;
  }
}
