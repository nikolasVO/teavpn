import type { User } from "./user";

export type AuthMethod = "telegram_widget" | "telegram_bot" | "email_otp" | "email_password" | "telegram_miniapp" | "google_oauth";

export interface AuthSession {
  user: User;
  token: string;
  method: AuthMethod;
  isDemo: boolean;
  label: "Демо-сессия" | "Сессия";
  createdAt: string;
  expiresAt?: string;
  deviceId?: string;
}

export interface BotAuthRequest {
  requestId: string;
  deepLink: string;
  expiresAt: string;
  userCode?: string;
  intervalSec?: number;
}

export interface EmailOtpRequest {
  requestId: string;
  email: string;
  codeLength: number;
  resendAfterSec: number;
}

export type TelegramWidgetPayload = Record<string, string>;

export interface GoogleCredential {
  request_id: string;
  code_verifier: string;
  credential: string;
}
