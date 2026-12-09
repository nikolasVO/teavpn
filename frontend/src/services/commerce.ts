import { apiRequest } from "./api/http";

export type PurchaseKind = "vpn" | "router" | "combined" | "router_renewal";
export type CommerceMethod = "rub" | "crypto" | "stars" | "sbp" | "card" | "sberpay";
export interface CommerceCatalog {
  recurring?: { available: boolean; activation: string };
  version: string; currency: string;
  vpn: { plans: { months: number; price: number }[]; devices: number; monthly_traffic_gb: number; extra_device_monthly_price: number; extra_100gb_price: number };
  routers: { model: "max" | "ultra"; name: string; speed_mbps: number; plans: { months: number; price: number }[]; renewal_monthly_price: number; monthly_traffic_gb: number | null; shipping: string }[];
  payments: { id: CommerceMethod; title: string; available: boolean; reason: string; digital_only?: boolean }[];
}
export interface DeliveryAddress { recipient: string; phone: string; email: string; country: string; city: string; postal_code: string; address: string; note: string }
export interface PurchaseInput {
  idempotency_key: string; kind: PurchaseKind; vpn_months: number; router_model: "max" | "ultra";
  router_months: number; extra_devices: number; traffic_packs: number; delivery?: DeliveryAddress; router_id?: string;
}
export interface CommerceOrder {
  delivery?: DeliveryAddress | null;
  id: string; kind: PurchaseKind; status: string; fulfillment_status: string; created_at: string; instructions_url: string | null;
  payment_state?: string;
  quote: { currency: string; amount_minor: number; physical: boolean; lines: { code: string; title: string; amount_minor: number; months?: number }[] };
}
export interface PurchaseInstructions { order_id: string; kind: string; fulfillment_status: string; sections: { title: string; steps: string[]; links: { title: string; url: string }[]; app_store?: string }[] }

export const getCommerceCatalog = () => apiRequest<CommerceCatalog>("/commerce/catalog", {}, false);
export const createPurchase = (body: PurchaseInput) => apiRequest<CommerceOrder>("/commerce/orders", { method: "POST", body: JSON.stringify(body) });
export const getPurchase = (id: string) => apiRequest<CommerceOrder>(`/commerce/orders/${encodeURIComponent(id)}`);
export const listPurchases = () => apiRequest<CommerceOrder[]>("/commerce/orders");
export const purchaseInvoice = (id: string, method: CommerceMethod, buyer?: { customer_email: string; customer_phone: string; consent_to_payment_data: true }) => apiRequest<{ url: string; amount: number; currency: "XTR" | "RUB"; expires_at?: string }>(`/commerce/orders/${encodeURIComponent(id)}/invoice`, { method: "POST", body: JSON.stringify({ method, ...buyer }) });
export const getPurchaseInstructions = (id: string) => apiRequest<PurchaseInstructions>(`/commerce/orders/${encodeURIComponent(id)}/instructions`);
export const commerceMoney = (rub: number) => new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", maximumFractionDigits: 0 }).format(rub);

export interface RecurringSubscription {
  id: string; order_id: string; status: string; amount_minor: number; interval_days: number; next_charge_at?: string;
  binding_url?: string | null; cancel_requested?: boolean; past_due?: boolean; rebind_required?: boolean;
  requires_attention?: boolean; last_payment_status?: string;
}
export interface RecurringOverview {
  available: boolean; eligible: boolean; terms: { amount_minor: number; interval_days: number; months: number } | null;
  subscription: RecurringSubscription | null;
}
export const getRecurring = (orderId: string) => apiRequest<RecurringOverview>(`/commerce/orders/${encodeURIComponent(orderId)}/subscription`);
export const createRecurring = (orderId: string, idempotencyKey: string) => apiRequest<RecurringSubscription>(`/commerce/orders/${encodeURIComponent(orderId)}/subscription`, { method: "POST", body: JSON.stringify({ idempotency_key: idempotencyKey, consent_to_recurring: true, consent_to_payment_data: true }) });
export const cancelRecurring = (id: string) => apiRequest<RecurringSubscription>(`/commerce/subscriptions/${encodeURIComponent(id)}/cancel`, { method: "POST" });
