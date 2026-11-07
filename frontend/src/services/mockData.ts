import { SUPPORT_ASK, SUPPORT_GREETING, supportAutoReply, supportTopicLine } from "@/config/support";
import type { ArticleFeedbackInput, Device, Order, Payment, Subscription, SupportTicket, User, UserSettings, VipServer } from "@/types";

const day = 24 * 60 * 60 * 1000;
export const at = (offsetDays: number): string => new Date(Date.now() + offsetDays * day).toISOString();

export const DEMO_LINK_BASE = "https://demo.invalid/sub/";

export interface MockDb {
  profile: User;
  settings: UserSettings;
  subscriptions: Subscription[];
  devices: Device[];
  vipServers: VipServer[];
  payments: Payment[];
  orders: Order[];
  tickets: SupportTicket[];
  articleVotes: Record<string, ArticleFeedbackInput>;
  pendingChecks: Record<string, number>;
  usedResumeOffers: string[];
}

export const createSeed = (): MockDb => ({
  profile: { id: "demo-user", name: "Демо Пользователь", telegramUsername: "@demo_user", email: "demo@example.com", createdAt: at(-120), isDemo: true },
  settings: {
    name: "Демо Пользователь",
    email: "demo@example.com",
    telegramUsername: "@demo_user",
    telegramLinked: true,
    notifications: { expiry: true, payments: true, news: false },
  },
  subscriptions: [
    { id: "sub-active", tariffId: "standard-3m", tariffName: "TEA PLUS · 3 месяца", category: "standard", status: "active", startedAt: at(-28), expiresAt: at(62), devicesLimit: 3, devicesUsed: 2, serversAvailable: 6, subscriptionUrl: `${DEMO_LINK_BASE}DEMO-7F3A-ACTIVE`, isDemo: true },
    { id: "sub-expiring", tariffId: "standard-1m", tariffName: "TEA PLUS · 1 месяц", category: "standard", status: "expiring", startedAt: at(-27), expiresAt: at(3), devicesLimit: 3, devicesUsed: 1, serversAvailable: 6, subscriptionUrl: `${DEMO_LINK_BASE}DEMO-91BC-SOON`, isDemo: true },
    { id: "sub-expired", tariffId: "standard-1m", tariffName: "TEA PLUS · 1 месяц", category: "standard", status: "expired", startedAt: at(-70), expiresAt: at(-10), devicesLimit: 3, devicesUsed: 0, serversAvailable: 0, subscriptionUrl: `${DEMO_LINK_BASE}DEMO-22D0-EXPIRED`, isDemo: true },
    { id: "sub-pending", tariffId: "vip-personal", tariffName: "VIP тариф", category: "vip", status: "pending", startedAt: null, expiresAt: null, devicesLimit: 5, devicesUsed: 0, serversAvailable: 1, subscriptionUrl: `${DEMO_LINK_BASE}DEMO-5E77-PENDING`, isDemo: true },
  ],
  devices: [
    { id: "dev-1", name: "iPhone", type: "phone", platform: "ios", appName: "Happ", addedAt: at(-27), lastActiveAt: at(0) },
    { id: "dev-2", name: "Рабочий ноутбук", type: "computer", platform: "windows", appName: "Hiddify", addedAt: at(-20), lastActiveAt: at(-1) },
    { id: "dev-3", name: "iPad", type: "tablet", platform: "ios", appName: "Streisand", addedAt: at(-6), lastActiveAt: at(-3) },
  ],
  vipServers: [
    { id: "vps-1", plan: "personal", locationId: "nl", country: "Нидерланды", city: "Амстердам", ip: "203.0.113.24", status: "online", rentedUntil: at(45), connectionsCount: 2, devicesLimit: 5, isDemo: true },
  ],
  payments: [
    { id: "pay-1", orderId: "ord-1001", amount: 1200, currency: "RUB", method: "sbp", status: "success", description: "TEA PLUS · 3 месяца", createdAt: at(-28) },
    { id: "pay-2", orderId: "ord-1002", amount: 450, currency: "RUB", method: "card_mir", status: "success", description: "TEA PLUS · 1 месяц", createdAt: at(-27) },
    { id: "pay-3", orderId: "ord-1003", amount: 5000, currency: "RUB", method: "card_mir", status: "failed", description: "VIP тариф", createdAt: at(-5) },
    { id: "pay-4", orderId: "ord-1004", amount: 5000, currency: "RUB", method: "sbp", status: "pending", description: "VIP тариф", createdAt: at(-1) },
    { id: "pay-5", orderId: "ord-1005", amount: 340, currency: "XTR", method: "telegram_stars", status: "success", description: "TEA PLUS · 1 месяц", createdAt: at(-70) },
  ],
  orders: [],
  tickets: [
    {
      id: "tkt-2",
      number: "VT-1025",
      topic: "vpn",
      subject: "Не работает VPN",
      status: "in_progress",
      priority: "vip",
      createdAt: at(-1),
      updatedAt: at(-0.9),
      messages: [
        { id: "m-4", author: "support", text: SUPPORT_GREETING, createdAt: at(-1) },
        { id: "m-5", author: "support", text: supportTopicLine("Не работает VPN"), createdAt: at(-1) },
        { id: "m-6", author: "support", text: SUPPORT_ASK, createdAt: at(-1) },
        { id: "m-7", author: "user", text: "Вечером на домашнем Wi‑Fi пропадает подключение, на мобильном всё работает.", createdAt: at(-1) },
        { id: "m-8", author: "support", text: supportAutoReply("VT-1025"), createdAt: at(-1) },
        { id: "m-9", author: "support", text: "Взяли в работу. Пожалуйста, обновите подписку в приложении и попробуйте локацию Нидерланды — напишите, помогло ли.", createdAt: at(-0.9) },
      ],
    },
    {
      id: "tkt-1",
      number: "VT-1024",
      topic: "setup",
      subject: "Помогите настроить",
      status: "resolved",
      priority: "vip",
      createdAt: at(-4),
      updatedAt: at(-3),
      messages: [
        { id: "m-0", author: "support", text: SUPPORT_GREETING, createdAt: at(-4) },
        { id: "m-0b", author: "support", text: supportTopicLine("Помогите настроить"), createdAt: at(-4) },
        { id: "m-0c", author: "support", text: SUPPORT_ASK, createdAt: at(-4) },
        { id: "m-1", author: "user", text: "Здравствуйте! Нажимаю «Открыть в приложении» на iPad, но ничего не происходит.", createdAt: at(-4) },
        { id: "m-2", author: "support", text: "Добрый день! Убедитесь, что приложение установлено, и попробуйте добавить ссылку вручную через «+».", createdAt: at(-3.9) },
        { id: "m-3", author: "user", text: "Получилось, спасибо!", createdAt: at(-3) },
      ],
    },
  ],
  articleVotes: {},
  pendingChecks: {},
  usedResumeOffers: [],
});

