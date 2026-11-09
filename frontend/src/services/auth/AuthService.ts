import type { AuthSession, BotAuthRequest, EmailOtpRequest, TelegramWidgetPayload, GoogleCredential } from "@/types";

// Реальная реализация обязана проверять всё на backend: hash виджета Telegram, одноразовый state бота, TTL и лимиты OTP
export interface AuthService {
  readonly kind: "mock" | "api";
  loginWithEmailPassword(email: string, password: string): Promise<AuthSession>;
  loginWithTelegramWidget(payload?: TelegramWidgetPayload): Promise<AuthSession>;
  /** Google ID token is verified by the backend against a single-use nonce. */
  loginWithGoogle(input?: GoogleCredential): Promise<AuthSession>;
  startBotLogin(): Promise<BotAuthRequest>;
  checkBotLogin(requestId: string): Promise<AuthSession | null>;
  /** Только демо: имитирует нажатие подтверждения в боте */
  simulateBotConfirm(requestId: string): Promise<void>;
  requestEmailOtp(email: string): Promise<EmailOtpRequest>;
  verifyEmailOtp(requestId: string, code: string): Promise<AuthSession>;
  logout(): Promise<void>;
  /** Mini App: проверка initData на сервере (HMAC-SHA256 с ключом от bot token) и выдача сессии */
  telegramAuth(initData: string): Promise<AuthSession>;
}

export class InvalidOtpError extends Error {
  constructor() {
    super("Неверный код");
    this.name = "InvalidOtpError";
  }
}

export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
