export type VipPlanId = "personal";

export type VipServerStatus = "online" | "offline" | "provisioning" | "maintenance";

export interface VipPlan {
  id: VipPlanId;
  tariffId: string;
  name: string;
  priceFrom: number;
  devicesLimit: number;
  description: string;
  features: string[];
}

export interface VipLocation {
  id: string;
  code: string;
  country: string;
  city: string;
  priceModifier: number;
}

export interface VipOption {
  id: string;
  title: string;
  description: string;
  priceModifier: number;
}

export interface VipServer {
  id: string;
  plan: VipPlanId;
  locationId: string;
  country: string;
  city: string;
  ip: string;
  status: VipServerStatus;
  rentedUntil: string;
  connectionsCount: number;
  devicesLimit: number;
  isDemo: boolean;
}
