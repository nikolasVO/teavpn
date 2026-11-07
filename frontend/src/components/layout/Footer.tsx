import { Link } from "react-router-dom";
import { MessageCircle, Send } from "lucide-react";
import { Logo } from "@/components/common/Logo";
import { DemoModeSwitch } from "@/components/common/DemoBadge";
import { CONTACTS, SUPPORT_TELEGRAM_URL, TELEGRAM_BOT_URL, VPN_BRAND } from "@/config/brand";
import { NAV_LINKS } from "./Header";

const LEGAL_LINKS = [
  { to: "/legal/terms", label: "Пользовательское соглашение", id: "terms" },
  { to: "/legal/privacy", label: "Политика конфиденциальности", id: "privacy" },
  { to: "/legal/refund", label: "Условия возврата", id: "refund" },
];

const titleCls = "mb-4 text-xs font-bold uppercase tracking-[0.18em] text-muted-foreground";
const linkCls = "text-sm text-foreground/80 transition-colors hover:text-primary";

export function Footer() {
  return (
    <footer data-testid="site-footer" className="relative z-10 mt-24 border-t border-border/70">
      <div className="container-x grid gap-12 py-14 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr_1.2fr]">
        <div className="max-w-xs">
          <Logo />
          <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
            VPN для ваших устройств: подписки на общие серверы и персональные VIP-серверы с управлением через Telegram.
          </p>
        </div>
        <div>
          <p className={titleCls}>Разделы</p>
          <ul className="space-y-3">
            {NAV_LINKS.map((l) => (
              <li key={l.id}>
                <Link to={l.to} data-testid={`footer-nav-${l.id}`} className={linkCls}>{l.label}</Link>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <p className={titleCls}>Документы</p>
          <ul className="space-y-3">
            {LEGAL_LINKS.map((l) => (
              <li key={l.id}>
                <Link to={l.to} data-testid={`footer-legal-${l.id}`} className={linkCls}>{l.label}</Link>
              </li>
            ))}
            <li>
              <Link to="/brand" data-testid="footer-brand-link" className={linkCls}>Бренд-материалы</Link>
            </li>
          </ul>
        </div>
        <div>
          <p className={titleCls}>Поддержка</p>
          <ul className="space-y-3">
            <li>
              <a href={SUPPORT_TELEGRAM_URL} target="_blank" rel="noreferrer" data-testid="footer-support-telegram" className={`${linkCls} inline-flex items-center gap-2`}>
                <MessageCircle className="size-4 text-primary" /> Поддержка @{CONTACTS.supportTelegram}
              </a>
            </li>
            <li>
              <a href={TELEGRAM_BOT_URL} target="_blank" rel="noreferrer" data-testid="footer-bot-link" className={`${linkCls} inline-flex items-center gap-2`}>
                <Send className="size-4 text-primary" /> Бот @{CONTACTS.botUsername}
              </a>
            </li>
            <li>
              <Link to="/tg" data-testid="footer-miniapp-link" className={`${linkCls} inline-flex items-center gap-2`}>
                <Send className="size-4 text-secondary" /> Демо Mini App
              </Link>
            </li>
          </ul>
          <div className="glass mt-6 rounded-2xl p-4">
            <DemoModeSwitch testId="footer-demo-switch" />
          </div>
        </div>
      </div>
      <div className="border-t border-border/60">
        <div className="container-x flex flex-col gap-2 py-6 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <span>© {new Date().getFullYear()} {VPN_BRAND}. Все права защищены.</span>
          <span>Цены и данные на сайте носят демонстрационный характер.</span>
        </div>
      </div>
    </footer>
  );
}
