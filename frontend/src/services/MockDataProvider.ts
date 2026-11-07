import { ALL_TARIFFS, STANDARD_LOCATIONS, VIP_LOCATIONS, applyResumeDiscount, getTariffById, orderAmount, resumeDiscount, starsAmount, vipPlanIdFromTariff } from "@/config/pricing";
import { isExpiredSub } from "@/lib/subscription";
import { VPN_BRAND } from "@/config/brand";
import { SUPPORT_ASK, SUPPORT_GREETING, getSupportTopic, supportAutoReply, supportTopicLine } from "@/config/support";
import type {
  ArticleFeedbackInput,
  ArticleFeedbackStat,
  CreateOrderInput,
  CreateSupportTicketInput,
  TicketFeedbackInput,
  Device,
  DeviceInput,
  DeviceUsage,
  Order,
  ResumeOffer,
  PayOrderInput,
  Payment,
  PaymentStatusResult,
  StarsInvoice,
  Subscription,
  SubscriptionLink,
  SupportMessage,
  SupportTicket,
  UserSettings,
} from "@/types";
import type { VpnService } from "./VpnService";
import { DomainError, NotFoundError } from "./errors";
import { ARTICLE_FEEDBACK_SEED, DEMO_LINK_BASE, at, createSeed, type MockDb } from "./mockData";
import { HELP_ARTICLES } from "@/content/help";
import { isSupportOnline } from "@/lib/supportHours";

const STORAGE_KEY = "vpnbrand:mock-db:v9";
const MONTH_DAYS = 30;

const clone = <T>(v: T): T => (v === undefined ? v : (JSON.parse(JSON.stringify(v)) as T));
const respond = <T>(value: T, ms = 380): Promise<T> => new Promise((r) => setTimeout(() => r(clone(value)), ms));
const rid = (): string => Math.random().toString(36).slice(2, 8).toUpperCase();
const now = (): string => new Date().toISOString();

export class MockDataProvider implements VpnService {
  readonly kind = "mock" as const;
  private db: MockDb;

  constructor() {
    const saved = typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
    this.db = saved ? (JSON.parse(saved) as MockDb) : createSeed();
  }

