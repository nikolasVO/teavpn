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
  can_set_lan_vpn?: boolean;
  networks?: RouterNetworks | null;
}

export interface RouterNetworks {
  split_configured: boolean;
  ssid_2g: string;
  ssid_5g: string;
  ssid_vpn: string;
  lan_vpn: boolean | null;
}
export type LanAction = 'lan_vpn_enable' | 'lan_vpn_disable';
export interface RouterCommand { id: string; action: string; status: string; error_code?: string }
function safeId(id: string) {
  if (!/^[A-Za-z0-9_-]{1,128}$/.test(id)) throw new Error('Некорректный идентификатор роутера');
  return id;
}
export async function getAccountRouter(id: string): Promise<AccountRouter> {
  return (await apiRequest<{ router: AccountRouter }>(`/router/v1/account/routers/${safeId(id)}`)).router;
}
export async function setRouterLan(id: string, action: LanAction, key: string): Promise<RouterCommand> {
  return (await apiRequest<{ command: RouterCommand }>(`/router/v1/account/routers/${safeId(id)}/commands`, {
    method: 'POST', body: JSON.stringify({ action, parameters: {}, idempotency_key: key }),
  })).command;
}
export async function getRouterCommand(id: string, commandId: string): Promise<RouterCommand> {
  return (await apiRequest<{ command: RouterCommand }>(`/router/v1/account/routers/${safeId(id)}/commands/${safeId(commandId)}`)).command;
}

export async function getAccountRouters(): Promise<AccountRouter[]> {
  const result = await apiRequest<{ routers: AccountRouter[] }>("/router/v1/account/routers");
  // Keep only owner-facing state. No credentials, management passwords or tokens enter UI models.
  return result.routers.map((router) => ({ id: router.id, name: router.name, model: router.model,
    online: router.online, management_available: router.management_available, can_set_country: router.can_set_country,
    enabled: router.enabled, connected: router.connected, country: router.country,
    observed_at: router.observed_at, countries: router.countries,
    networks: router.networks, can_set_lan_vpn: router.can_set_lan_vpn }));
}
