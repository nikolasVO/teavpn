import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Clock, Crown, MessageCircle, Send, Sparkles } from "lucide-react";
import { QuickAnswers, TopicPicker } from "./SupportTopics";
import { SUPPORT_HOURS, SUPPORT_QUEUE_NOTE, supportDeepLink, type SupportTopic } from "@/config/support";
import { telegram } from "@/telegram";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { Button } from "@/components/ui/button";
import { CONTACTS, SUPPORT_TELEGRAM_URL } from "@/config/brand";
import { STORAGE_KEYS } from "@/config/app";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { hasActiveVip } from "@/lib/vip";
import { cn } from "@/lib/utils";

type Tier = "standard" | "vip";

const readPreview = (): Tier | null => {
  const v = localStorage.getItem(STORAGE_KEYS.supportPreview);
  return v === "standard" || v === "vip" ? v : null;
};

// Доступ к чату поддержки в кабинете: только активный VIP тариф (в демо можно переключить просмотр)
export function useSupportTier() {
  const { service, demoMode } = useDemoMode();
  const [actual, setActual] = useState<Tier | null>(null);
  const [preview, setPreviewState] = useState<Tier | null>(readPreview);

  useEffect(() => {
    let alive = true;
    service
      .getSubscriptions()
      .then((subs) => alive && setActual(hasActiveVip(subs) ? "vip" : "standard"))
      .catch(() => alive && setActual("standard"));
    return () => {
      alive = false;
    };
  }, [service]);

  const setPreview = (t: Tier) => {
    localStorage.setItem(STORAGE_KEYS.supportPreview, t);
    setPreviewState(t);
  };
  const tier = demoMode && preview ? preview : actual;
  return { loading: actual === null, tier, setPreview, demoMode };
}

export function SupportPreviewSwitch({ tier, onChange, testId = "support-preview" }: { tier: Tier; onChange: (t: Tier) => void; testId?: string }) {
  return (
    <div data-testid={testId} className="flex flex-wrap items-center gap-2 rounded-2xl border border-dashed border-warning/40 bg-warning/[0.06] px-3 py-2 text-xs">
      <span className="font-semibold text-warning">Демо · Просмотр как:</span>
      <div role="radiogroup" aria-label="Просмотр поддержки как" className="flex gap-1 rounded-full bg-muted/60 p-0.5">
        {(["standard", "vip"] as Tier[]).map((t) => (
          <button
            key={t}
            type="button"
            role="radio"
            aria-checked={tier === t}
            data-testid={`${testId}-${t}`}
            onClick={() => onChange(t)}
            className={cn("min-h-[32px] rounded-full px-3 font-semibold transition-colors", tier === t ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}
          >
            {t === "vip" ? "VIP" : "TEA PLUS"}
          </button>
        ))}
      </div>
    </div>
  );
}

export function VipSupportBadge() {
  return (
    <span data-testid="vip-support-badge" className="inline-flex items-center gap-1.5 rounded-full border border-secondary/40 bg-secondary/10 px-3 py-1 text-xs font-bold text-secondary">
      <Crown className="size-3.5" /> Приоритетная поддержка VIP
    </span>
  );
}

interface StandardSupportProps {
  mode: "site" | "tg";
  vipCta: ReactNode;
  userRef?: string;
}

export function StandardSupport({ mode, vipCta, userRef }: StandardSupportProps) {
  const [topic, setTopic] = useState<SupportTopic | null>(null);
  const tg = mode === "tg";
  const helpBase = tg ? "/tg/help" : "/help";
  const writeUrl = topic ? supportDeepLink(topic.id, "std", userRef) : SUPPORT_TELEGRAM_URL;
  const openTg = (url: string) => {
    telegram.haptic.impact("light");
    telegram.openTelegramLink(url);
  };
  return (
    <div data-testid="standard-support" className={cn("grid gap-4", !tg && "lg:grid-cols-[1.4fr_1fr] lg:gap-6")}>
      <div data-testid="support-telegram-card" className={cn("glass ring-highlight relative overflow-hidden rounded-3xl", tg ? "p-4" : "p-5 sm:p-7")}>
        <div className="absolute -right-16 -top-16 size-52 rounded-full bg-primary/15 blur-[70px]" />
        <div className="relative flex items-start gap-3">
          <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-[#2AABEE]/15 text-[#2AABEE]"><MessageCircle className="size-6" /></span>
          <div className="min-w-0">
            <h2 className="font-display text-base font-semibold sm:text-lg">Поддержка в Telegram</h2>
            <p data-testid="support-hours" className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1 font-semibold text-foreground"><Clock className="size-3.5 text-primary" /> {SUPPORT_HOURS}</span>
              <span>· {SUPPORT_QUEUE_NOTE}</span>
            </p>
          </div>
        </div>
        <div className="relative mt-5">
          {topic ? (
            <QuickAnswers
              topic={topic}
              articleHref={(slug) => `${helpBase}/${slug}`}
              onBack={() => setTopic(null)}
              writeHref={tg ? undefined : writeUrl}
              onWrite={tg ? () => openTg(writeUrl) : undefined}
            />
          ) : (
            <>
              <p className="mb-3 text-sm text-muted-foreground">Выберите тему обращения:</p>
              <TopicPicker onPick={setTopic} kbHref={helpBase} compact={tg} />
              {tg ? (
                <Button variant="ghost" size="sm" className="mt-3" data-testid="support-telegram-button" onClick={() => openTg(SUPPORT_TELEGRAM_URL)}><Send /> Открыть @{CONTACTS.supportTelegram}</Button>
              ) : (
                <Button asChild variant="ghost" size="sm" className="mt-3" data-testid="support-telegram-button"><a href={SUPPORT_TELEGRAM_URL} target="_blank" rel="noreferrer"><Send /> Открыть @{CONTACTS.supportTelegram}</a></Button>
              )}
            </>
          )}
        </div>
      </div>
      <div data-testid="support-vip-upsell" className={cn("glass flex flex-col rounded-3xl border-secondary/30", tg ? "p-4" : "p-6 sm:p-7")}>
        <span className="inline-flex w-fit items-center gap-1.5 rounded-full bg-secondary/15 px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-secondary"><Sparkles className="size-3" /> VIP</span>
        <h3 className="mt-4 font-display text-base font-semibold">Чат с поддержкой прямо в кабинете — в VIP тарифе</h3>
        <p className="mt-2 flex-1 text-sm text-muted-foreground">Обращения и переписка в личном кабинете, приоритетные ответы и персональный сервер с собственным IP.</p>
        <div className="mt-5">{vipCta}</div>
      </div>
    </div>
  );
}

export function SupportGateLoading() {
  return <LoadingSkeleton count={1} />;
}

export function SiteVipCta() {
  return (
    <Button asChild variant="secondary" className="w-full" data-testid="support-vip-cta">
      <Link to="/vip"><Crown /> Узнать о VIP тарифе</Link>
    </Button>
  );
}
