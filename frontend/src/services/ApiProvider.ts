import type {
  ArticleFeedbackInput, ArticleFeedbackStat, CreateOrderInput, CreateSupportTicketInput, Device, DeviceInput,
  Order, PayOrderInput, PaymentQuote, PaymentStatusResult, StarsInvoice, Subscription, SupportMessage, SupportTicket,
  TelegramAuthResult, TicketFeedbackInput, UserSettings, VipServer,
} from "@/types";
import type { VpnService } from "./VpnService";
import { ApiError, NotConnectedError, NotFoundError } from "./errors";
import { ApiClient, verifiedPaymentUrl } from "./api/http";
import type { BackendAccount, BackendCertificate, BackendOrder, BackendPlan, BackendServer } from "./api/contracts";
import { mapOrder, mapPayment, mapPlan, mapSubscriptions, mapUser } from "./api/adapters";
import { ApiAuthProvider } from "./auth/ApiAuthProvider";
import { validateQuote } from "./checkout";

export class ApiProvider implements VpnService {
  readonly kind = "api" as const;
  private readonly http: ApiClient;
  constructor(baseUrl: string) { this.http = new ApiClient(baseUrl); }

  private unavailable<T>(feature: string): Promise<T> { return Promise.reject(new NotConnectedError(feature)); }
  private account() { return this.http.request<BackendAccount>("/mobile/v1/account"); }
  async getProfile() { return mapUser((await this.account()).user); }
  getSettings() { return this.unavailable<UserSettings>("Сервер не предоставляет настройки уведомлений; данные аккаунта доступны в профиле"); }
  updateSettings(_settings: UserSettings) { return this.unavailable<UserSettings>("Изменение настроек аккаунта не поддерживается сервером"); }
  async getTariffs() { return (await this.http.request<BackendPlan[]>("/plans", {}, false)).map(mapPlan); }
  async getSubscriptions() {
    const [account, certificates] = await Promise.all([this.account(), this.http.request<BackendCertificate[]>("/user/certificates")]);
    return mapSubscriptions(account, certificates);
  }
  async getSubscription(id: string) {
    const result = (await this.getSubscriptions()).find((subscription) => subscription.id === id);
    if (!result) throw new NotFoundError("Подписка", id);
    return result;
  }
  async getSubscriptionLink(id: string) {
    // Account checks paid entitlement and ownership before any private link is requested.
    const account = await this.account();
    const profile = account.profiles.find((candidate) => candidate.id === id && candidate.status === "active");
    if (!profile) throw new ApiError("Нет активного VPN-профиля этого аккаунта", 403);
    const profiles = await this.http.request<{ id: string; name: string; subscription_url: string | null }[]>("/user/vpn-access");
    const owned = profiles.find((candidate) => candidate.id === id);
    if (!owned?.subscription_url) throw new ApiError("Ссылка подписки пока недоступна", 409);
    const url = verifiedPaymentUrl(owned.subscription_url);
    return { subscriptionId: id, url, qrValue: url, name: owned.name, isDemo: false };
  }
  async getSubscriptionQR(id: string) { return (await this.getSubscriptionLink(id)).qrValue; }
  async getDevices(): Promise<Device[]> {
    return (await this.account()).devices.map((row) => ({ id: row.id, name: row.name,
      type: row.platform === "web" ? "computer" : "phone", platform: row.platform === "ios" ? "ios" : row.platform === "android" ? "android" : "web",
      addedAt: "", lastActiveAt: row.last_seen_at || "", current: row.current, canRevoke: row.can_revoke }));
  }
  async getDeviceUsage() {
    const account = await this.account();
    return { used: account.devices.length, limit: account.subscription.device_limit };
  }
  addDevice(_input: DeviceInput) { return this.unavailable<Device>("Устройства появляются после входа в приложении. Ручное добавление не поддерживается сервером."); }
  async removeDevice(id: string) { await this.http.request(`/mobile/v1/devices/${encodeURIComponent(id)}`, { method: "DELETE" }); }
  getVipServers() { return this.unavailable<VipServer[]>("Сервер не предоставляет сведения о выделенных серверах ULTRA"); }
  async getResumeOffer(_subscriptionId: string) { return null; }