  private save(): void {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(this.db));
  }

  private sub(id: string): Subscription {
    const s = this.db.subscriptions.find((x) => x.id === id);
    if (!s) throw new NotFoundError("Подписка", id);
    return s;
  }

  private order(id: string): Order {
    const o = this.db.orders.find((x) => x.id === id);
    if (!o) throw new NotFoundError("Заказ", id);
    return o;
  }

  private fulfil(order: Order): void {
    order.status = "paid";
    const tariff = getTariffById(order.tariffId);
    if (!tariff) return;
    if (order.renewSubscriptionId) {
      const s = this.sub(order.renewSubscriptionId);
      if (order.offerId && !this.db.usedResumeOffers.includes(s.id)) this.db.usedResumeOffers.push(s.id);
      const base = Math.max(Date.now(), s.expiresAt ? new Date(s.expiresAt).getTime() : 0);
      s.expiresAt = new Date(base + order.periodMonths * MONTH_DAYS * 86_400_000).toISOString();
      s.startedAt = s.startedAt ?? now();
      s.status = "active";
      order.subscriptionId = s.id;
      return;
    }
    const extraDevices = order.vip?.optionIds.includes("extra-devices") ? 3 : 0;
    const sub: Subscription = {
      id: `sub-${rid().toLowerCase()}`,
      tariffId: tariff.id,
      tariffName: tariff.category === "vip" ? `${tariff.name} · ${order.periodMonths} мес` : tariff.name,
      category: tariff.category,
      status: "active",
      startedAt: now(),
      expiresAt: at(order.periodMonths * MONTH_DAYS),
      devicesLimit: tariff.devicesLimit + extraDevices,
      devicesUsed: 0,
      serversAvailable: tariff.category === "vip" ? 1 : STANDARD_LOCATIONS.length,
      subscriptionUrl: `${DEMO_LINK_BASE}DEMO-${rid()}-${rid()}`,
      isDemo: true,
    };
    this.db.subscriptions.unshift(sub);
    order.subscriptionId = sub.id;
    if (tariff.category === "vip") {
      const loc = VIP_LOCATIONS.find((l) => l.id === order.vip?.locationId) ?? VIP_LOCATIONS[0];
      this.db.vipServers.unshift({
        id: `vps-${rid().toLowerCase()}`,
        plan: vipPlanIdFromTariff(tariff.id),
        locationId: loc.id,
        country: loc.country,
        city: loc.city,
        ip: `203.0.113.${10 + Math.floor(Math.random() * 200)}`,
        status: "provisioning",
        rentedUntil: sub.expiresAt ?? now(),
        connectionsCount: 0,
        devicesLimit: sub.devicesLimit,
        isDemo: true,
      });
    }
  }

  private setPaymentStatus(orderId: string, status: Payment["status"]): void {
    const p = this.db.payments.find((x) => x.orderId === orderId);
    if (p) p.status = status;
  }

  getProfile() { return respond(this.db.profile); }
  getSettings() { return respond(this.db.settings); }

  updateSettings(settings: UserSettings) {
    this.db.settings = clone(settings);
    this.db.profile = { ...this.db.profile, name: settings.name, email: settings.email, telegramUsername: settings.telegramLinked ? settings.telegramUsername : undefined };
    this.save();
    return respond(this.db.settings, 500);
  }

  getTariffs() { return respond(ALL_TARIFFS); }
  getSubscriptions() { return respond(this.db.subscriptions); }
  async getSubscription(id: string) { return respond(this.sub(id)); }

  async setAutoRenew(id: string, enabled: boolean) {
    const s = this.sub(id);
    if (s.status === "expired" || s.status === "pending") throw new DomainError("Автопродление доступно только для действующей подписки");
    s.autoRenew = enabled;
    this.save();
    return respond(s, 300);
  }

  async getSubscriptionLink(id: string) {
    const s = this.sub(id);
    const link: SubscriptionLink = { subscriptionId: s.id, url: s.subscriptionUrl, qrValue: s.subscriptionUrl, name: `${VPN_BRAND} Демо`, isDemo: true };
    return respond(link);
  }

  async getSubscriptionQR(id: string) { return respond(this.sub(id).subscriptionUrl); }

  getDevices() { return respond(this.db.devices); }

  private usage(): DeviceUsage {
    const limit = this.db.subscriptions
      .filter((s) => s.status === "active" || s.status === "expiring")
      .reduce((sum, s) => sum + s.devicesLimit, 0);
    return { used: this.db.devices.length, limit };
  }

  getDeviceUsage() { return respond(this.usage()); }

  async addDevice(input: DeviceInput) {
    const u = this.usage();
    if (u.used >= u.limit) throw new DomainError("Достигнут лимит устройств");
    const device: Device = { id: `dev-${rid().toLowerCase()}`, name: input.name.trim(), type: input.type, platform: input.platform, addedAt: now(), lastActiveAt: now() };
    this.db.devices.push(device);
    this.save();
    return respond(device);
  }

  async removeDevice(id: string) {
    this.db.devices = this.db.devices.filter((d) => d.id !== id);
    this.save();
    return respond(undefined);
  }

  getVipServers() { return respond(this.db.vipServers); }

  private resumeOffer(s: Subscription): ResumeOffer | null {
    if (!isExpiredSub(s) || this.db.usedResumeOffers.includes(s.id)) return null;
    return { id: `resume-${s.id}`, subscriptionId: s.id, percent: resumeDiscount.percent, label: resumeDiscount.label };
  }

  async getResumeOffer(subscriptionId: string) { return respond(this.resumeOffer(this.sub(subscriptionId)), 150); }

  async createOrder(input: CreateOrderInput) {
    const tariff = getTariffById(input.tariffId);
    if (!tariff) throw new NotFoundError("Тариф", input.tariffId);
    const renewed = input.renewSubscriptionId ? this.sub(input.renewSubscriptionId) : undefined;
    const offer = input.offerId && renewed ? this.resumeOffer(renewed) : null;
    if (input.offerId && offer?.id !== input.offerId) throw new DomainError("Скидка на возвращение уже использована или недоступна");
    const full = input.currency === "XTR" ? starsAmount(tariff, input.periodMonths) : orderAmount(tariff, input.periodMonths, input.vip);
    const order: Order = {
      id: `ord-demo-${rid().toLowerCase()}`,
      kind: renewed ? "renewal" : "new",
      tariffId: tariff.id,
      tariffName: renewed ? `Продление: ${renewed.tariffName}` : tariff.name,
      periodMonths: input.periodMonths,
      amount: offer ? applyResumeDiscount(full, offer.percent) : full,
      ...(offer && { offerId: offer.id, discountPercent: offer.percent, originalAmount: full }),
      currency: input.currency ?? "RUB",
      status: "awaiting_payment",
      paymentMethod: input.paymentMethod,
      vip: input.vip,
      renewSubscriptionId: renewed?.id,
      createdAt: now(),
    };
    this.db.orders.push(order);
    this.save();
    return respond(order, 250);
  }

  async getOrder(orderId: string) { return respond(this.order(orderId)); }

  async createStarsInvoice(orderId: string) {
    const order = this.order(orderId);
    const invoice: StarsInvoice = { orderId, invoiceLink: `https://t.me/$demo-invoice-${orderId}`, amount: order.amount, currency: "XTR", isDemo: true };
    return respond(invoice, 300);
  }

  async payOrder({ orderId, method, demoOutcome = "success" }: PayOrderInput) {
    const order = this.order(orderId);
    order.paymentMethod = method;
    this.db.payments.unshift({ id: `pay-${rid().toLowerCase()}`, orderId, amount: order.amount, currency: order.currency, method, status: demoOutcome, description: order.tariffName, createdAt: now() });
    if (demoOutcome === "success") this.fulfil(order);
    else if (demoOutcome === "failed") order.status = "failed";
    else this.db.pendingChecks[orderId] = 0;
    this.save();
    const result: PaymentStatusResult = { orderId, status: demoOutcome, updatedAt: now() };
    return respond(result, 1400);
  }

  async getPaymentStatus(orderId: string) {
    const order = this.order(orderId);
    let status: PaymentStatusResult["status"] = order.status === "paid" ? "success" : order.status === "failed" ? "failed" : "pending";
    if (status === "pending") {
      const checks = (this.db.pendingChecks[orderId] ?? 0) + 1;
      this.db.pendingChecks[orderId] = checks;
      if (checks >= 2) {
        this.fulfil(order);
        this.setPaymentStatus(orderId, "success");
        status = "success";
      }
      this.save();
    }
    const result: PaymentStatusResult = { orderId, status, updatedAt: now() };
    return respond(result, 900);
  }

  async renewSubscription(subscriptionId: string, periodMonths: number) {
    const s = this.sub(subscriptionId);
    const tariffId = s.category === "vip" ? s.tariffId : `standard-${periodMonths}m`;
    return this.createOrder({ tariffId, periodMonths, renewSubscriptionId: s.id });
  }

  getTransactions() { return respond(this.db.payments); }
  getSupportTickets() { return respond(this.db.tickets); }

  async getSupportTicket(id: string) {
    const t = this.db.tickets.find((x) => x.id === id);
    if (!t) throw new NotFoundError("Обращение", id);
    return respond(t);
  }

  createSupportTicket(input: CreateSupportTicketInput) {
    const ts = now();
    const topic = getSupportTopic(input.topic);
    const number = `VT-${1024 + this.db.tickets.length}`;
    const msg = (author: "user" | "support", text: string) => ({ id: `m-${rid()}`, author, text, createdAt: ts });
    const ticket: SupportTicket = {
      id: `tkt-${rid().toLowerCase()}`,
      number,
      topic: input.topic,
      subject: topic?.title ?? "Обращение",
      status: "open",
      priority: "vip",
      createdAt: ts,
      updatedAt: ts,
      messages: [
        msg("support", SUPPORT_GREETING),
        msg("support", supportTopicLine(topic?.title ?? "Другое")),
        msg("support", SUPPORT_ASK),
        msg("user", input.message.trim()),
        msg("support", supportAutoReply(number, !isSupportOnline())),
      ],
    };
    this.db.tickets.unshift(ticket);
    this.save();
    return respond(ticket);
  }

  async rateTicket(id: string, input: TicketFeedbackInput) {
    const t = this.ticket(id);
    if (t.feedback) throw new DomainError("Оценка уже выставлена");
    if (t.status !== "resolved") throw new DomainError("Оценить можно только решённое обращение");
    t.feedback = { rating: input.rating, reasons: input.reasons ?? [], comment: input.comment?.trim() || undefined, ratedAt: now() };
    this.save();
    return respond(t, 300);
  }

  async reopenTicket(id: string) {
    const t = this.ticket(id);
    const ts = now();
    t.status = "open";
    t.updatedAt = ts;
    t.messages.push({ id: `m-${rid()}`, author: "system", text: "Обращение открыто заново. Оператор вернётся к нему в ближайшее время.", createdAt: ts });
    this.save();
    return respond(t, 300);
  }

  async submitArticleFeedback(slug: string, input: ArticleFeedbackInput) {
    this.db.articleVotes = { ...(this.db.articleVotes ?? {}), [slug]: input };
    this.save();
    return respond(undefined, 250);
  }

  async getArticleFeedbackStats() {
    const votes = this.db.articleVotes ?? {};
    const stats: ArticleFeedbackStat[] = HELP_ARTICLES.map((a) => {
      const seed = ARTICLE_FEEDBACK_SEED[a.slug] ?? { up: 0, down: 0, reasons: {} };
      const vote = votes[a.slug];
      const reasons: Record<string, number> = { ...seed.reasons };
      vote?.reasons?.forEach((r) => (reasons[r] = (reasons[r] ?? 0) + 1));
      const up = seed.up + (vote?.helpful ? 1 : 0);
      const down = seed.down + (vote && !vote.helpful ? 1 : 0);
      const total = up + down;
      return {
        slug: a.slug,
        title: a.title,
        up,
        down,
        helpfulPct: total ? Math.round((up / total) * 100) : null,
        topReasons: Object.entries(reasons).map(([reason, count]) => ({ reason, count })).sort((x, y) => y.count - x.count).slice(0, 3),
      };
    });
    return respond(stats.sort((x, y) => (x.helpfulPct ?? 101) - (y.helpfulPct ?? 101)));
  }

  private ticket(id: string): SupportTicket {
    const t = this.db.tickets.find((x) => x.id === id);
    if (!t) throw new NotFoundError("Обращение", id);
    return t;
  }

  async sendSupportMessage(ticketId: string, text: string) {
    const t = this.db.tickets.find((x) => x.id === ticketId);
    if (!t) throw new NotFoundError("Обращение", ticketId);
    const msg: SupportMessage = { id: `m-${rid()}`, author: "user", text: text.trim(), createdAt: now() };
    t.messages.push(msg);
    t.status = "open";
    t.updatedAt = msg.createdAt;
    this.save();
    return respond(msg, 300);
  }

  telegramAuth(_initData: string) {
    return respond({ user: this.db.profile, token: "demo-token", expiresAt: new Date(Date.now() + 3600_000).toISOString() });
  }

  resetDemoData() {
    this.db = createSeed();
    this.save();
    return respond(undefined, 200);
  }
}
