import { ArrowLeft, Menu, Paperclip, Smartphone } from "lucide-react";
import { LogoMark } from "@/components/common/Logo";
import { VPN_BRAND } from "@/config/brand";

const KEYBOARD = ["Продлить", "QR-код", "Устройства", "Поддержка"];

export function TelegramScreen() {
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 border-b border-border/60 px-3 pb-2.5">
        <ArrowLeft className="size-4 text-primary" />
        <span className="grid size-8 place-items-center rounded-full bg-gradient-to-br from-primary/30 to-secondary/30">
          <LogoMark className="size-5" />
        </span>
        <div className="min-w-0">
          <p className="truncate text-[11px] font-bold">{VPN_BRAND}</p>
          <p className="text-[9px] text-muted-foreground">бот</p>
        </div>
      </div>

      <div className="bg-dots flex min-h-0 flex-1 flex-col gap-2 overflow-hidden px-3 py-3">
        <div className="ml-auto rounded-2xl rounded-br-md bg-primary px-3 py-1.5 text-[10px] font-semibold text-primary-foreground">/status</div>
        <div className="max-w-[88%] rounded-2xl rounded-bl-md border border-border/60 bg-card px-3 py-2 text-[10px] leading-relaxed">
          Подписка <b>TEA PLUS · 3 мес</b> активна до <b>14 марта</b>. Подключено устройств: 2 из 3.
          <span className="mt-1 block text-right text-[8px] text-muted-foreground">12:04</span>
        </div>
        <div className="grid max-w-[88%] grid-cols-2 gap-1">
          {KEYBOARD.map((k) => (
            <span key={k} className="rounded-lg bg-primary/10 py-1.5 text-center text-[9px] font-semibold text-primary">{k}</span>
          ))}
        </div>

        <div className="mt-1 rounded-2xl border border-secondary/30 bg-card p-3 shadow-[0_10px_30px_-12px_var(--glow-lime)]">
          <div className="flex items-center justify-between">
            <p className="text-[10px] font-bold">Мини-приложение</p>
            <span className="text-[8px] font-bold uppercase tracking-wider text-warning">Демо</span>
          </div>
          <div className="mt-2.5 flex items-end justify-between">
            <div>
              <p className="font-display text-xl font-bold leading-none">62</p>
              <p className="mt-1 text-[9px] text-muted-foreground">дня осталось</p>
            </div>
            <div className="flex items-end gap-1">
              {[40, 64, 52, 78, 60, 88, 70].map((h, i) => (
                <span key={i} className="w-1.5 rounded-full bg-gradient-to-t from-secondary/40 to-primary" style={{ height: `${h * 0.32}px` }} />
              ))}
            </div>
          </div>
          <div className="mt-2.5 flex items-center gap-1.5 rounded-lg bg-muted/70 px-2 py-1.5 text-[9px]">
            <Smartphone className="size-3 text-primary" /> iPhone · Happ · активно
          </div>
        </div>
      </div>

      <div className="flex items-center gap-2 border-t border-border/60 px-3 py-2">
        <span className="flex items-center gap-1 rounded-lg bg-primary px-2 py-1 text-[9px] font-bold text-primary-foreground">
          <Menu className="size-3" /> Меню
        </span>
        <span className="flex-1 text-[10px] text-muted-foreground">Сообщение</span>
        <Paperclip className="size-3.5 text-muted-foreground" />
      </div>
    </div>
  );
}
