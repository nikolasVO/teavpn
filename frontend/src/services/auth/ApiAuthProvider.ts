import type { AuthMethod, AuthSession, BotAuthRequest, EmailOtpRequest, TelegramWidgetPayload, GoogleCredential } from "@/types";
import { ApiError, NotConnectedError } from "../errors";
import { ApiClient, verifiedPaymentUrl } from "../api/http";
import { mapUser } from "../api/adapters";
import type { BackendUser } from "../api/contracts";
import { persistSession, readSession, userTokenExpiresAt } from "../api/session";
import type { AuthService } from "./AuthService";

interface LoginResponse { token: string; user: BackendUser; expires_at?: string; device_id?: string }
interface PrivateHandoff { verifier: string; deviceCode: string; expiresAt: string }

export async function pkceChallenge(verifier: string): Promise<string> {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return btoa(String.fromCharCode(...new Uint8Array(hash))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomVerifier(): string {
  return btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32)))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function installationId(): string {
  const key = "teavpn:web:installation";
  const previous = localStorage.getItem(key);
  if (previous && /^[a-f0-9-]{36}$/i.test(previous)) return previous;
  const value = crypto.randomUUID();
  localStorage.setItem(key, value);
  return value;
}

export class ApiAuthProvider implements AuthService {
  readonly kind = "api" as const;
  private readonly http: ApiClient;
  private readonly handoffs = new Map<string, PrivateHandoff>();

  constructor(baseUrl?: string) { this.http = new ApiClient(baseUrl); }

  private session(response: LoginResponse, method: AuthMethod, requireDevice = false): AuthSession {
    if (typeof response.token !== "string" || !response.token || typeof response.user?.id !== "string" || !response.user.id || response.token.startsWith("demo-")) throw new ApiError("Сервер не подтвердил вход", 502);
    if (requireDevice && (typeof response.device_id !== "string" || !/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(response.device_id))) throw new ApiError("Сервер не подтвердил сессию устройства", 502);
    const tokenExpiry = userTokenExpiresAt(response.token, response.user.id, requireDevice);
    if (!tokenExpiry || response.expires_at && (!Number.isFinite(Date.parse(response.expires_at)) || Date.parse(response.expires_at) <= Date.now())) throw new ApiError("Сервер вернул недействительную пользовательскую сессию", 502);
    return { user: mapUser(response.user), token: response.token, method, isDemo: false, label: "Сессия",
      createdAt: new Date().toISOString(), expiresAt: response.expires_at && Date.parse(response.expires_at) < Date.parse(tokenExpiry) ? response.expires_at : tokenExpiry, deviceId: response.device_id };
  }

  async loginWithEmailPassword(email: string, password: string) {
    const response = await this.http.request<LoginResponse>("/auth/login-email", { method: "POST", body: JSON.stringify({ email: email.trim().toLowerCase(), password }) }, false);
    return this.session(response, "email_password");
  }

  async loginWithTelegramWidget(payload?: TelegramWidgetPayload) {
    if (!payload) throw new ApiError("Откройте официальный виджет Telegram", 400);
    return this.session(await this.http.request<LoginResponse>("/auth/telegram-auth", { method: "POST", body: JSON.stringify(payload) }, false), "telegram_widget");
  }

  async loginWithGoogle(input?: GoogleCredential): Promise<AuthSession> {
    if (!input?.credential || !input.request_id || !input.code_verifier) throw new ApiError("Подтвердите вход через Google", 400);
    return this.session(await this.http.request<LoginResponse>("/auth/google/complete", { method: "POST", body: JSON.stringify(input) }, false), "google_oauth");
  }

  async startBotLogin(): Promise<BotAuthRequest> {
    if (!crypto.subtle) throw new ApiError("Для безопасного входа откройте сайт через HTTPS", 400);
    const verifier = randomVerifier();
    const result = await this.http.request<{ request_id: string; device_code: string; verification_url: string; expires_at: string; user_code: string; interval: number; purpose: string }>(
      "/mobile/v1/auth/telegram/start", { method: "POST", body: JSON.stringify({ platform: "web", device_name: "TeaVPN Web", installation_id: installationId(), purpose: "user", code_challenge: await pkceChallenge(verifier) }) }, false);
    if (!/^mra_[A-Za-z0-9_-]{24}$/.test(result.request_id) || !/^mdd_[A-Za-z0-9_-]{43}$/.test(result.device_code) ||
        !/^[A-F0-9]{4}-[A-F0-9]{4}$/.test(result.user_code) || result.purpose !== "user" ||
        !Number.isFinite(Date.parse(result.expires_at)) || Date.parse(result.expires_at) <= Date.now()) throw new ApiError("Сервер не подтвердил безопасный запрос входа", 502);
    const deepLink = verifiedPaymentUrl(result.verification_url);
    // Only request_id is public. Device code and verifier remain in this tab's memory.
    this.handoffs.set(result.request_id, { verifier, deviceCode: result.device_code, expiresAt: result.expires_at });
    return { requestId: result.request_id, deepLink, expiresAt: result.expires_at, userCode: result.user_code, intervalSec: Number.isFinite(result.interval) ? Math.max(3, result.interval) : 3 };
  }

  async checkBotLogin(requestId: string) {
    const handoff = this.handoffs.get(requestId);
    if (!handoff || !Number.isFinite(Date.parse(handoff.expiresAt)) || Date.parse(handoff.expiresAt) <= Date.now()) {
      this.handoffs.delete(requestId);
      throw new ApiError("Запрос входа истёк. Начните вход заново.", 410);
    }
    try {
      const response = await this.http.request<LoginResponse & { status: string }>("/mobile/v1/auth/telegram/poll", {
        method: "POST", body: JSON.stringify({ request_id: requestId, device_code: handoff.deviceCode, code_verifier: handoff.verifier }),
      }, false);
      if (response.status === "pending") return null;
      if (response.status !== "approved") throw new ApiError("Подтверждение Telegram не получено", 401);
      this.handoffs.delete(requestId);
      return this.session(response, "telegram_bot", true);
    } catch (error) {
      if (error instanceof ApiError && error.status !== 429 && error.status !== 0) this.handoffs.delete(requestId);
      throw error;
    }
  }

  simulateBotConfirm(_requestId: string): Promise<void> { return Promise.reject(new NotConnectedError("Имитация входа доступна только в preview")); }
  requestEmailOtp(_email: string): Promise<EmailOtpRequest> { return Promise.reject(new NotConnectedError("Коды email не поддерживаются сервером; используйте пароль")); }
  verifyEmailOtp(_requestId: string, _code: string): Promise<AuthSession> { return Promise.reject(new NotConnectedError("Коды email не поддерживаются сервером")); }

  async logout() {
    this.handoffs.clear();
    const session = readSession(false, this.http.baseUrl);
    try {
      if (session?.deviceId) await this.http.request(`/mobile/v1/devices/${encodeURIComponent(session.deviceId)}`, { method: "DELETE" });
    } finally { persistSession(null, false, this.http.baseUrl); }
  }

  async telegramAuth(initData: string) {
    if (!initData || initData === "demo") throw new ApiError("Откройте приложение из Telegram или войдите на сайте", 401);
    return this.session(await this.http.request<LoginResponse>("/auth/telegram", { method: "POST", body: JSON.stringify({ init_data: initData }) }, false), "telegram_miniapp");
  }
}
