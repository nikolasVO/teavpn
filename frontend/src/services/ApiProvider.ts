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
import type { VpnService } from "./VpnService";
import { NotConnectedError } from "./errors";

// TODO(client devs): реализовать вызовы реального API по контрактам из INTEGRATION.md (фаза 3)
export class ApiProvider implements VpnService {
  readonly kind = "api" as const;

  constructor(private readonly baseUrl: string) {}

  private nc<T>(operation: string): Promise<T> {
    return Promise.reject(new NotConnectedError(`${operation} (${this.baseUrl || "URL не задан"})`));
  }

  getProfile() { return this.nc<User>("getProfile"); }
  getSettings() { return this.nc<UserSettings>("getSettings"); }
  updateSettings(_s: UserSettings) { return this.nc<UserSettings>("updateSettings"); }
  getTariffs() { return this.nc<Tariff[]>("getTariffs"); }
  getSubscriptions() { return this.nc<Subscription[]>("getSubscriptions"); }
  getSubscription(_id: string) { return this.nc<Subscription>("getSubscription"); }
  getSubscriptionLink(_id: string) { return this.nc<SubscriptionLink>("getSubscriptionLink"); }
  getSubscriptionQR(_id: string) { return this.nc<string>("getSubscriptionQR"); }
  getDevices() { return this.nc<Device[]>("getDevices"); }
  getDeviceUsage() { return this.nc<DeviceUsage>("getDeviceUsage"); }
  addDevice(_input: DeviceInput) { return this.nc<Device>("addDevice"); }
  removeDevice(_id: string) { return this.nc<void>("removeDevice"); }
  getVipServers() { return this.nc<VipServer[]>("getVipServers"); }
  getResumeOffer(_subscriptionId: string) { return this.nc<ResumeOffer | null>("getResumeOffer"); }
  createOrder(_input: CreateOrderInput) { return this.nc<Order>("createOrder"); }
  createStarsInvoice(_orderId: string) { return this.nc<StarsInvoice>("createStarsInvoice"); }
  getOrder(_orderId: string) { return this.nc<Order>("getOrder"); }
  payOrder(_input: PayOrderInput) { return this.nc<PaymentStatusResult>("payOrder"); }
  getPaymentStatus(_orderId: string) { return this.nc<PaymentStatusResult>("getPaymentStatus"); }
  renewSubscription(_id: string, _periodMonths: number) { return this.nc<Order>("renewSubscription"); }
  setAutoRenew(_id: string, _enabled: boolean) { return this.nc<Subscription>("setAutoRenew"); }
  getTransactions() { return this.nc<Payment[]>("getTransactions"); }
  getSupportTickets() { return this.nc<SupportTicket[]>("getSupportTickets"); }
  getSupportTicket(_id: string) { return this.nc<SupportTicket>("getSupportTicket"); }
  createSupportTicket(_input: CreateSupportTicketInput) { return this.nc<SupportTicket>("createSupportTicket"); }
  sendSupportMessage(_ticketId: string, _text: string) { return this.nc<SupportMessage>("sendSupportMessage"); }
  rateTicket(_ticketId: string, _input: TicketFeedbackInput) { return this.nc<SupportTicket>("rateTicket"); }
  reopenTicket(_ticketId: string) { return this.nc<SupportTicket>("reopenTicket"); }
  submitArticleFeedback(_slug: string, _input: ArticleFeedbackInput) { return this.nc<void>("submitArticleFeedback"); }
  getArticleFeedbackStats() { return this.nc<ArticleFeedbackStat[]>("getArticleFeedbackStats"); }
  telegramAuth(_initData: string) { return this.nc<TelegramAuthResult>("telegramAuth"); }
  resetDemoData() { return this.nc<void>("resetDemoData"); }
}
