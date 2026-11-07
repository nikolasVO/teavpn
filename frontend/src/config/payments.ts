import type { PaymentMethod } from "@/types";

export interface PaymentMethodInfo {
  id: PaymentMethod;
  title: string;
  description: string;
  channel: "web" | "telegram";
}

export const PAYMENT_METHODS: PaymentMethodInfo[] = [
  { id: "card_mir", title: "Банковская карта МИР", description: "Оплата банковской картой", channel: "web" },
  { id: "sbp", title: "СБП", description: "Система быстрых платежей", channel: "web" },
  { id: "telegram_stars", title: "Telegram Stars", description: "Оплата в мини-приложении", channel: "telegram" },
];
