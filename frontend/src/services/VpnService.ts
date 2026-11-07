import type {
  CreateOrderInput,
  ArticleFeedbackInput,
  ArticleFeedbackStat,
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
  Tariff,
  TelegramAuthResult,
  User,
  UserSettings,
  VipServer,
} from "@/types";

export interface VpnService {
  readonly kind: "mock" | "api";
  getProfile(): Promise<User>;
  getSettings(): Promise<UserSettings>;
  updateSettings(settings: UserSettings): Promise<UserSettings>;
  getTariffs(): Promise<Tariff[]>;
  getSubscriptions(): Promise<Subscription[]>;
  getSubscription(id: string): Promise<Subscription>;
  getSubscriptionLink(id: string): Promise<SubscriptionLink>;
  getSubscriptionQR(id: string): Promise<string>;
  getDevices(): Promise<Device[]>;
  getDeviceUsage(): Promise<DeviceUsage>;
  addDevice(input: DeviceInput): Promise<Device>;
  removeDevice(id: string): Promise<void>;
  getVipServers(): Promise<VipServer[]>;
  /** Разовая скидка на возвращение для истёкшей подписки; null — если недоступна */
  getResumeOffer(subscriptionId: string): Promise<ResumeOffer | null>;
  createOrder(input: CreateOrderInput): Promise<Order>;
  createStarsInvoice(orderId: string): Promise<StarsInvoice>;
  getOrder(orderId: string): Promise<Order>;
  payOrder(input: PayOrderInput): Promise<PaymentStatusResult>;
  getPaymentStatus(orderId: string): Promise<PaymentStatusResult>;
  renewSubscription(subscriptionId: string, periodMonths: number): Promise<Order>;
  setAutoRenew(subscriptionId: string, enabled: boolean): Promise<Subscription>;
  getTransactions(): Promise<Payment[]>;
  getSupportTickets(): Promise<SupportTicket[]>;
  getSupportTicket(id: string): Promise<SupportTicket>;
  createSupportTicket(input: CreateSupportTicketInput): Promise<SupportTicket>;
  sendSupportMessage(ticketId: string, text: string): Promise<SupportMessage>;
  rateTicket(ticketId: string, input: TicketFeedbackInput): Promise<SupportTicket>;
  reopenTicket(ticketId: string): Promise<SupportTicket>;
  submitArticleFeedback(slug: string, input: ArticleFeedbackInput): Promise<void>;
  getArticleFeedbackStats(): Promise<ArticleFeedbackStat[]>;
  telegramAuth(initData: string): Promise<TelegramAuthResult>;
  resetDemoData(): Promise<void>;
}