  async createOrder(input: CreateOrderInput): Promise<Order> {
    if (input.renewSubscriptionId || input.offerId) throw new NotConnectedError("Продление конкретного профиля и скидки требуют серверного маршрута; обратитесь в поддержку");
    if (input.currency === "XTR") throw new NotConnectedError("Telegram Stars не поддерживаются текущим платёжным сервером");
    const tariffs = await this.getTariffs();
    const tariff = tariffs.find((candidate) => candidate.id === input.tariffId && candidate.periodMonths === input.periodMonths && candidate.available !== false);
    if (!tariff) throw new ApiError("Выбранный тариф или срок отсутствует в действующем каталоге", 409);
    if (!input.serverId) throw new ApiError("Выберите доступную локацию сервера", 400);
    const servers = await this.http.request<BackendServer[]>("/servers", {}, false);
    if (!servers.some((server) => server.id === input.serverId && server.status === "active" && (server.available_slots ?? 0) > 0)) throw new ApiError("Выбранная локация сейчас недоступна", 409);
    const row = await this.http.request<BackendOrder>("/orders", { method: "POST", body: JSON.stringify({ plan_id: tariff.backendPlanId || tariff.id, server_id: input.serverId, devices: tariff.devicesLimit }) });
    return { ...mapOrder(row), tariffId: tariff.id, tariffName: tariff.name, periodMonths: tariff.periodMonths, serverId: input.serverId };
  }
  createStarsInvoice(_orderId: string) { return this.unavailable<StarsInvoice>("Telegram Stars не поддерживаются текущим платёжным сервером"); }
  async getOrder(orderId: string) {
    const rows = await this.http.request<BackendOrder[]>("/user/orders");
    const row = rows.find((candidate) => candidate.id === orderId);
    if (!row) throw new NotFoundError("Заказ", orderId);
    return mapOrder(row);
  }
  async payOrder(input: PayOrderInput): Promise<PaymentStatusResult> {
    if (input.method !== "sbp") throw new NotConnectedError("Текущий сервер поддерживает оплату через СБП");
    const methods = await this.http.request<{ methods: { id: string; available: boolean }[] }>("/payment/methods", {}, false);
    if (!methods.methods.some((method) => method.id === input.method && method.available)) throw new ApiError("Приём платежей сейчас недоступен", 503);
    // Always obtain the frozen server quote. Client totals are never submitted as payable amounts.
    validateQuote(await this.http.request<PaymentQuote>(`/payment/quote/${encodeURIComponent(input.orderId)}`));
    const result = await this.http.request<{ payment_url?: string }>("/payment/create", { method: "POST", body: JSON.stringify({ order_id: input.orderId, payment_method: input.method }) });
    // A zero-price order can be settled by the backend without a provider URL.
    // Only an independently fetched order status can confirm that settlement.
    if (!result.payment_url) return this.getPaymentStatus(input.orderId);
    return { orderId: input.orderId, status: "pending", updatedAt: new Date().toISOString(), paymentUrl: verifiedPaymentUrl(result.payment_url) };
  }
  async getPaymentStatus(orderId: string): Promise<PaymentStatusResult> {
    const order = await this.getOrder(orderId);
    return { orderId, status: order.status === "paid" ? "success" : order.status === "failed" || order.status === "cancelled" ? "failed" : "pending", updatedAt: new Date().toISOString() };
  }
  renewSubscription(_id: string, _periodMonths: number) { return this.unavailable<Order>("Продление конкретного профиля требует серверного маршрута. Автоматическое списание с карты недоступно."); }
  async setAutoRenew(id: string, enabled: boolean): Promise<Subscription> {
    const before = await this.getSubscription(id);
    if (enabled && !before.canAutoRenew) throw new ApiError("Для этого профиля автопродление недоступно", 409);
    const result = await this.http.request<{ auto_renew: boolean; source: string }>(`/certificates/${encodeURIComponent(id)}/auto-renew?enabled=${enabled}`, { method: "POST" });
    if (result.source !== "wallet_only" || result.auto_renew !== enabled) throw new ApiError("Сервер не подтвердил настройку автопродления", 502);
    return this.getSubscription(id);
  }
  async getTransactions() { return (await this.http.request<BackendOrder[]>("/user/orders")).map(mapPayment); }
  getSupportTickets() { return this.unavailable<SupportTicket[]>("История обращений в веб-кабинете не поддерживается; поддержка доступна в Telegram"); }
  getSupportTicket(_id: string) { return this.unavailable<SupportTicket>("Обращения доступны в Telegram-поддержке"); }
  createSupportTicket(_input: CreateSupportTicketInput) { return this.unavailable<SupportTicket>("Отправьте обращение в Telegram-поддержку"); }
  sendSupportMessage(_id: string, _text: string) { return this.unavailable<SupportMessage>("Отправьте сообщение в Telegram-поддержку"); }
  rateTicket(_id: string, _input: TicketFeedbackInput) { return this.unavailable<SupportTicket>("Оценка обращения не поддерживается сервером"); }
  reopenTicket(_id: string) { return this.unavailable<SupportTicket>("Продолжите обращение в Telegram-поддержке"); }
  submitArticleFeedback(_slug: string, _input: ArticleFeedbackInput) { return this.unavailable<void>("Отзывы о статьях не поддерживаются сервером"); }
  getArticleFeedbackStats() { return this.unavailable<ArticleFeedbackStat[]>("Статистика статей не поддерживается сервером"); }
  async telegramAuth(initData: string): Promise<TelegramAuthResult> {
    const session = await new ApiAuthProvider(this.http.baseUrl).telegramAuth(initData);
    return { user: session.user, token: session.token, expiresAt: session.expiresAt || "" };
  }
  resetDemoData() { return this.unavailable<void>("Сброс разрешён только для демонстрационных данных"); }
}
