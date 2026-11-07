import { apiRequest } from "./api/http";

export interface AccountRouter {
  id: string;
  name: string;
  model: string;
  online: boolean;
  management_available: boolean;
  can_set_country: boolean;
  enabled: boolean;
  connected: boolean;
  country: string | null;
  observed_at: string | null;
  countries: { id: string; name: string }[];
}

export async function getAccountRouters(): Promise<AccountRouter[]> {
  const result = await apiRequest<{ routers: AccountRouter[] }>("/router/v1/account/routers");
  // Keep only owner-facing state. No credentials, management passwords or tokens enter UI models.
  return result.routers.map((router) => ({ id: router.id, name: router.name, model: router.model,
    online: router.online, management_available: router.management_available, can_set_country: router.can_set_country,
    enabled: router.enabled, connected: router.connected, country: router.country,
    observed_at: router.observed_at, countries: router.countries }));
}
