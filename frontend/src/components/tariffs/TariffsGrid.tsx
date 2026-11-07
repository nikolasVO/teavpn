import { useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Sparkles } from "lucide-react";
import { TariffCard } from "@/components/common/TariffCard";
import { BestValueBadge } from "@/components/common/BestValueBadge";
import { PeriodSwitch } from "@/components/common/PeriodSwitch";
import { Button } from "@/components/ui/button";
import { STANDARD_FEATURES, VIP_PLANS, formatPrice, perMonth, savingsVsMonthly, standardByPeriod } from "@/config/pricing";
import type { StandardPeriod } from "@/types";

function StandardCard({ idPrefix }: { idPrefix: string }) {
  const [period, setPeriod] = useState<StandardPeriod>(3);
  const tariff = standardByPeriod(period);
  const saving = savingsVsMonthly(tariff);

  return (
    <TariffCard
      testId={`${idPrefix}-standard-card`}
      category="TEA PLUS"
      title="TEA PLUS"
      description={tariff.description}
      highlighted
      badge={
        tariff.recommended ? (
          <span data-testid={`${idPrefix}-recommended-badge`} className="btn-glow inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-primary-foreground">
            <Sparkles className="size-3" /> Рекомендуем
          </span>
        ) : tariff.bestValue ? (
          <BestValueBadge testId={`${idPrefix}-best-value-badge`} />
        ) : (
          <button type="button" data-testid={`${idPrefix}-recommended-hint`} onClick={() => setPeriod(3)} className="text-[11px] font-semibold text-primary hover:underline">
            Рекомендуем — 3 мес
          </button>
        )
      }
      price={
        <AnimatePresence mode="wait" initial={false}>
          <motion.span
            key={tariff.id}
            data-testid={`${idPrefix}-standard-price`}
            className="inline-block"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.18 }}
          >
            {formatPrice(tariff.price)}
          </motion.span>
        </AnimatePresence>
      }
      priceNote={
        <span data-testid={`${idPrefix}-standard-per-month`}>
          {tariff.periodMonths === 1 ? (
            <>{formatPrice(tariff.price)} в месяц · оплата помесячно</>
          ) : (
            <>
              ≈ {formatPrice(perMonth(tariff))} в месяц
              <span className="ml-2 font-semibold text-success">экономия {formatPrice(saving)}</span>
            </>
          )}
        </span>
      }
      features={STANDARD_FEATURES}
      actions={
        <Button asChild size="lg" data-testid={`${idPrefix}-standard-buy`}>
          <Link to={`/checkout?tariff=${tariff.id}`}>
            Подключить за {formatPrice(tariff.price)} <ArrowRight />
          </Link>
        </Button>
      }
    >
      <PeriodSwitch value={period} onChange={setPeriod} idPrefix={`${idPrefix}-standard`} />
    </TariffCard>
  );
}

export function TariffsGrid({ idPrefix }: { idPrefix: string }) {
  return (
    <div className="mx-auto grid max-w-5xl gap-5 md:grid-cols-2 lg:gap-6">
      <StandardCard idPrefix={idPrefix} />
      {VIP_PLANS.map((p) => (
        <TariffCard
          key={p.id}
          testId={`${idPrefix}-vip-${p.id}-card`}
          category="VIP"
          title={p.name}
          description={p.description}
          price={
            <span data-testid={`${idPrefix}-vip-${p.id}-price`}>
              <span className="mr-1.5 text-lg font-semibold text-muted-foreground">от</span>
              {formatPrice(p.priceFrom)}
              <span className="text-lg font-semibold text-muted-foreground">/мес</span>
            </span>
          }
          priceNote="Итог зависит от локации и опций"
          features={p.features}
          actions={
            <>
              <Button asChild size="lg" variant="secondary" data-testid={`${idPrefix}-vip-${p.id}-configure`}>
                <Link to="/vip">Настроить сервер</Link>
              </Button>
              <Button asChild variant="ghost" data-testid={`${idPrefix}-vip-${p.id}-buy`}>
                <Link to={`/checkout?tariff=${p.tariffId}`}>
                  Оформить <ArrowRight />
                </Link>
              </Button>
            </>
          }
        />
      ))}
    </div>
  );
}
