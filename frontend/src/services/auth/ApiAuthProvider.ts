import type { AuthSession, BotAuthRequest, EmailOtpRequest, TelegramWidgetPayload } from "@/types";
import { NotConnectedError } from "../errors";
import type { AuthService } from "./AuthService";

// TODO(client devs): подключить реальные эндпоинты авторизации (проверка Telegram hash, bot state, email OTP — только на сервере)
export class ApiAuthProvider implements AuthService {
  readonly kind = "api" as const;

  private nc<T>(operation: string): Promise<T> {
    return Promise.reject(new NotConnectedError(`auth.${operation}`));
  }

  loginWithTelegramWidget(_payload?: TelegramWidgetPayload) { return this.nc<AuthSession>("loginWithTelegramWidget"); }
  loginWithGoogle() { return this.nc<AuthSession>("loginWithGoogle"); }
  startBotLogin() { return this.nc<BotAuthRequest>("startBotLogin"); }
  checkBotLogin(_requestId: string) { return this.nc<AuthSession | null>("checkBotLogin"); }
  simulateBotConfirm(_requestId: string) { return this.nc<void>("simulateBotConfirm"); }
  requestEmailOtp(_email: string) { return this.nc<EmailOtpRequest>("requestEmailOtp"); }
  verifyEmailOtp(_requestId: string, _code: string) { return this.nc<AuthSession>("verifyEmailOtp"); }
  logout() { return this.nc<void>("logout"); }
  telegramAuth(_initData: string) { return this.nc<AuthSession>("telegramAuth"); }
}
