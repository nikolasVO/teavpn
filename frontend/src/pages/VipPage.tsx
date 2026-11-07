import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Check, Info, Plus } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { SectionHeading } from "@/components/common/SectionHeading";
import { CountryBadge } from "@/components/common/CountryBadge";
import { Button } from "@/components/ui/button";
import { VIP_LOCATIONS, VIP_OPTIONS, VIP_PLAN, formatPrice, getVipPlan, indicativeVipPrice } from "@/config/pricing";
import { cn } from "@/lib/utils";

const stepTitle = "mb-4 flex items-center gap-3 font-display text-sm font-semibold sm:text-base";
const num = "grid size-7 place-items-center rounded-full bg-primary/10 text-xs font-bold text-primary";

function PlanSummary() {
  const p = VIP_PLAN;
  return (
    <div data-testid={`vip-plan-${p.id}`} className="glass ring-highlight rounded-2xl border-primary/40 p-5 sm:p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <span className="font-display text-base font-semibold">{p.name}</span>
        <span data-testid={`vip-plan-${p.id}-price`} className="font-display text-xl font-bold">от {formatPrice(p.priceFrom)}/мес</span>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">{p.description} · до {p.devicesLimit} устройств</p>
      <ul className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
        {p.features.map((f) => (
          <li key={f} className="flex items-start gap-2"><Check className="mt-0.5 size-4 shrink-0 text-primary" strokeWidth={2.5} />{f}</li>
        ))}
      </ul>
    </div>
  );
}

function LocationPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  return (
    <div role="radiogroup" aria-label="Локация сервера" className="grid grid-cols-1 gap-3 min-[420px]:grid-cols-2 lg:grid-cols-3">
      {VIP_LOCATIONS.map((l) => {
        const active = l.id === value;
        return (
          <button
            key={l.id}
            type="button"
            role="radio"
            aria-checked={active}
            data-testid={`vip-location-${l.id}`}
            onClick={() => onChange(l.id)}
            className={cn("glass card-hover flex items-center gap-3 rounded-2xl p-3.5 text-left", active && "border-primary/60 ring-1 ring-primary/40")}
          >
            <CountryBadge code={l.code} className={cn(active && "border-primary/50 bg-primary/10 text-primary")} />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-semibold">{l.country}</span>
              <span className="block truncate text-xs text-muted-foreground">{l.city}</span>
            </span>
            <span className="shrink-0 text-[11px] font-semibold text-muted-foreground">
              {l.priceModifier ? `+${formatPrice(l.priceModifier)}` : "базовая"}
            </span>
          </button>
        );
      })}
    </div>
  );
}

function OptionsPicker({ value, onToggle }: { value: string[]; onToggle: (id: string) => void }) {
  return (
    <div className="grid gap-3">
      {VIP_OPTIONS.map((o) => {
        const active = value.includes(o.id);
        return (
          <button
            key={o.id}
            type="button"
            role="checkbox"
            aria-checked={active}
            data-testid={`vip-option-${o.id}`}
            onClick={() => onToggle(o.id)}
            className={cn("glass card-hover flex items-center gap-4 rounded-2xl p-4 text-left", active && "border-secondary/60 ring-1 ring-secondary/40")}
          >
            <span className={cn("grid size-6 shrink-0 place-items-center rounded-lg border transition-colors", active ? "border-secondary bg-secondary text-secondary-foreground" : "border-border")}>
              {active ? <Check className="size-3.5" strokeWidth={3} /> : <Plus className="size-3.5 text-muted-foreground" />}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold">{o.title}</span>
              <span className="block text-xs text-muted-foreground">{o.description}</span>
            </span>
            <span className="shrink-0 text-xs font-semibold">+{formatPrice(o.priceModifier)}</span>
          </button>
        );
      })}
    </div>
  );
}

