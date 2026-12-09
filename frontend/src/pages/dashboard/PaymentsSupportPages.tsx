import { useState, type FormEvent, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { toast } from "sonner";
import { ArrowLeft, ChevronRight, CreditCard, Send, Star, Zap, type LucideIcon } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { EmptyState } from "@/components/common/EmptyState";
import { StatusIndicator } from "@/components/common/StatusIndicator";
import { DemoLabel } from "@/components/common/DemoLabel";
import { PageHeader } from "@/components/dashboard/PageHeader";
import { SiteVipCta, StandardSupport, SupportGateLoading, SupportPreviewSwitch, VipSupportBadge, useSupportTier } from "@/components/support/SupportGate";
import { NewTicketFlow, TicketList, TicketThread } from "@/components/support/VipSupport";
import { SupportHoursOverride, SupportHoursStatus } from "@/components/support/SupportHours";
import { useAuth } from "@/contexts/AuthContext";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/input";
import { formatPrice } from "@/config/pricing";
import { PAYMENT_METHODS } from "@/config/payments";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { cn, formatDate } from "@/lib/utils";
import type { Payment, PaymentMethod } from "@/types";

const METHOD_ICONS: Record<PaymentMethod, LucideIcon> = { card_mir: CreditCard, sbp: Zap, telegram_stars: Star };
const amountText = (p: Payment) => (p.currency === "XTR" ? `${p.amount} ⭐` : formatPrice(p.amount));
const methodTitle = (m: PaymentMethod) => PAYMENT_METHODS.find((x) => x.id === m)?.title ?? m;

export function PaymentsPage() {
  const [open, setOpen] = useState<Payment | null>(null);
  const query = useServiceQuery((s) => s.getTransactions());
  return (
    <>
      <PageHeader path="/dashboard/payments" title="Платежи" description="История оплат. Все операции демонстрационные — деньги не списывались." />
      <DataBoundary query={query} skeleton={<LoadingSkeleton variant="list" count={4} />}>
        {(payments) =>
          payments.length ? (
            <ul data-testid="payments-list" className="glass divide-y divide-border/60 overflow-hidden rounded-3xl">
              {payments.map((p) => {
                const Icon = METHOD_ICONS[p.method];
                return (
                  <li key={p.id}>
                    <button type="button" data-testid={`payment-row-${p.id}`} onClick={() => setOpen(p)} className="flex w-full items-center gap-3 px-4 py-4 text-left transition-colors hover:bg-muted/40 sm:gap-4 sm:px-6">
                      <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary"><Icon className="size-4" /></span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-semibold">{p.description}</span>
                        <span className="block text-xs text-muted-foreground">{formatDate(p.createdAt)} · {methodTitle(p.method)}</span>
                      </span>
                      <span className="flex shrink-0 flex-col items-end gap-1">
                        <span className="text-sm font-bold">{amountText(p)}</span>
                        <StatusIndicator status={p.status} testId={`payment-status-${p.id}`} label={p.status === "pending" ? "В обработке" : undefined} />
                      </span>
                      <ChevronRight className="hidden size-4 text-muted-foreground sm:block" />
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <EmptyState testId="payments-empty" title="Платежей пока нет" />
          )
        }
      </DataBoundary>
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <DialogContent data-testid="payment-details-modal" closeTestId="payment-details-close">
          {open && (
            <>
              <div className="flex items-center gap-2 pr-8"><DialogTitle>Детали платежа</DialogTitle><DemoLabel /></div>
              <p data-testid="payment-details-amount" className="font-display text-3xl font-bold">{amountText(open)}</p>
              <dl className="space-y-3 text-sm">
                {[
                  ["Назначение", open.description],
                  ["Дата", formatDate(open.createdAt)],
                  ["Способ", methodTitle(open.method)],
                  ["Номер платежа", open.id],
                  ["Заказ", open.orderId],
                ].map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-3 border-b border-border/50 pb-3"><dt className="text-muted-foreground">{k}</dt><dd className="break-all text-right font-semibold">{v}</dd></div>
                ))}
                <div className="flex items-center justify-between gap-3"><dt className="text-muted-foreground">Статус</dt><dd><StatusIndicator status={open.status} testId="payment-details-status" /></dd></div>
              </dl>
            </>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}

function SupportGate({ path, title, children }: { path: string; title: string; children: ReactNode }) {
  const { loading, tier, setPreview, demoMode } = useSupportTier();
  const { session } = useAuth();
  return (
    <>
      <PageHeader path={path} title={title} description={tier === "vip" ? "Чат с поддержкой в кабинете (демо)." : "Мы на связи в Telegram."} />
      <div className="mb-6 flex flex-wrap items-center gap-3">
        {tier === "vip" && <VipSupportBadge />}
        {demoMode && tier && <SupportPreviewSwitch tier={tier} onChange={setPreview} />}
        <SupportHoursOverride />
      </div>
      <SupportHoursStatus className="mb-6" />
      {loading ? <SupportGateLoading /> : tier === "vip" ? children : <StandardSupport mode="site" userRef={session?.user.id} vipCta={<SiteVipCta />} />}
    </>
  );
}

export function SupportPage() {
  return (
    <SupportGate path="/dashboard/support" title="Поддержка">
      <VipSupportPage />
    </SupportGate>
  );
}

function VipSupportPage() {
  const navigate = useNavigate();
  const query = useServiceQuery((s) => s.getSupportTickets());
  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_420px] [&>*]:min-w-0">
      <div>
        <h2 className="mb-3 font-display text-sm font-semibold">Мои обращения</h2>
        <DataBoundary query={query} skeleton={<LoadingSkeleton variant="list" count={2} />}>
          {(tickets) => <TicketList tickets={tickets} hrefFor={(id) => `/dashboard/support/${id}`} />}
        </DataBoundary>
      </div>
      <NewTicketFlow kbHref="/help" onCreated={(t) => navigate(`/dashboard/support/${t.id}`)} />
    </div>
  );
}

export function SupportThreadPage() {
  const { id = "" } = useParams();
  return (
    <>
      <Link to="/dashboard/support" data-testid="thread-back-link" className="mb-5 inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-primary"><ArrowLeft className="size-4" /> Все обращения</Link>
      <SupportGate path={`/dashboard/support/${id}`} title="Обращение">
        <VipSupportThread id={id} />
      </SupportGate>
    </>
  );
}

function VipSupportThread({ id }: { id: string }) {
  const { service } = useDemoMode();
  const query = useServiceQuery((s) => s.getSupportTicket(id), [id]);
  return (
    <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
      {(t) => (
        <TicketThread
          ticket={t}
          onSend={async (text) => { await service.sendSupportMessage(id, text); query.refresh(); }}
          onRate={async (input) => { await service.rateTicket(id, input); query.refresh(); }}
          onReopen={async () => { await service.reopenTicket(id); query.refresh(); }}
        />
      )}
    </DataBoundary>
  );
}
