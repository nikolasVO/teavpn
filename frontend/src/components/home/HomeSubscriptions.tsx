import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getCommerceCatalog, commerceMoney, type CommerceCatalog } from "@/services/commerce";
import "@/styles/home-subscriptions.css";

export function HomeSubscriptions() {
  const [catalog, setCatalog] = useState<CommerceCatalog | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => { let alive = true; getCommerceCatalog().then(value => { if (alive) setCatalog(value); }).catch(() => { if (alive) setError(true); }); return () => { alive = false; }; }, []);
  if (!catalog) return <div className="home-subscriptions" role="status">{error ? "Каталог временно недоступен. Актуальные условия — в магазине." : "Загружаем тарифы…"}<Link to="/shop">Открыть магазин ↗</Link></div>;
  return <div className="home-subscriptions" data-testid="home-subscriptions"><div className="home-subscription-grid">
    <article className="home-offer"><div className="home-offer-heading"><h3>[ 01 / VPN ]</h3><p>Для личных устройств</p></div><p className="home-offer-description">До {catalog.vpn.devices} устройств. {catalog.vpn.monthly_traffic_gb} ГБ каждый месяц на аккаунт.</p><div className="home-offer-terms">{catalog.vpn.plans.map(plan => <p className="home-offer-price" key={plan.months}><strong>{commerceMoney(plan.price)}</strong><span>за {plan.months} мес.</span></p>)}</div><Link className="home-offer-action home-offer-action--primary" to="/shop?kind=vpn">Выбрать VPN ↗</Link></article>
    <article className="home-offer"><div className="home-offer-heading"><h3>[ 02 / РОУТЕР + VPN ]</h3><p>Для домашней сети</p></div><p className="home-offer-description">Готовый роутер с включённым доступом на 3, 6 или 12 месяцев.</p><div className="home-offer-terms">{catalog.routers.map(router => <p className="home-offer-price" key={router.model}><strong>от {commerceMoney(router.plans[0].price)}</strong><span>{router.name} · модель {router.speed_mbps} Мбит/с</span></p>)}</div><Link className="home-offer-action" to="/shop?kind=router">Выбрать роутер ↗</Link></article>
  </div><p className="home-subscriptions-note">Скорость VPN зависит от сети, устройства и сервера. Доставка роутера рассчитывается отдельно.</p></div>;
}
