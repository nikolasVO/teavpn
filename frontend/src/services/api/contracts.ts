export interface BackendUser {
  id: string;
  name?: string;
  first_name?: string;
  username?: string;
  email?: string;
  created_at?: string;
}

export interface BackendPlan {
  id: string;
  name: string;
  duration_days: number;
  price: number;
  currency: string;
  devices_included: number;
  active?: boolean;
  popular?: boolean;
  features?: string[];
  category?: string;
  tier?: string;
}

export interface BackendServer {
  id: string;
  name: string;
  country?: string;
  country_code?: string;
  status: string;
  available_slots?: number;
}

export interface BackendAccount {
  user: BackendUser;
  subscription: { status: string; plan_name: string; expires_at: string | null; lifetime: boolean; device_limit: number };
  profiles: { id: string; name: string; status: string; expires_at: string | null }[];
  servers: { id: string; available: boolean }[];
  devices: { id: string; name: string; platform: string; last_seen_at: string | null; current: boolean; can_revoke: boolean }[];
  observed_at: string;
  requires_session_upgrade: boolean;
}

export interface BackendOrder {
  id: string;
  plan_id?: string;
  plan_name?: string;
  amount: number;
  currency: "RUB" | "USD" | "KZT";
  status: string;
  created_at?: string;
  payment_method?: string;
  duration_days?: number;
  quote?: import("@/types").PaymentQuote;
  server_id?: string;
}

export interface BackendCertificate {
  id: string;
  plan_id?: string;
  auto_renew?: boolean;
  issued_at?: string;
}