// Демо-статистика отзывов по статьям базы знаний
export const ARTICLE_FEEDBACK_SEED: Record<string, { up: number; down: number; reasons: Record<string, number> }> = {
  "vpn-not-connecting": { up: 41, down: 9, reasons: { "Не сработало": 6, "Не нашёл ответ": 3 } },
  "update-subscription": { up: 27, down: 2, reasons: { "Сложно понять": 2 } },
  "slow-speed": { up: 14, down: 11, reasons: { "Не сработало": 7, "Не нашёл ответ": 4 } },
  "payment-no-subscription": { up: 18, down: 5, reasons: { "Не нашёл ответ": 3, "Сложно понять": 2 } },
  "how-to-renew": { up: 22, down: 1, reasons: { "Устарело": 1 } },
  "auto-renew": { up: 9, down: 6, reasons: { "Сложно понять": 4, "Устарело": 2 } },
  "payment-methods": { up: 12, down: 2, reasons: { "Не нашёл ответ": 2 } },
  "add-device": { up: 16, down: 3, reasons: { "Сложно понять": 3 } },
  "import-link-qr": { up: 24, down: 4, reasons: { "Не сработало": 3, "Сложно понять": 1 } },
  "setup-happ": { up: 31, down: 5, reasons: { "Устарело": 3, "Не сработало": 2 } },
  "setup-hiddify": { up: 13, down: 4, reasons: { "Устарело": 2, "Сложно понять": 2 } },
  "setup-v2rayng": { up: 6, down: 7, reasons: { "Устарело": 4, "Сложно понять": 3 } },
};
