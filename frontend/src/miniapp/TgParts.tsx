import { useState } from "react";
import { Link } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { ChevronRight, Copy, QrCode, RefreshCw } from "lucide-react";
import { DemoLabel } from "@/components/common/DemoLabel";
import { StatusIndicator } from "@/components/common/StatusIndicator";
import { ResumeHint } from "@/components/common/ResumeOffer";
import { canConnect, getEffectiveStatus } from "@/lib/subscription";
import { AutoRenewChip } from "@/components/dashboard/AutoRenew";
import { Button } from "@/components/ui/button";
import { copyToClipboard } from "@/lib/clipboard";
import { cn, daysLeft, formatDate } from "@/lib/utils";
import { telegram } from "@/telegram";
import type { Subscription } from "@/types";
import { BottomSheet } from "./TgLayout";

export const tgCopy = async (value: string): Promise<void> => {
  const ok = await copyToClipboard(value);
  telegram.haptic.notification(ok ? "success" : "error");
};

export const renewUrl = (s: Subscription): string =>
  `/tg/checkout?tariff=${s.category === "vip" ? s.tariffId : "standard-3m"}&period=3&renew=${s.id}`;

export function QrSheet({ value, open, onClose }: { value: string; open: boolean; onClose: () => void }) {
  return (
    <BottomSheet open={open} onClose={onClose} title="QR-код подписки" testId="tg-qr-sheet">
      <div className="flex flex-col items-center text-center">
        <div className="relative rounded-3xl bg-white p-4">
          <QRCodeSVG data-testid="tg-qr-code" value={value || " "} size={200} fgColor="#0a0f1e" />
          <DemoLabel testId="tg-qr-demo-label" className="absolute -top-2.5 left-1/2 -translate-x-1/2 bg-warning text-black" />
        </div>
        <p className="mt-4 break-all rounded-xl bg-muted/60 px-3 py-2 font-mono text-[11px] text-muted-foreground">{value}</p>
        <p className="mt-2 text-xs text-warning">Демонстрационная ссылка — не даёт доступа к VPN</p>
        <Button size="lg" variant="secondary" className="mt-4 w-full" data-testid="tg-qr-copy" onClick={() => tgCopy(value)}><Copy /> Скопировать ссылку</Button>
      </div>
    </BottomSheet>
  );
}

export function TgSubscriptionCard({ sub, hero, onQr }: { sub: Subscription; hero?: boolean; onQr: (s: Subscription) => void }) {
  const enabled = canConnect(sub);
  const status = getEffectiveStatus(sub);
  const expired = status === "expired";
  return (
    <article data-testid={`tg-sub-card-${sub.id}`} className={cn("glass rounded-3xl p-4", hero && "ring-highlight")}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={cn("rounded-full px-2 py-0.5 text-[10px] font-bold tracking-[0.16em]", sub.category === "vip" ? "bg-secondary/15 text-secondary" : "bg-primary/10 text-primary")}>{sub.category === "vip" ? "VIP" : "TEA PLUS"}</span>
        <StatusIndicator status={status} testId={`tg-sub-status-${sub.id}`} />
        <DemoLabel />
        <AutoRenewChip sub={sub} />
      </div>
      <p className={cn("mt-3 font-semibold", hero ? "text-lg" : "text-base")}>{sub.tariffName}</p>
      <p data-testid={`tg-sub-days-${sub.id}`} className="mt-1 text-sm text-muted-foreground">
        {!sub.expiresAt ? "Активируется после оплаты" : expired ? `Закончилась ${new Date(sub.expiresAt).toLocaleDateString("ru-RU")}` : `Осталось ${daysLeft(sub.expiresAt)} дн. · до ${formatDate(sub.expiresAt)}`}
      </p>
      {expired && <ResumeHint sub={sub} testId={`tg-sub-resume-hint-${sub.id}`} className="mt-2" />}
      <div className="mt-4 grid grid-cols-2 gap-2">
        {expired ? (
          <Button asChild className="h-12 whitespace-normal px-2 leading-tight" data-testid={`tg-sub-resume-${sub.id}`}><Link to={renewUrl(sub)}><RefreshCw /> Возобновить</Link></Button>
        ) : (
          <Button className="h-12 whitespace-normal px-2 leading-tight" disabled={!enabled} data-testid={`tg-sub-qr-${sub.id}`} onClick={() => onQr(sub)}><QrCode /> QR-код</Button>
        )}
        <Button className="h-12 whitespace-normal px-2 leading-tight" variant="secondary" data-testid={`tg-sub-copy-${sub.id}`} onClick={() => tgCopy(sub.subscriptionUrl)}><Copy /> Скопировать ссылку</Button>
        {!expired && <Button asChild className="h-12 whitespace-normal px-2 leading-tight" variant="secondary" data-testid={`tg-sub-renew-${sub.id}`}><Link to={renewUrl(sub)}><RefreshCw /> Продлить</Link></Button>}
        <Button asChild className="h-12 whitespace-normal px-2 leading-tight" variant="outline" data-testid={`tg-sub-details-${sub.id}`}><Link to={`/tg/subscriptions/${sub.id}`}>Подробнее <ChevronRight /></Link></Button>
      </div>
    </article>
  );
}

export function useQrSheet() {
  const [value, setValue] = useState<string | null>(null);
  return {
    open: (s: Subscription) => setValue(s.subscriptionUrl),
    sheet: <QrSheet value={value ?? ""} open={value !== null} onClose={() => setValue(null)} />,
  };
}
