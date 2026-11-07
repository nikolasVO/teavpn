import { Check, Minus } from "lucide-react";
import { STANDARD_TARIFFS, VIP_PLANS, formatPrice, perMonth } from "@/config/pricing";
import { cn } from "@/lib/utils";

type Cell = string | boolean;

const minStandard = Math.min(...STANDARD_TARIFFS.map(perMonth));

const ROWS: { label: string; standard: Cell; vip: Cell }[] = [
  { label: "Тип сервера", standard: "Общий", vip: "Личный" },
  { label: "Собственный IP-адрес", standard: false, vip: true },
  { label: "Выбор локации", standard: "Из общего списка", vip: "Страна размещения" },
  { label: "Устройства", standard: `До ${STANDARD_TARIFFS[0].devicesLimit}`, vip: `До ${VIP_PLANS[0].devicesLimit}` },
  { label: "Ссылка и QR-код", standard: true, vip: true },
  { label: "Управление в Telegram", standard: true, vip: true },
  { label: "Дополнительные опции", standard: false, vip: true },
  { label: "Поддержка в Telegram", standard: true, vip: "Приоритетная" },
  { label: "Чат с поддержкой в кабинете", standard: false, vip: true },
  { label: "Стоимость", standard: `от ${formatPrice(minStandard)}/мес`, vip: `от ${formatPrice(VIP_PLANS[0].priceFrom)}/мес` },
];

function CellView({ value, vip }: { value: Cell; vip?: boolean }) {
  if (value === true)
    return (
      <span className={cn("inline-grid size-6 place-items-center rounded-full", vip ? "bg-secondary/15 text-secondary" : "bg-primary/10 text-primary")}>
        <Check className="size-3.5" strokeWidth={3} />
      </span>
    );
  if (value === false) return <Minus className="inline size-4 text-muted-foreground/60" />;
  return <span className="text-xs font-medium sm:text-sm">{value}</span>;
}

export function ComparisonTable() {
  return (
    <div data-testid="comparison-table" className="glass overflow-hidden rounded-3xl">
      <div role="table" aria-label="Сравнение TEA PLUS и VIP" className="text-sm">
        <div role="row" className="grid grid-cols-[1.2fr_1fr_1fr] border-b border-border/70 bg-muted/30">
          <div role="columnheader" className="p-3 text-xs font-semibold text-muted-foreground sm:p-5">Возможности</div>
          <div role="columnheader" className="p-3 text-center font-display text-xs font-bold tracking-widest text-primary sm:p-5 sm:text-sm">TEA PLUS</div>
          <div role="columnheader" className="p-3 text-center font-display text-xs font-bold tracking-widest text-secondary sm:p-5 sm:text-sm">VIP</div>
        </div>
        {ROWS.map((r, i) => (
          <div role="row" key={r.label} data-testid={`comparison-row-${i}`} className="grid grid-cols-[1.2fr_1fr_1fr] items-center border-b border-border/50 last:border-0 transition-colors hover:bg-muted/30">
            <div role="cell" className="p-3 text-xs text-muted-foreground sm:p-5 sm:text-sm">{r.label}</div>
            <div role="cell" className="p-3 text-center sm:p-5"><CellView value={r.standard} /></div>
            <div role="cell" className="bg-secondary/[0.04] p-3 text-center sm:p-5"><CellView value={r.vip} vip /></div>
          </div>
        ))}
      </div>
    </div>
  );
}
