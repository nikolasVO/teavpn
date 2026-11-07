import type { User } from "./user";

export type AuthMethod = "telegram_widget" | "telegram_bot" | "email_otp" | "telegram_miniapp" | "google_oauth";

export interface AuthSession {
  user: User;
  token: string;
  method: AuthMethod;
  isDemo: boolean;
  label: "Демо-сессия" | "Сессия";
  createdAt: string;
}

export interface BotAuthRequest {
  requestId: string;
  deepLink: string;
  expiresAt: string;
}

export interface EmailOtpRequest {
  requestId: string;
  email: string;
  codeLength: number;
  resendAfterSec: number;
}

export type TelegramWidgetPayload = Record<string, string>;
