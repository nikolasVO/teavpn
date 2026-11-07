import { useState } from "react";
import { Link } from "react-router-dom";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import {
  formatCatalogMoney,
  getSubscriptionOffer,
  isCatalogTariff,
  SUBSCRIPTION_DURATIONS,
  subscriptionPresentation,
  type SubscriptionDuration,
} from "@/config/subscriptionPresentation";
import type { Tariff, TariffCategory } from "@/types";
import "@/styles/home-subscriptions.css";

interface HomeOfferProps {
  category: TariffCategory;
  period: SubscriptionDuration;
  tariffs: readonly Tariff[];
  loading: boolean;
  catalogLoaded: boolean;
  demoMode: boolean;
}

function HomeOffer({ category, period, tariffs, loading, catalogLoaded, demoMode }: HomeOfferProps) {
  const presentation = subscriptionPresentation[category];
  const name = presentation.name.toLowerCase();
  const { tariff, currency } = getSubscriptionOffer(tariffs, category, period);
  const devices = tariff?.devicesLimit;
  const confirmedDevices = devices !== undefined && Number.isInteger(devices) && devices > 0;

  return (
    <article className="home-offer" data-testid={`home-subscription-${name}`}>
      <div className="home-offer-heading">
        <h3><span aria-hidden="true">[ {presentation.code} / </span>{presentation.name}<span aria-hidden="true"> ]</span></h3>
        <p className="home-offer-speed">до <strong>{presentation.speed}</strong> Мбит/с</p>
      </div>
      <p className="home-offer-description">{presentation.description}</p>
      <div className="home-offer-terms" aria-live="polite" aria-atomic="true">
        <p className="home-offer-price" data-testid={`home-subscription-${name}-price`}>
          {loading ? <span className="home-offer-unavailable">Загружаем цену…</span> : tariff ? (
            <><strong>{tariff.priceIsFrom ? "от " : ""}{formatCatalogMoney(tariff.price, currency)}</strong><span>за {period === 12 ? "1 год" : `${period} мес.`}</span></>
          ) : <span className="home-offer-unavailable">{catalogLoaded ? "На этот срок нет тарифа" : "Цена уточняется в каталоге"}</span>}
        </p>
        {tariff && confirmedDevices ? (
          <dl className="home-offer-facts"><div><dt>Устройства</dt><dd data-testid={`home-subscription-${name}-devices`}>до {devices}</dd></div></dl>
        ) : <p className="home-offer-availability">{loading ? "Проверяем доступные условия…" : tariff ? "Число устройств уточняется в каталоге." : "Доступные предложения — в каталоге подписок."}</p>}
      </div>
      <Link
        className={`home-offer-action${tariff && category === "standard" ? " home-offer-action--primary" : ""}`}
        to={tariff ? `/checkout?tariff=${encodeURIComponent(tariff.id)}&period=${period}` : `/tariffs?plan=${name}`}
        data-testid={`home-subscription-${name}-${tariff ? "buy" : "catalog"}`}
      >
        {tariff ? `${demoMode ? "Демо: выбрать" : "Выбрать"} ${presentation.name}` : "Посмотреть тарифы"}<span aria-hidden="true">↗</span>
      </Link>
    </article>
  );
}

export function HomeSubscriptions() {
  const [selectedPeriod, setSelectedPeriod] = useState<SubscriptionDuration>(1);
  const { demoMode } = useDemoMode();
  const query = useServiceQuery((service) => service.getTariffs());
  const tariffs = query.status === "success" ? query.data.filter(isCatalogTariff) : [];
  const periods = SUBSCRIPTION_DURATIONS.filter((period) => tariffs.some((tariff) => tariff.available !== false && tariff.periodMonths === period));
  const period = periods.includes(selectedPeriod) ? selectedPeriod : (periods[0] ?? selectedPeriod);
  const loading = query.status === "loading";

  return (
    <div className="home-subscriptions" data-testid="home-subscriptions" aria-busy={loading}>
      {demoMode && <p className="home-subscriptions-notice" role="status">[ ДЕМО ] Цены и оформление демонстрационные. Реальные деньги не списываются.</p>}
      <div className="home-subscriptions-toolbar">
        {periods.length > 0 ? (
          <fieldset className="home-subscription-periods">
            <legend>Срок подписки</legend>
            <div>{periods.map((months) => (
              <button type="button" key={months} aria-pressed={period === months} onClick={() => setSelectedPeriod(months)} data-testid={`home-subscription-duration-${months}`}>
                {months === 12 ? "1 год" : `${months} мес.`}
              </button>
            ))}</div>
          </fieldset>
        ) : <p className="home-subscriptions-status" role="status">{loading ? "Загружаем действующие тарифы…" : query.status === "success" ? "Доступные сроки появятся в каталоге." : "Не удалось загрузить действующие тарифы."}</p>}
        {query.status !== "loading" && query.status !== "success" && <button className="home-subscriptions-retry" type="button" onClick={query.retry} data-testid="home-subscriptions-retry">Повторить запрос ↻</button>}
      </div>
      <div className="home-subscription-grid">
        <HomeOffer category="standard" period={period} tariffs={tariffs} loading={loading} catalogLoaded={query.status === "success"} demoMode={demoMode} />
        <HomeOffer category="vip" period={period} tariffs={tariffs} loading={loading} catalogLoaded={query.status === "success"} demoMode={demoMode} />
      </div>
      <p className="home-subscriptions-note">Скорость зависит от сети, устройства и сервера. Условия и итоговая сумма подтверждаются при оформлении.</p>
    </div>
  );
}
