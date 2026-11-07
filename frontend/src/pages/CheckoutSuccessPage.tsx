import { Link, useSearchParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { motion } from "framer-motion";
import { ArrowRight, CheckCircle2, ExternalLink, LayoutDashboard } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { CopyLinkField } from "@/components/common/CopyLinkField";
import { AppsList } from "@/components/common/AppsList";
import { DemoLabel } from "@/components/common/DemoLabel";
import { ErrorState } from "@/components/common/ErrorState";
import { Button } from "@/components/ui/button";
import { buildHappLink } from "@/config/apps";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { daysLeft, formatDate } from "@/lib/utils";

const STEPS = ["Установите Happ, Hiddify или другое совместимое приложение", "Нажмите «Открыть в приложении» или отсканируйте QR-код", "Выберите сервер и включите подключение"];

export default function CheckoutSuccessPage() {
  const [params] = useSearchParams();
  const orderId = params.get("order") ?? "";
  const query = useServiceQuery(
    async (s) => {
      const order = await s.getOrder(orderId);
      if (!order.subscriptionId) throw new Error("Подписка ещё не активирована");
      const [subscription, link] = await Promise.all([s.getSubscription(order.subscriptionId), s.getSubscriptionLink(order.subscriptionId)]);
      return { order, subscription, link };
    },
    [orderId],
  );

  return (
    <>
      <Seo title="Подписка готова" path="/checkout/success" description="Подписка оформлена." noindex />
      <section className="pb-16 pt-28 sm:pt-36">
        <div className="container-x max-w-5xl">
          {!orderId ? (
            <ErrorState title="Заказ не найден" description="Вернитесь к тарифам и оформите подписку." />
          ) : (
            <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
              {({ order, subscription, link }) => (
                <div data-testid="subscription-ready" className="grid grid-cols-1 gap-6 lg:grid-cols-[1.1fr_0.9fr] [&>*]:min-w-0">
                  <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="glass ring-highlight rounded-[2rem] p-6 sm:p-9">
                    <div className="flex items-center gap-3">
                      <span className="grid size-12 place-items-center rounded-2xl bg-success/15 text-success"><CheckCircle2 className="size-6" /></span>
                      <DemoLabel testId="ready-demo-label" />
                    </div>
                    <h1 data-testid="ready-title" className="mt-6 text-[1.7rem] font-bold leading-tight tracking-tight sm:text-4xl">Ваша подписка готова!</h1>
                    <dl className="mt-6 grid gap-3 sm:grid-cols-2">
                      <div className="rounded-2xl bg-muted/40 p-4"><dt className="text-xs text-muted-foreground">Тариф</dt><dd data-testid="ready-tariff" className="mt-1 font-semibold">{subscription.tariffName}</dd></div>
                      <div className="rounded-2xl bg-muted/40 p-4"><dt className="text-xs text-muted-foreground">Действует до</dt><dd data-testid="ready-validity" className="mt-1 font-semibold">{formatDate(subscription.expiresAt)} · {daysLeft(subscription.expiresAt)} дн.</dd></div>
                    </dl>
                    <div className="mt-6" data-testid="ready-subscription-link" data-url={link.url}>
                      <div className="mb-2 flex items-center gap-2 text-sm font-semibold">Персональная ссылка <DemoLabel /></div>
                      <CopyLinkField value={link.url} testId="ready-link" />
                      <p className="mt-2 text-xs text-muted-foreground">Демонстрационная ссылка (demo.invalid) — не даёт доступа к VPN.</p>
                    </div>
                    <div className="mt-7 flex flex-col gap-2.5 sm:flex-row">
                      <Button asChild size="lg" data-testid="ready-open-in-app">
                        <a href={buildHappLink(link.url)}><ExternalLink /> Открыть в приложении</a>
                      </Button>
                      <Button asChild size="lg" variant="secondary" data-testid="ready-go-dashboard">
                        <Link to="/dashboard"><LayoutDashboard /> Перейти в кабинет</Link>
                      </Button>
                    </div>
                    {order.offerId && <p data-testid="ready-discount" className="mt-4 text-sm font-semibold text-success">Применена скидка на возвращение −{order.discountPercent}%: {order.amount.toLocaleString("ru-RU")} ₽ вместо {(order.originalAmount ?? order.amount).toLocaleString("ru-RU")} ₽</p>}
                    <p className="mt-4 text-xs text-muted-foreground">Заказ {order.id} · оплачено {order.amount.toLocaleString("ru-RU")} ₽ (демо)</p>
                  </motion.div>

                  <div className="space-y-6">
                    <div className="glass flex flex-col items-center rounded-[2rem] p-6 text-center sm:p-8">
                      <div className="relative rounded-3xl bg-white p-4 shadow-[0_20px_60px_-20px_var(--glow-lime)]">
                        <QRCodeSVG data-testid="ready-qr" value={link.qrValue} size={180} fgColor="#0a0f1e" />
                        <DemoLabel className="absolute -top-2.5 left-1/2 -translate-x-1/2 bg-warning text-black" />
                      </div>
                      <p className="mt-4 text-xs text-muted-foreground">Отсканируйте QR-код в приложении на другом устройстве</p>
                    </div>
                    <div className="glass rounded-[2rem] p-6 sm:p-7">
                      <h2 className="font-display text-sm font-semibold">Как подключиться</h2>
                      <ol data-testid="ready-instructions" className="mt-4 space-y-3">
                        {STEPS.map((s, i) => (
                          <li key={s} className="flex gap-3 text-sm"><span className="grid size-6 shrink-0 place-items-center rounded-full bg-primary/10 text-xs font-bold text-primary">{i + 1}</span>{s}</li>
                        ))}
                      </ol>
                      <Link to="/connect" data-testid="ready-guides-link" className="mt-4 inline-flex items-center gap-1.5 text-sm font-semibold text-primary hover:underline">Подробные инструкции <ArrowRight className="size-3.5" /></Link>
                    </div>
                  </div>

                  <div className="glass rounded-[2rem] p-6 sm:p-7 lg:col-span-2">
                    <h2 className="mb-4 font-display text-sm font-semibold">Совместимые приложения</h2>
                    <AppsList link={link} />
                  </div>
                </div>
              )}
            </DataBoundary>
          )}
        </div>
      </section>
    </>
  );
}
