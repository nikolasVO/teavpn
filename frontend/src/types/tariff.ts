export type TariffCategory = "standard" | "vip";

export type StandardPeriod = 1 | 3 | 12;

export interface Tariff {
  id: string;
  category: TariffCategory;
  name: string;
  periodMonths: number;
  price: number;
  currency?: string;
  available?: boolean;
  backendPlanId?: string;
  durationDays?: number;
  priceIsFrom?: boolean;
  recommended?: boolean;
  bestValue?: boolean;
  devicesLimit: number;
  description: string;
  features: string[];
}
