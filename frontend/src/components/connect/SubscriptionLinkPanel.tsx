import { useState } from "react";
import { Copy, ExternalLink, QrCode } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { QRCodeModal } from "@/components/common/QRCodeModal";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/common/EmptyState";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { copyToClipboard } from "@/lib/clipboard";
import { getEffectiveStatus } from "@/lib/subscription";
import type { ClientApp } from "@/types";

export function SubscriptionLinkPanel({ app }: { app: ClientApp }) {
  const [qrOpen, setQrOpen] = useState(false);
  const query = useServiceQuery(async (s) => {
    const subs = await s.getSubscriptions();
    const active = subs.find((x) => getEffectiveStatus(x) === "active");
    return active ? s.getSubscriptionLink(active.id) : null;
  });

  return (
    <DataBoundary query={query} skeleton={<LoadingSkeleton variant="card" />}>
      {(link) => {
        if (!link) return <EmptyState testId="connect-no-subscription" title="Нужна активная подписка" description="Оформите VPN-доступ, и здесь появятся ваша ссылка и QR-код." action={<Button asChild><Link to="/tariffs">Выбрать подписку</Link></Button>} />;
        const deepLink = app.buildDeepLink?.(link.url, link.name);
        return (
          <div data-testid="subscription-link-panel" className="glass ring-highlight rounded-3xl p-5 sm:p-7">
            <div className="flex items-center justify-between gap-3">
              <p className="font-display text-sm font-semibold">Ваша ссылка подписки</p>
              {link.isDemo && <span className="rounded-full bg-warning/15 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-warning">Демо</span>}
            </div>
            <p data-testid="subscription-link-value" className="mt-4 break-all rounded-xl bg-muted/60 px-3.5 py-3 font-mono text-xs">
              {link.url}
            </p>
            <div className="connect-link-actions mt-5 grid gap-2.5">
              {deepLink && (
                <Button asChild data-testid="connect-open-in-app-button">
                  <a href={deepLink}>
                    <ExternalLink /> Открыть в {app.name}
                  </a>
                </Button>
              )}
              <Button variant="secondary" data-testid="connect-copy-link-button" onClick={() => copyToClipboard(link.url)}>
                <Copy /> Скопировать
              </Button>
              <Button variant="secondary" data-testid="connect-show-qr-button" onClick={() => setQrOpen(true)}>
                <QrCode /> QR-код
              </Button>
            </div>
            {link.isDemo && (
              <p className="mt-4 text-xs text-muted-foreground">Это демонстрационная ссылка — она не даёт доступа к VPN. Реальная появится после оформления подписки.</p>
            )}
            <QRCodeModal open={qrOpen} onOpenChange={setQrOpen} value={link.qrValue} isDemo={link.isDemo} />
          </div>
        );
      }}
    </DataBoundary>
  );
}