export default function VipPage() {
  const plan = VIP_PLAN.id;
  const [location, setLocation] = useState<string>(VIP_LOCATIONS[0].id);
  const [options, setOptions] = useState<string[]>([]);

  const price = useMemo(() => indicativeVipPrice(plan, location, options), [plan, location, options]);
  const planInfo = getVipPlan(plan);
  const loc = VIP_LOCATIONS.find((l) => l.id === location) ?? VIP_LOCATIONS[0];
  const toggle = (id: string) => setOptions((o) => (o.includes(id) ? o.filter((x) => x !== id) : [...o, id]));
  const checkoutUrl = `/checkout?tariff=${planInfo.tariffId}&location=${location}${options.length ? `&options=${options.join(",")}` : ""}`;

  return (
    <>
      <Seo
        title="VIP-серверы"
        path="/vip"
        description="Персональный VPN-сервер с собственным IP: выберите страну размещения, дополнительные опции и узнайте ориентировочную стоимость."
      />
      <section className="pb-16 pt-28 sm:pt-36">
        <div className="container-x">
          <SectionHeading
            as="h1"
            testId="vip-page-title"
            eyebrow="VIP"
            title="Личный сервер под ваши задачи"
            description="Отдельный сервер с собственным IP-адресом. Выберите страну размещения и опции — стоимость обновится сразу."
          />
          <div className="mt-12 grid gap-8 lg:grid-cols-[1fr_380px] lg:gap-10">
            <div className="space-y-10">
              <div>
                <h2 className={stepTitle}><span className={num}>1</span>Тариф</h2>
                <PlanSummary />
              </div>
              <div>
                <h2 className={stepTitle}><span className={num}>2</span>Страна размещения</h2>
                <LocationPicker value={location} onChange={setLocation} />
              </div>
              <div>
                <h2 className={stepTitle}><span className={num}>3</span>Дополнительные опции</h2>
                <OptionsPicker value={options} onToggle={toggle} />
              </div>
            </div>

            <aside className="lg:sticky lg:top-28 lg:self-start">
              <div data-testid="vip-summary" className="glass ring-highlight rounded-3xl p-6 sm:p-7">
                <p className="text-xs font-bold uppercase tracking-[0.18em] text-muted-foreground">Ориентировочно</p>
                <div className="mt-3 flex items-baseline gap-2 font-display">
                  <span className="text-lg font-semibold text-muted-foreground">от</span>
                  <AnimatePresence mode="wait" initial={false}>
                    <motion.span
                      key={price}
                      data-testid="vip-indicative-price"
                      className="text-4xl font-bold tracking-tight"
                      initial={{ opacity: 0, y: 8 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -8 }}
                      transition={{ duration: 0.18 }}
                    >
                      {formatPrice(price)}
                    </motion.span>
                  </AnimatePresence>
                  <span className="text-lg font-semibold text-muted-foreground">/мес</span>
                </div>
                <dl className="mt-6 space-y-3 border-t border-border/70 pt-5 text-sm">
                  <div className="flex justify-between gap-3"><dt className="text-muted-foreground">Тариф</dt><dd data-testid="vip-summary-plan" className="font-semibold">{planInfo.name}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-muted-foreground">Страна</dt><dd data-testid="vip-summary-location" className="font-semibold">{loc.country}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-muted-foreground">Опции</dt><dd data-testid="vip-summary-options" className="text-right font-semibold">{options.length ? `${options.length} выбрано` : "нет"}</dd></div>
                </dl>
                <Button asChild size="lg" className="mt-7 w-full" data-testid="vip-order-button">
                  <Link to={checkoutUrl}>
                    Оформить сервер <ArrowRight />
                  </Link>
                </Button>
                <p className="mt-4 flex gap-2 text-xs leading-relaxed text-muted-foreground">
                  <Info className="mt-0.5 size-3.5 shrink-0" />
                  Цена ориентировочная и показана для примера. Итоговая стоимость подтверждается при оформлении.
                </p>
              </div>
            </aside>
          </div>
        </div>
      </section>
    </>
  );
}
