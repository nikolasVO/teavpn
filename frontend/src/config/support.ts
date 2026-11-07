import { BookOpen, CreditCard, Settings2, WifiOff, type LucideIcon } from "lucide-react";
import { SUPPORT_TELEGRAM_URL, VPN_BRAND } from "@/config/brand";
import type { SupportTopicId, TicketStatus } from "@/types";

// Часы работы поддержки по Москве (часы 0–24)
export const SUPPORT_HOURS_RANGE = { start: 10, end: 22, timeZone: "Europe/Moscow" } as const;
const hh = (h: number) => `${String(h).padStart(2, "0")}:00`;
export const SUPPORT_START_LABEL = `${hh(SUPPORT_HOURS_RANGE.start)} МСК`;
export const SUPPORT_END_LABEL = `${hh(SUPPORT_HOURS_RANGE.end)} МСК`;
export const SUPPORT_HOURS = `Ежедневно ${hh(SUPPORT_HOURS_RANGE.start)}–${hh(SUPPORT_HOURS_RANGE.end)} МСК`;
export const SUPPORT_OFFLINE_TEXT = `Сейчас мы не на связи. Ответим с ${SUPPORT_START_LABEL} — сообщение можно оставить, оно встанет в очередь`;
export const SUPPORT_ONLINE_TEXT = `На связи · до ${SUPPORT_END_LABEL}`;
export const TICKET_DOWN_REASONS = ["Проблема не решена", "Долго отвечали", "Непонятный ответ", "Другое"];
export const ARTICLE_DOWN_REASONS = ["Не нашёл ответ", "Устарело", "Сложно понять", "Не сработало"];
export const SUPPORT_QUEUE_NOTE = "Ответим в порядке живой очереди";
const HOURS_INLINE = SUPPORT_HOURS.charAt(0).toLowerCase() + SUPPORT_HOURS.slice(1);

export interface SupportTopic {
  id: SupportTopicId;
  title: string;
  icon: LucideIcon;
  hint: string;
  kb: string[];
}

export const SUPPORT_TOPICS: SupportTopic[] = [
  { id: "vpn", title: "Не работает VPN", icon: WifiOff, hint: "Не подключается, обрывается, низкая скорость", kb: ["vpn-not-connecting", "update-subscription", "slow-speed"] },
  { id: "pay", title: "Проблемы с оплатой", icon: CreditCard, hint: "Оплата прошла, а подписки нет; продление", kb: ["payment-no-subscription", "how-to-renew", "auto-renew"] },
  { id: "setup", title: "Помогите настроить", icon: Settings2, hint: "Приложения, ссылка и QR-код, устройства", kb: ["import-link-qr", "setup-happ", "add-device"] },
];

export const KB_ENTRY = { title: "База знаний", botLabel: "📚 База знаний", icon: BookOpen, hint: "Ответы на частые вопросы" };

export const getSupportTopic = (id: string | undefined): SupportTopic | undefined => SUPPORT_TOPICS.find((t) => t.id === id);

export type SupportTier = "std" | "vip";

// Payload для https://t.me/<bot>?start=<payload>: только [A-Za-z0-9_-], не длиннее 64 символов
export const buildSupportPayload = (topic: SupportTopicId | "kb", tier: SupportTier, ref?: string): string => {
  const parts: string[] = ["sup", topic, tier];
  const cleanRef = ref ? ref.replace(/[^A-Za-z0-9-]/g, "").slice(0, 24) : "";
  if (cleanRef) parts.push(cleanRef);
  return parts.join("_").slice(0, 64);
};

export const supportDeepLink = (topic: SupportTopicId | "kb", tier: SupportTier, ref?: string): string =>
  `${SUPPORT_TELEGRAM_URL}?start=${buildSupportPayload(topic, tier, ref)}`;

export const TICKET_STATUS_META: Record<TicketStatus, { label: string; cls: string }> = {
  open: { label: "Открыто", cls: "bg-primary/10 text-primary" },
  in_progress: { label: "В работе", cls: "bg-warning/10 text-warning" },
  resolved: { label: "Решено", cls: "bg-success/10 text-success" },
};

export const SUPPORT_GREETING = `Здравствуйте! Это поддержка ${VPN_BRAND}. Мы работаем ${HOURS_INLINE} и отвечаем в порядке живой очереди — VIP-обращения в приоритете.`;
export const SUPPORT_ASK = "Опишите вашу проблему, и мы вам поможем";
export const supportTopicLine = (title: string): string => `Тема: ${title}`;
export const supportAutoReply = (number: string, offline = false): string =>
  offline
    ? `Обращение #${number} создано. Сейчас мы не на связи — ответим с ${SUPPORT_START_LABEL}. Обращение уже в очереди, VIP-обращения обрабатываются в приоритетном порядке.`
    : `Обращение #${number} создано. Оператор ответит в рабочее время (${HOURS_INLINE}) — VIP-обращения обрабатываются в приоритетном порядке.`;
