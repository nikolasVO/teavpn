import { ChevronRight, LifeBuoy, Layers, Home, ShoppingBag, UserRound } from "lucide-react";
import { LogoMark } from "@/components/common/Logo";
import { orbCaption } from "@/components/common/StatusOrb";
import { VPN_BRAND } from "@/config/brand";
import { HERO_DEMO } from "@/config/app";
import { getTariffById } from "@/config/pricing";
import type { Subscription } from "@/types";

// Демо-подписка для макета: срок считается от текущей даты
const heroSub = (): Subscription =>
  ({ id: "hero-demo", status: "active", expiresAt: new Date(Date.now() + HERO_DEMO.daysLeft * 86_400_000).toISOString() }) as Subscription;

// Экран Mini App для макета телефона: индикатор статуса подписки «Активна»
export function HeroScreen() {
  return (
    <div className="relative flex h-full flex-col bg-background px-4 pb-3">
      <div className="flex items-center gap-2 pt-1">
        <LogoMark animated className="size-7" />
        <span className="text-[12px] font-bold">{VPN_BRAND}</span>
        <span className="ml-auto rounded-full bg-warning/15 px-2 py-0.5 text-[9px] font-bold uppercase tracking-wider text-warning">Демо</span>
      </div>
      <p className="mt-4 text-[10px] text-muted-foreground">Ваша подписка</p>
      <p data-testid="hero-tariff-name" className="text-[18px] font-bold leading-tight">{getTariffById(HERO_DEMO.tariffId)?.name}</p>

      <div className="mx-auto mt-5 grid size-[150px] place-items-center rounded-full bg-card">
        <div className="grid size-[126px] place-items-center rounded-full bg-muted">
          <div className="grid size-[100px] place-items-center rounded-full bg-primary text-[#0a111b] shadow-[0_0_60px_-10px_hsl(var(--primary)/0.8)]">
            <svg viewBox="0 0 24 24" className="size-10" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"><path d="M20 6 9 17l-5-5" /></svg>
          </div>
        </div>
      </div>
      <p className="mt-3 text-center text-[16px] font-bold">Активна</p>
      <p data-testid="hero-status-caption" className="text-center text-[10px] text-muted-foreground">{orbCaption(heroSub())}</p>

      <div className="mt-4 flex items-center gap-2.5 rounded-2xl bg-card p-2.5">
        <span className="grid size-8 place-items-center rounded-[9px] bg-muted text-[9px] font-bold">NL</span>
        <div className="min-w-0 flex-1">
          <p className="text-[11px] font-semibold">Нидерланды</p>
          <p className="text-[9px] text-muted-foreground">Амстердам · 2 из 3 устройств</p>
        </div>
        <ChevronRight className="size-3.5 text-muted-foreground" />
      </div>
      <div className="mt-2 flex items-center gap-2.5 rounded-2xl bg-card p-2.5">
        <span className="grid size-8 place-items-center rounded-[9px] bg-muted text-primary"><LifeBuoy className="size-4" /></span>
        <p className="flex-1 text-[11px] font-semibold">Поддержка</p>
        <ChevronRight className="size-3.5 text-muted-foreground" />
      </div>

      <div className="mt-auto grid grid-cols-4 rounded-[16px] bg-card py-2">
        {[{ icon: Home, label: "Главная", on: true }, { icon: ShoppingBag, label: "Тарифы" }, { icon: Layers, label: "Подписка" }, { icon: UserRound, label: "Профиль" }].map(({ icon: Icon, label, on }) => (
          <div key={label} className={`flex flex-col items-center gap-0.5 text-[8px] font-medium ${on ? "text-foreground" : "text-muted-foreground"}`}>
            <Icon className={`size-3.5 ${on ? "text-primary" : ""}`} />
            {label}
          </div>
        ))}
      </div>
    </div>
  );
}
