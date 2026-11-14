export type RouterModel = "max" | "ultra";
export interface RouterSpecification { label: string; value: string | null }
export interface RouterBundle { id: string; title: string; price: number; description: string; confirmed: boolean }
export interface RouterProduct {
  model: RouterModel;
  name: string;
  code: string;
  headline: string;
  description: string;
  price: number | null;
  currency: string;
  stock: "available" | "unconfirmed" | "unavailable";
  hardwareConfirmed: boolean;
  specifications: RouterSpecification[];
  software: string[];
  softwareStatus: "confirmed" | "planned";
  includedAccess: string | null;
  accessDuration: string | null;
  renewal: string | null;
  bundles: RouterBundle[];
  designNote: string;
}

// Only confirmed catalog data belongs here. Null means the sales condition is
// unknown, not free, unavailable forever, or included for life.
// Firmware capabilities for ULTRA are documented in routers/firmware/README.md
// and routers/station/README.md. They do not establish commercial stock or price.
export const ROUTER_CATALOG: readonly RouterProduct[] = [
  {
    model: "max", name: "TeaVPN Router MAX", code: "01", headline: "Ваша сеть.\nВаши правила.",
    description: "Роутер модели до 350 Мбит/с с VPN на 3, 6 или 12 месяцев.",
    price: 6750, currency: "RUB", stock: "unconfirmed", hardwareConfirmed: false,
    specifications: [{ label: "Аппаратная конфигурация", value: null }, { label: "Стандарт Wi-Fi", value: null }, { label: "Сетевые порты", value: null }, { label: "Комплектация", value: null }],
    software: ["Предустановленный VPN", "Локальная веб-панель управления", "Инструкция первого подключения"],
    softwareStatus: "planned", includedAccess: "Домашний VPN", accessDuration: "3, 6 или 12 месяцев на выбор", renewal: "2 500 ₽/мес. или пакет на 3 / 6 / 12 месяцев",
    bundles: [{ id: "max-3m", title: "Роутер + 3 месяца VPN", price: 6750, description: "Доставка рассчитывается отдельно", confirmed: true }, { id: "max-6m", title: "Роутер + 6 месяцев VPN", price: 12150, description: "Доставка рассчитывается отдельно", confirmed: true }, { id: "max-12m", title: "Роутер + 12 месяцев VPN", price: 16650, description: "Доставка рассчитывается отдельно", confirmed: true }],
    designNote: "Концептуальная модель. Внешний вид и конфигурация устройства уточняются.",
  },
  {
    model: "ultra", name: "TeaVPN Router ULTRA", code: "02", headline: "Больше контроля.\nМеньше настроек.",
    description: "Флагман направления TeaVPN Router. Подготовленная прошивка и управление домашним VPN через веб-панель.",
    price: 7500, currency: "RUB", stock: "unconfirmed", hardwareConfirmed: true,
    specifications: [{ label: "Антенны", value: "4 внешние" }, { label: "Стандарт Wi-Fi", value: null }, { label: "Сетевые порты", value: null }, { label: "Комплектация", value: null }],
    software: ["VPN в прошивке TeaVPN", "Защищённая локальная веб-панель", "Включение VPN и выбор страны", "Персональные настройки Wi-Fi"],
    softwareStatus: "confirmed", includedAccess: "Домашний VPN", accessDuration: "3, 6 или 12 месяцев на выбор", renewal: "2 500 ₽/мес. или пакет на 3 / 6 / 12 месяцев",
    bundles: [{ id: "ultra-3m", title: "Роутер + 3 месяца VPN", price: 7500, description: "Доставка рассчитывается отдельно", confirmed: true }, { id: "ultra-6m", title: "Роутер + 6 месяцев VPN", price: 13500, description: "Доставка рассчитывается отдельно", confirmed: true }, { id: "ultra-12m", title: "Роутер + 12 месяцев VPN", price: 18500, description: "Доставка рассчитывается отдельно", confirmed: true }],
    designNote: "3D-модель показывает силуэт устройства. Комплектация поставки подтверждается отдельно.",
  },
];

export const getRouterProduct = (model: string | undefined): RouterProduct | undefined => ROUTER_CATALOG.find((product) => product.model === model);
export const routerStockLabel = (stock: RouterProduct["stock"]): string => stock === "available" ? "В наличии" : stock === "unavailable" ? "Нет в наличии" : "Наличие уточняется";

export interface RouterDeliveryDraft {
  recipient: string;
  email: string;
  phone: string;
  country: string;
  city: string;
  postalCode: string;
  address: string;
  bundleId: string;
  note: string;
}

export type RouterDeliveryErrors = Partial<Record<keyof RouterDeliveryDraft, string>>;
export const EMPTY_ROUTER_DELIVERY: RouterDeliveryDraft = { recipient: "", email: "", phone: "", country: "", city: "", postalCode: "", address: "", bundleId: "", note: "" };

export function validateRouterDelivery(draft: RouterDeliveryDraft, product: RouterProduct): RouterDeliveryErrors {
  const errors: RouterDeliveryErrors = {};
  if (draft.recipient.trim().length < 3 || draft.recipient.trim().length > 120) errors.recipient = "Укажите имя получателя, от 3 до 120 символов.";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(draft.email.trim()) || draft.email.length > 254) errors.email = "Укажите действующий email для связи.";
  const phone = draft.phone.trim();
  const phoneDigits = phone.replace(/\D/g, "");
  if (phone && (!/^\+?[\d\s()-]{7,25}$/.test(phone) || phoneDigits.length < 7 || phoneDigits.length > 15)) errors.phone = "Проверьте номер телефона.";
  if (draft.country.trim().length < 2 || draft.country.length > 80) errors.country = "Укажите страну доставки.";
  if (draft.city.trim().length < 2 || draft.city.length > 100) errors.city = "Укажите город доставки.";
  if (draft.address.trim().length < 5 || draft.address.length > 250) errors.address = "Укажите улицу, дом и квартиру, если есть.";
  if (draft.postalCode.trim() && !/^[\p{L}\d -]{3,12}$/u.test(draft.postalCode.trim())) errors.postalCode = "Проверьте почтовый индекс.";
  if (draft.note.length > 500) errors.note = "Не больше 500 символов.";
  if (draft.bundleId && !product.bundles.some((bundle) => bundle.confirmed && bundle.id === draft.bundleId)) errors.bundleId = "Эта комплектация не подтверждена.";
  return errors;
}

// Explicit integration contract for a future physical-goods backend. The current
// interface creates an in-memory draft only and never assigns an order ID.
export interface RouterOrderDraft {
  model: RouterModel;
  delivery: RouterDeliveryDraft;
  status: "not_submitted";
  payment: "unavailable";
}
