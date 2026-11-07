import type { AvailablePaymentMethod, PaymentQuote } from "@/types";
import { apiRequest } from "./api/http";
import type { BackendServer } from "./api/contracts";

export const getCheckoutServers = () => apiRequest<BackendServer[]>("/servers", {}, false);
export async function getAvailablePaymentMethods(): Promise<AvailablePaymentMethod[]> {
  const result = await apiRequest<{ methods: AvailablePaymentMethod[] }>("/payment/methods", {}, false);
  return result.methods.filter((method) => method.available && method.id === "sbp");
}
export const getOrderQuote = (orderId: string) => apiRequest<PaymentQuote>(`/payment/quote/${encodeURIComponent(orderId)}`);

export function validateQuote(quote: PaymentQuote): PaymentQuote {
  if (!quote || !Number.isSafeInteger(quote.amount_minor) || quote.amount_minor < 0 ||
      !Number.isSafeInteger(quote.provider_minor) || quote.provider_minor < 0 ||
      !Number.isSafeInteger(quote.wallet_minor) || quote.wallet_minor < 0 || quote.wallet_currency !== "USD" ||
      !/^(RUB|USD|KZT)$/.test(quote.currency) || quote.provider_currency !== "RUB" ||
      !Number.isFinite(quote.conversion_markup_percent) || quote.conversion_markup_percent < 0 ||
      !Number.isFinite(Date.parse(quote.created_at))) {
    throw new Error("Сервер не подтвердил итоговую стоимость заказа");
  }
  return quote;
}
