import { useState } from "react";
import { Link } from "react-router-dom";
import { Seo } from "@/components/common/Seo";
import { DurationSelector } from "@/components/subscriptions/DurationSelector";
import { PlanCard } from "@/components/subscriptions/PlanCard";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { isCatalogTariff, type SubscriptionDuration } from "@/config/subscriptionPresentation";
import "@/styles/catalog.css";

export default function TariffsPage() {
  const [period, setPeriod] = useState<SubscriptionDuration>(1);
  const { demoMode } = useDemoMode();
  const query = useServiceQuery((service) => service.getTariffs());
  const tariffs = query.status === "success" ? query.data.filter(isCatalogTariff) : [];
  const available = tariffs.filter((tariff) => tariff.available !== false).map((tariff) => tariff.periodMonths);
  return (
    <div className="catalog-page">
      <Seo title="VPN-подписки MAX и ULTRA" path="/tariffs" description="Выберите VPN-подписку TeaVPN MAX со скоростью до 350 Мбит/с или ULTRA до 1000 Мбит/с. Актуальная стоимость и доступные сроки из каталога." />
      <section className="catalog-section catalog-intro">
        <div className="catalog-kicker"><span>&gt; SELECT_YOUR_CONNECTION</span><span>01 / SUBSCRIPTIONS</span></div>
        <h1>Ваш ритм.<br /><em>Ваша скорость.</em></h1>
        <p>Два режима доступа. Выберите свой — и оставайтесь на связи.</p>
        {demoMode && <div className="catalog-notice" role="status"><b>[ ДЕМО-РЕЖИМ ]</b> Цены и оформление демонстрационные. Реальные деньги не списываются.</div>}
      </section>
      <section className="catalog-section catalog-plans-section" aria-label="Каталог VPN-подписок">
        {query.status === "loading" ? <div className="catalog-status" role="status">&gt; ЗАГРУЖАЕМ КАТАЛОГ<span className="catalog-cursor">_</span></div> : query.status !== "success" ? (
          <div className="catalog-status" role="alert"><h2>[ ! ] Каталог временно недоступен</h2><p>Не удалось получить действующие тарифы. Попробуйте загрузить их ещё раз.</p><button className="catalog-button" type="button" onClick={query.retry}>ПОВТОРИТЬ ЗАПРОС ↗</button></div>
        ) : tariffs.length === 0 ? <div className="catalog-status"><h2>[ — ] Нет доступных тарифов</h2><p>Каталог обновляется. Условия подключения можно уточнить в поддержке.</p><Link className="catalog-button" to="/help">ПОДДЕРЖКА ↗</Link></div> : (
          <>
            <DurationSelector value={period} onChange={setPeriod} available={available} />
            <div className="catalog-plans"><PlanCard category="standard" period={period} tariffs={tariffs} demoMode={demoMode} /><PlanCard category="vip" period={period} tariffs={tariffs} demoMode={demoMode} /></div>
            <p className="catalog-footnote">&gt; Показываем только сроки и цены, доступные в каталоге. Окончательные условия и сумма подтверждаются при оформлении.</p>
          </>
        )}
      </section>
      <section className="catalog-section catalog-bottom-strip"><div><span className="catalog-kicker">&gt; WHOLE_HOME_MODE</span><h2>VPN для всей домашней сети.</h2><p>Познакомьтесь с роутерами TeaVPN и их конфигурацией.</p></div><Link to="/routers" className="catalog-button">ВЫБРАТЬ РОУТЕР <span>↗</span></Link></section>
    </div>
  );
}
