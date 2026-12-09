import { API_BASE_URL } from "@/config/app";
import { ApiError } from "../errors";
import { apiOrigin, persistSession, readSession } from "./session";

export class ApiClient {
  constructor(public readonly baseUrl = API_BASE_URL) {}

  async request<T>(path: string, options: RequestInit = {}, authenticated = true): Promise<T> {
    if (!path.startsWith("/") || path.startsWith("//")) throw new ApiError("Некорректный путь API", 400);
    const base = this.baseUrl.replace(/\/+$/, "").replace(/\/api$/, "");
    const url = `${base}/api${path}`;
    if (apiOrigin(this.baseUrl).startsWith("http:") && typeof window !== "undefined" && window.location.protocol === "https:") {
      throw new ApiError("Для API требуется HTTPS", 400);
    }
    const headers = new Headers(options.headers);
    // Callers cannot accidentally forward a credential from another provider.
    headers.delete("Authorization");
    if (options.body) headers.set("Content-Type", "application/json");
    headers.set("Accept", "application/json");
    if (authenticated) {
      const session = readSession(false, this.baseUrl);
      if (!session) throw new ApiError("Войдите в аккаунт", 401);
      headers.set("Authorization", `Bearer ${session.token}`);
    }
    let response: Response;
    try {
      response = await fetch(url, { ...options, headers, cache: "no-store", credentials: "omit", redirect: "error", referrerPolicy: "no-referrer" });
    } catch {
      throw new ApiError("Не удалось связаться с сервером. Проверьте подключение и адрес API.", 0);
    }
    const payload = response.status === 204 ? null : await response.json().catch(() => null);
    if (!response.ok) {
      if (authenticated && response.status === 401) persistSession(null, false, this.baseUrl);
      const message = typeof payload?.detail === "string" ? payload.detail : typeof payload?.detail?.message === "string" ? payload.detail.message : `Сервер вернул ошибку ${response.status}`;
      throw new ApiError(message, response.status);
    }
    if (payload === null && response.status !== 204) throw new ApiError("Сервер вернул некорректный ответ", 502);
    return payload as T;
  }
}

export const apiClient = new ApiClient();
export const apiRequest = <T,>(path: string, options?: RequestInit, authenticated = true) =>
  apiClient.request<T>(path, options, authenticated);

export function verifiedPaymentUrl(value: unknown): string {
  if (typeof value !== "string") throw new ApiError("Сервер не предоставил ссылку оплаты", 502);
  let url: URL;
  try { url = new URL(value); } catch { throw new ApiError("Некорректная ссылка оплаты", 502); }
  if (url.protocol !== "https:" || url.username || url.password) throw new ApiError("Небезопасная ссылка оплаты", 502);
  return url.href;
}
