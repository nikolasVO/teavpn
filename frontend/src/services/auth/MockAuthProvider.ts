import { TELEGRAM_BOT_LOGIN_URL } from "@/config/brand";
import type { AuthMethod, AuthSession, BotAuthRequest, EmailOtpRequest } from "@/types";
import type { MockDataProvider } from "../MockDataProvider";
import { DomainError } from "../errors";
import { EMAIL_RE, InvalidOtpError, type AuthService } from "./AuthService";

export const DEMO_OTP_CODE = "000000";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

export class MockAuthProvider implements AuthService {
  readonly kind = "mock" as const;
  private confirmedBotRequests = new Set<string>();
  private otpRequests = new Map<string, string>();

  constructor(private readonly data: MockDataProvider) {}

  private async session(method: AuthMethod, email?: string): Promise<AuthSession> {
    const profile = await this.data.getProfile();
    return {
      user: email ? { ...profile, email } : profile,
      token: `demo-${method}-${Date.now()}`,
      method,
      isDemo: true,
      label: "Демо-сессия",
      createdAt: new Date().toISOString(),
    };
  }

  async loginWithTelegramWidget() {
    await wait(400);
    return this.session("telegram_widget");
  }

  async loginWithEmailPassword(email: string, _password: string) {
    await wait(400);
    return this.session("email_password", email);
  }

  async loginWithGoogle() {
    await wait(400);
    return this.session("google_oauth");
  }

  async startBotLogin(): Promise<BotAuthRequest> {
    await wait(300);
    return {
      requestId: `bot-${Date.now()}`,
      deepLink: TELEGRAM_BOT_LOGIN_URL,
      expiresAt: new Date(Date.now() + 5 * 60_000).toISOString(),
    };
  }

  async checkBotLogin(requestId: string) {
    await wait(200);
    return this.confirmedBotRequests.has(requestId) ? this.session("telegram_bot") : null;
  }

  async simulateBotConfirm(requestId: string) {
    await wait(500);
    this.confirmedBotRequests.add(requestId);
  }

  async requestEmailOtp(email: string): Promise<EmailOtpRequest> {
    if (!EMAIL_RE.test(email.trim())) throw new DomainError("Введите корректный email");
    await wait(500);
    const requestId = `otp-${Date.now()}`;
    this.otpRequests.set(requestId, email.trim().toLowerCase());
    return { requestId, email: email.trim(), codeLength: 6, resendAfterSec: 30 };
  }

  async verifyEmailOtp(requestId: string, code: string) {
    await wait(450);
    const email = this.otpRequests.get(requestId);
    if (!email || code !== DEMO_OTP_CODE) throw new InvalidOtpError();
    this.otpRequests.delete(requestId);
    return this.session("email_otp", email);
  }

  async logout() {
    await wait(100);
  }

  async telegramAuth(_initData: string) {
    await wait(300);
    return this.session("telegram_miniapp");
  }
}
