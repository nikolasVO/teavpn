export type PaymentStatus = "pending" | "success" | "failed";

export type PaymentMethod = "card_mir" | "sbp" | "telegram_stars";

export type OrderStatus = "created" | "awaiting_payment" | "paid" | "failed" | "cancelled";

export type OrderKind = "new" | "renewal";

export interface Payment {
  id: string;
  orderId: string;
  amount: number;
  currency: "RUB" | "XTR" | "USD" | "KZT";
  method: PaymentMethod;
  methodConfirmed?: boolean;
  status: PaymentStatus;
  description: string;
  createdAt: string;
}

export interface VipOrderConfig {
  locationId: string;
  optionIds: string[];
}

export interface Order {
  id: string;
  kind: OrderKind;
  tariffId: string;
  tariffName: string;
  periodMonths: number;
  amount: number;
  currency: "RUB" | "XTR" | "USD" | "KZT";
  status: OrderStatus;
  paymentMethod?: PaymentMethod;
  vip?: VipOrderConfig;
  renewSubscriptionId?: string;
  subscriptionId?: string;
  /** Применённое предложение (скидка на возвращение) */
  offerId?: string;
  discountPercent?: number;
  originalAmount?: number;
  createdAt: string;
  quote?: PaymentQuote;
  serverId?: string;
}

export interface CreateOrderInput {
  tariffId: string;
  periodMonths: number;
  /** XTR — оплата Telegram Stars в Mini App */
  currency?: "RUB" | "XTR";
  paymentMethod?: PaymentMethod;
  vip?: VipOrderConfig;
  renewSubscriptionId?: string;
  /** id из getResumeOffer; цену пересчитывает и проверяет бэкенд */
  offerId?: string;
  serverId?: string;
}

export interface ResumeOffer {
  id: string;
  subscriptionId: string;
  percent: number;
  label: string;
}

export interface StarsInvoice {
  orderId: string;
  /** Ссылка из Bot API createInvoiceLink */
  invoiceLink: string;
  amount: number;
  currency: "XTR";
  isDemo: boolean;
}

export interface PayOrderInput {
  orderId: string;
  method: PaymentMethod;
  /** Только для демо: желаемый результат оплаты */
  demoOutcome?: PaymentStatus;
}

export interface PaymentStatusResult {
  orderId: string;
  status: PaymentStatus;
  updatedAt: string;
  paymentUrl?: string;
}

export interface PaymentQuote {
  amount_minor: number;
  currency: string;
  provider_minor: number;
  provider_currency: string;
  wallet_minor: number;
  wallet_currency: string;
  conversion_markup_percent: number;
  created_at: string;
}

export interface AvailablePaymentMethod {
  id: PaymentMethod;
  name: string;
  currency: string;
  available: boolean;
}
