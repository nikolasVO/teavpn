import { Link } from "react-router-dom";
import { formatCatalogMoney, getSubscriptionOffer, subscriptionPresentation, type SubscriptionDuration } from "@/config/subscriptionPresentation";
import type { Tariff, TariffCategory } from "@/types";

interface PlanCardProps { category: TariffCategory; period: SubscriptionDuration; tariffs: Tariff[]; demoMode: boolean }

export function PlanCard({ category, period, tariffs, demoMode }: PlanCardProps) {
  const presentation = subscriptionPresentation[category];
  const { tariff, currency, monthlyPrice, saving } = getSubscriptionOffer(tariffs, category, period);
  return (
    <article className={`catalog-plan ${category === "vip" ? "catalog-plan-ultra" : ""}`} data-testid={`subscription-${presentation.name.toLowerCase()}`}>
      <div className="catalog-panel-top"><span>{presentation.code} / VPN SUBSCRIPTION</span><span>{category === "vip" ? "[ HIGH SPEED ]" : "[ EVERYDAY ]"}</span></div>
      <div className="catalog-plan-body">
        <h2>{presentation.name}<span aria-hidden="true">_</span></h2>
        <p className="catalog-plan-description">{presentation.description}</p>
        <div className="catalog-plan-speed"><span>ДО</span><strong>{presentation.speed}</strong><span>Мбит/с</span></div>
        <p className="catalog-plan-speed-note">Скорость зависит от вашей сети, устройства и выбранного сервера.</p>
        <div className="catalog-plan-rule" aria-hidden="true">+─────────────────────────────────────+</div>
        <dl className="catalog-plan-price" aria-live="polite" aria-atomic="true">
          <div><dt>{period === 12 ? "ЗА 1 ГОД" : `ЗА ${period} МЕС.`}</dt><dd data-testid={`subscription-${presentation.name.toLowerCase()}-price`}>{tariff ? <>{tariff.priceIsFrom && <span className="catalog-price-from">от </span>}{formatCatalogMoney(tariff.price, currency)}</> : "Недоступно"}</dd></div>
          <div className="catalog-plan-month"><dt>В месяц</dt><dd>{tariff && monthlyPrice !== null ? `${tariff.priceIsFrom ? "от " : ""}${formatCatalogMoney(monthlyPrice, currency)}` : "—"}</dd></div>
          {saving > 0 && <div className="catalog-plan-saving"><dt>Экономия к помесячной оплате</dt><dd>{formatCatalogMoney(saving, currency)}</dd></div>}
        </dl>
        {tariff ? (
          <>
            <ul className="catalog-feature-list">
              {tariff.devicesLimit > 0 && <li><span aria-hidden="true">[+]</span> До {tariff.devicesLimit} устройств</li>}
              {tariff.features.filter((feature) => !/устройств/i.test(feature)).slice(0, 4).map((feature) => <li key={feature}><span aria-hidden="true">[+]</span> {feature}</li>)}
            </ul>
            <Link className={`catalog-button ${category === "standard" ? "catalog-button-primary" : ""}`} to={`/checkout?tariff=${encodeURIComponent(tariff.id)}&period=${period}`} data-testid={`subscription-${presentation.name.toLowerCase()}-buy`}>
              {demoMode ? "ДЕМО-ОФОРМЛЕНИЕ" : "ПОДКЛЮЧИТЬ"}<span aria-hidden="true">↗</span>
            </Link>
          </>
        ) : <div className="catalog-plan-unavailable"><span>[ — ]</span><p>Для {presentation.name} на {period} мес. нет доступного тарифа. Выберите другой срок.</p></div>}
      </div>
    </article>
  );
}
