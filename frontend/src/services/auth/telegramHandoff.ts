import { apiRequest } from "../api/http";
import { ApiError } from "../errors";

export interface TelegramHandoffRequest {
  request_id: string;
  user_code: string;
  device_name: string;
  platform: string;
  expires_at: string;
  status: string;
  purpose: string;
}

export function handoffRequestId(initData: string, search = ""): string | null {
  const start = new URLSearchParams(initData).get("start_param") || new URLSearchParams(search).get("tgWebAppStartParam") || "";
  const candidate = start.startsWith("mobile_") ? start.slice("mobile_".length) : new URLSearchParams(search).get("teavpn_login") || "";
  return /^mra_[A-Za-z0-9_-]{24}$/.test(candidate) ? candidate : null;
}

export async function getTelegramHandoff(requestId: string) {
  if (!/^mra_[A-Za-z0-9_-]{24}$/.test(requestId)) throw new ApiError("Некорректный запрос входа", 400);
  const result = await apiRequest<TelegramHandoffRequest>(`/mobile/v1/auth/telegram/request/${requestId}`, {}, false);
  if (result.purpose !== "user" || result.request_id !== requestId || !Number.isFinite(Date.parse(result.expires_at)) || Date.parse(result.expires_at) <= Date.now()) throw new ApiError("Запрос входа недоступен или истёк", 410);
  return result;
}

export async function confirmTelegramHandoff(requestId: string, initData: string, userCode: string, consent: boolean) {
  if (!consent || !initData || handoffRequestId(initData) !== requestId || !/^[A-F0-9]{4}-[A-F0-9]{4}$/.test(userCode)) throw new ApiError("Сверьте код и подтвердите вход в Telegram", 400);
  const result = await apiRequest<{ confirmed: boolean }>("/mobile/v1/auth/telegram/confirm", { method: "POST", body: JSON.stringify({ request_id: requestId, init_data: initData, user_code: userCode, consent: true }) }, false);
  if (result.confirmed !== true) throw new ApiError("Сервер не подтвердил запрос входа", 502);
}
