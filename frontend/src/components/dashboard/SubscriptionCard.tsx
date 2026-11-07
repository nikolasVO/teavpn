import { Link } from "react-router-dom";
import { ChevronRight, Copy, PlugZap, QrCode, RefreshCw } from "lucide-react";
import { DemoLabel } from "@/components/common/DemoLabel";
import { StatusIndicator } from "@/components/common/StatusIndicator";
import { ResumeHint } from "@/components/common/ResumeOffer";
import { AutoRenewChip } from "@/components/dashboard/AutoRenew";
import { Button } from "@/components/ui/button";
import { copyToClipboard } from "@/lib/clipboard";
import { cn, daysLeft, formatDate } from "@/lib/utils";
import type { Subscription } from "@/types";
import { canConnect, getEffectiveStatus } from "@/lib/subscription";

export { canConnect } from "@/lib/subscription";

const leftPercent = (s: Subscription): number => {
  if (!s.startedAt || !s.expiresAt) return 0;
  const start = new Date(s.startedAt).getTime();
  const end = new Date(s.expiresAt).getTime();
  return Math.max(0, Math.min(100, ((end - Date.now()) / (end - start)) * 100));
};

interface SubscriptionCardProps {
  subscription: Subscription;
  onShowQr: (s: Subscription) => void;
  onRenew: (s: Subscription) => void;
  hero?: boolean;
}

export function SubscriptionCard({ subscription: s, onShowQr, onRenew, hero }: SubscriptionCardProps) {
  const enabled = canConnect(s);
  const status = getEffectiveStatus(s);
  const expired = status === "expired";
  const id = s.id;
  return (
    <article data-testid={`subscription-card-${id}`} className={cn("glass relative overflow-hidden rounded-3xl p-5 sm:p-7", hero && "ring-highlight", expired && "opacity-90")}>
      {hero && <div className="absolute -right-16 -top-16 size-56 rounded-full bg-primary/15 blur-[70px]" />}
      <div className="relative flex flex-wrap items-center gap-2">
        <span className={cn("rounded-full px-2.5 py-0.5 text-[10px] font-bold tracking-[0.18em]", s.category === "vip" ? "bg-secondary/15 text-secondary" : "bg-primary/10 text-primary")}>
          {s.category === "vip" ? "VIP" : "TEA PLUS"}
        </span>
        <StatusIndicator status={status} testId={`subscription-status-${id}`} />
        <DemoLabel testId={`subscription-demo-${id}`} />
        <AutoRenewChip sub={s} />
      </div>
      <h3 className={cn("relative mt-4 font-semibold", hero ? "text-xl sm:text-2xl" : "text-base sm:text-lg")}>{s.tariffName}</h3>
      <div className="relative mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
        {expired ? (
          <div><p className="text-xs text-muted-foreground">Статус</p><p className="font-semibold text-destructive">Закончилась</p></div>
        ) : (
          <div><p className="text-xs text-muted-foreground">Осталось</p><p className="font-semibold">{s.expiresAt ? `${daysLeft(s.expiresAt)} дн.` : "—"}</p></div>
        )}
        <div><p className="text-xs text-muted-foreground">{expired ? "Дата окончания" : "До"}</p><p className="font-semibold">{s.expiresAt ? formatDate(s.expiresAt) : "после активации"}</p></div>
        <div><p className="text-xs text-muted-foreground">Устройства</p><p className="font-semibold">{s.devicesUsed} из {s.devicesLimit}</p></div>
      </div>
      {s.expiresAt && (
        <div className="relative mt-4 h-1.5 overflow-hidden rounded-full bg-muted">
          <div className={cn("h-full rounded-full", status === "expiring" ? "bg-warning" : "bg-gradient-to-r from-primary to-accent")} style={{ width: `${leftPercent(s)}%` }} />
        </div>
      )}
      {expired && <ResumeHint sub={s} testId={`subscription-resume-hint-${id}`} className="relative mt-4" />}
      <div className="relative mt-5 flex flex-wrap gap-2">
        {expired ? (
          <Button size="sm" data-testid={`subscription-resume-${id}`} onClick={() => onRenew(s)}><RefreshCw /> Возобновить</Button>
        ) : enabled ? (
          <Button asChild size="sm" data-testid={`subscription-connect-${id}`}>
            <Link to={`/dashboard/subscriptions/${id}#connect`}><PlugZap /> Подключить</Link>
          </Button>
        ) : (
          <Button size="sm" variant="outline" disabled data-testid={`subscription-connect-${id}`}><PlugZap /> Подключить</Button>
        )}
        <Button size="sm" variant="outline" data-testid={`subscription-copy-${id}`} onClick={() => copyToClipboard(s.subscriptionUrl)}><Copy /> Скопировать ссылку</Button>
        {!expired && <Button size="sm" variant="outline" disabled={!enabled} data-testid={`subscription-qr-${id}`} onClick={() => onShowQr(s)}><QrCode /> Показать QR-код</Button>}
        {!expired && <Button size="sm" variant="outline" data-testid={`subscription-renew-${id}`} onClick={() => onRenew(s)}><RefreshCw /> Продлить</Button>}
        <Button asChild size="sm" variant="ghost" data-testid={`subscription-details-${id}`}>
          <Link to={`/dashboard/subscriptions/${id}`}>Подробнее <ChevronRight /></Link>
        </Button>
      </div>
    </article>
  );
}
