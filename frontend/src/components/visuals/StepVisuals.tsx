import { QRCodeSVG } from "qrcode.react";
import { Check, Copy } from "lucide-react";
import { formatPrice, STANDARD_TARIFFS } from "@/config/pricing";
import { cn } from "@/lib/utils";

const frame = "relative h-[200px] overflow-hidden rounded-2xl border border-border/70 bg-[var(--phone-screen)] p-4";

export function StepTariffVisual() {
  return (
    <div className={frame}>
      <div className="space-y-2">
        {STANDARD_TARIFFS.map((t) => (
          <div
            key={t.id}
            className={cn(
              "flex items-center justify-between rounded-xl border px-3 py-2.5 text-xs",
              t.recommended ? "border-primary/60 bg-primary/10" : "border-border/70 bg-card/50",
            )}
          >
            <span className="flex items-center gap-2 font-semibold">
              <span className={cn("grid size-4 place-items-center rounded-full border", t.recommended ? "border-primary bg-primary text-primary-foreground" : "border-border")}>
                {t.recommended && <Check className="size-2.5" strokeWidth={4} />}
              </span>
              {t.periodMonths} мес
            </span>
            <span className="font-display font-bold">{formatPrice(t.price)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function StepLinkVisual() {
  return (
    <div className={cn(frame, "flex items-center gap-4")}>
      <div className="shrink-0 rounded-xl bg-white p-2">
        <QRCodeSVG value="https://demo.invalid/sub/DEMO-7F3A-ACTIVE" size={92} fgColor="#0a0f1e" />
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Ссылка подписки</p>
        <div className="flex items-center gap-2 rounded-lg bg-muted/80 px-2.5 py-2">
          <span className="truncate font-mono text-[10px]">demo.invalid/sub/DEMO-7F3A</span>
          <Copy className="size-3 shrink-0 text-primary" />
        </div>
        <span className="inline-block rounded-full bg-warning/15 px-2 py-0.5 text-[9px] font-bold text-warning">Демо</span>
      </div>
    </div>
  );
}

export function StepAppVisual() {
  return (
    <div className={cn(frame, "flex flex-col justify-center")}>
      <div className="mx-auto w-full max-w-[220px] rounded-2xl border border-border/70 bg-card p-3.5 shadow-xl">
        <div className="flex items-center gap-2.5">
          <span className="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-primary to-secondary font-display text-[10px] font-bold text-primary-foreground">Ha</span>
          <div>
            <p className="text-[11px] font-bold">Добавить подписку?</p>
            <p className="text-[9px] text-muted-foreground">Импорт из ссылки</p>
          </div>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-1.5 text-[10px] font-semibold">
          <span className="rounded-lg bg-muted py-1.5 text-center">Отмена</span>
          <span className="rounded-lg bg-primary py-1.5 text-center text-primary-foreground">Добавить</span>
        </div>
      </div>
      <div className="mx-auto mt-3 flex items-center gap-1.5 rounded-full bg-success/15 px-3 py-1 text-[10px] font-semibold text-success">
        <Check className="size-3" strokeWidth={3} /> Подписка добавлена
      </div>
    </div>
  );
}
