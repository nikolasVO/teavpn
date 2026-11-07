import type { TariffCategory } from "./tariff";

export type SubscriptionStatus = "active" | "expiring" | "expired" | "pending";

export interface Subscription {
  id: string;
  tariffId: string;
  tariffName: string;
  category: TariffCategory;
  status: SubscriptionStatus;
  startedAt: string | null;
  expiresAt: string | null;
  devicesLimit: number;
  devicesUsed: number;
  serversAvailable: number;
  subscriptionUrl: string;
  // Автопродление: при true напоминание об окончании не показывается
  autoRenew?: boolean;
  isDemo: boolean;
}

export interface SubscriptionLink {
  subscriptionId: string;
  url: string;
  qrValue: string;
  name: string;
  isDemo: boolean;
}
