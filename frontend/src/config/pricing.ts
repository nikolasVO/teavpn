import type { StandardPeriod, Tariff, VipLocation, VipOption, VipPlan, VipPlanId } from "@/types";

// Все цены демонстрационные и редактируются только здесь
export const CURRENCY_SIGN = "₽";

export const STANDARD_FEATURES = [
  "До 3 устройств одновременно",
  "Все общие серверные локации",
  "Ссылка подписки и QR-код",
  "Управление и продление в Telegram",
  "Поддержка в Telegram",
];

export const STANDARD_TARIFFS: Tariff[] = [
  { id: "standard-1m", category: "standard", name: "TEA PLUS · 1 месяц", periodMonths: 1, price: 450, devicesLimit: 3, description: "Чтобы попробовать сервис", features: STANDARD_FEATURES },
  { id: "standard-3m", category: "standard", name: "TEA PLUS · 3 месяца", periodMonths: 3, price: 1200, recommended: true, devicesLimit: 3, description: "Оптимальный баланс цены и срока", features: STANDARD_FEATURES },
  { id: "standard-12m", category: "standard", name: "TEA PLUS · 12 месяцев", periodMonths: 12, price: 4000, bestValue: true, devicesLimit: 3, description: "Максимальная выгода на год", features: STANDARD_FEATURES },
];

export const VIP_PLANS: VipPlan[] = [
  {
    id: "personal",
    tariffId: "vip-personal",
    name: "VIP тариф",
    priceFrom: 5000,
    devicesLimit: 5,
    description: "Личный сервер с собственным IP",
    features: ["Персональный сервер и собственный IP", "Выбор страны размещения", "До 5 устройств", "Дополнительные опции на выбор", "Чат с поддержкой в кабинете", "Приоритетная поддержка"],
  },
];

export const VIP_PLAN = VIP_PLANS[0];
// Старые ссылки на снятый тариф VIP Family ведут на VIP тариф
export const LEGACY_TARIFF_IDS: Record<string, string> = { "vip-family": "vip-personal" };

export const VIP_TARIFFS: Tariff[] = VIP_PLANS.map((p) => ({
  id: p.tariffId,
  category: "vip",
  name: p.name,
  periodMonths: 1,
  price: p.priceFrom,
  priceIsFrom: true,
  devicesLimit: p.devicesLimit,
  description: p.description,
  features: p.features,
}));

export const ALL_TARIFFS: Tariff[] = [...STANDARD_TARIFFS, ...VIP_TARIFFS];

export const VIP_LOCATIONS: VipLocation[] = [
  { id: "nl", code: "NL", country: "Нидерланды", city: "Амстердам", priceModifier: 0 },
  { id: "de", code: "DE", country: "Германия", city: "Франкфурт", priceModifier: 0 },
  { id: "fi", code: "FI", country: "Финляндия", city: "Хельсинки", priceModifier: 100 },
  { id: "se", code: "SE", country: "Швеция", city: "Стокгольм", priceModifier: 150 },
  { id: "kz", code: "KZ", country: "Казахстан", city: "Алматы", priceModifier: 200 },
  { id: "tr", code: "TR", country: "Турция", city: "Стамбул", priceModifier: 150 },
];

export const STANDARD_LOCATIONS = ["Нидерланды", "Германия", "Финляндия", "Швеция", "Казахстан", "Турция"];

export const VIP_OPTIONS: VipOption[] = [
  { id: "extra-devices", title: "Дополнительные устройства", description: "+3 устройства к лимиту тарифа", priceModifier: 190 },
  { id: "reserve-ip", title: "Резервный IP-адрес", description: "Второй адрес на случай смены основного", priceModifier: 290 },
  { id: "priority-support", title: "Расширенная поддержка", description: "Персональный менеджер в Telegram", priceModifier: 150 },
];

export const formatPrice = (value: number): string =>
  `${new Intl.NumberFormat("ru-RU").format(value)}\u00a0${CURRENCY_SIGN}`;

export const perMonth = (t: Pick<Tariff, "price" | "periodMonths">): number => Math.round(t.price / t.periodMonths);

export const standardByPeriod = (period: StandardPeriod): Tariff =>
  STANDARD_TARIFFS.find((t) => t.periodMonths === period) ?? STANDARD_TARIFFS[0];

export const savingsVsMonthly = (t: Tariff): number => STANDARD_TARIFFS[0].price * t.periodMonths - t.price;

export const getTariffById = (id: string | null | undefined): Tariff | undefined =>
  ALL_TARIFFS.find((t) => t.id === id);

export const getVipPlan = (id: VipPlanId): VipPlan => VIP_PLANS.find((p) => p.id === id) ?? VIP_PLANS[0];

export const vipPlanIdFromTariff = (_tariffId: string): VipPlanId => "personal";

export const orderAmount = (tariff: Tariff, periodMonths: number, vip?: { locationId: string; optionIds: string[] }): number =>
  tariff.category === "vip"
    ? indicativeVipPrice(vipPlanIdFromTariff(tariff.id), vip?.locationId ?? "", vip?.optionIds ?? []) * periodMonths
    : standardByPeriod(periodMonths as StandardPeriod).price;

export const indicativeVipPrice = (planId: VipPlanId, locationId: string, optionIds: string[]): number => {
  const base = getVipPlan(planId).priceFrom;
  const loc = VIP_LOCATIONS.find((l) => l.id === locationId)?.priceModifier ?? 0;
  const opts = VIP_OPTIONS.filter((o) => optionIds.includes(o.id)).reduce((s, o) => s + o.priceModifier, 0);
  return base + loc + opts;
};


// Цены в Telegram Stars (XTR) для покупок внутри Mini App — демонстрационные
export const STARS_PRICES: Record<string, number> = {
  // Демо: курс ≈ 0,758 ⭐ за 1 ₽ (450 → 341 → 340, 1 200 → 909 → 910, 4 000 → 3 030)
  "standard-1m": 340,
  "standard-3m": 910,
  "standard-12m": 3030,
  // Демо: прежний курс ≈ 0,758 ⭐ за 1 ₽ → 5 000 ₽ ≈ 3 788 → 3 800 ⭐
  "vip-personal": 3800,
};

export const formatStars = (value: number): string => `${new Intl.NumberFormat("ru-RU").format(value)}\u00a0⭐`;

export const starsAmount = (tariff: Tariff, periodMonths: number): number =>
  tariff.category === "vip" ? (STARS_PRICES[tariff.id] ?? 0) * periodMonths : STARS_PRICES[standardByPeriod(periodMonths as StandardPeriod).id] ?? 0;

export const BEST_VALUE_TARIFF: Tariff | undefined = STANDARD_TARIFFS.find((t) => t.bestValue);

export const starsSavingsVsMonthly = (t: Tariff): number =>
  (STARS_PRICES[STANDARD_TARIFFS[0].id] ?? 0) * t.periodMonths - (STARS_PRICES[t.id] ?? 0);

// Разовая скидка на возвращение для ИСТЁКШЕЙ подписки (бэкенд обязан проверить право и одноразовость)
export const resumeDiscount = { percent: 10, label: "Скидка на возвращение", oncePerSubscription: true } as const;
export const applyResumeDiscount = (amount: number, percent: number = resumeDiscount.percent): number => Math.round((amount * (100 - percent)) / 100);
