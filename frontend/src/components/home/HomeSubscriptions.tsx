import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { getCommerceCatalog, commerceMoney, type CommerceCatalog } from "@/services/commerce";
import "@/styles/home-subscriptions.css";

export function HomeSubscriptions() {
  const [catalog, setCatalog] = useState<CommerceCatalog | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => { let alive = true; getCommerceCatalog().then(value => { if (alive) setCatalog(value); }).catch(() => { if (alive) setError(true); }); return () => { alive = false; }; }, []);
  if (!catalog) return <div className="home-subscriptions home-subscriptions-status" role="status"><p>{error ? "Каталог временно недоступен. Актуальные условия — в магазине." : "Загружаем тарифы…"}</p><Link className="terminal-link" to="/shop">Открыть магазин →</Link></div>;
  return <div className="home-subscriptions" data-testid="home-subscriptions"><div className="home-subscription-grid">
    <article className="home-offer">
      <div className="home-offer-heading"><span className="terminal-kicker">[ 01 / VPN ]</span><span className="home-offer-audience">Для личных устройств</span></div>
      <h3>VPN-подписка</h3><p className="home-offer-description">До {catalog.vpn.devices} устройств и {catalog.vpn.monthly_traffic_gb} ГБ каждые 30 дней.</p>
      <div className="home-offer-terms">{catalog.vpn.plans.map(plan => <div className="home-offer-price" key={plan.months}><span>{plan.months * 30} дней</span><strong>{commerceMoney(plan.price)}</strong></div>)}</div>
      <Link className="home-offer-action home-offer-action--primary" to="/shop?kind=vpn">Выбрать VPN <ArrowRight size={18} aria-hidden="true" /></Link>
    </article>
    <article className="home-offer">
      <div className="home-offer-heading"><span className="terminal-kicker">[ 02 / РОУТЕР ]</span><span className="home-offer-audience">Для домашней сети</span></div>
      <h3>Роутер с VPN</h3><p className="home-offer-description">Готовое устройство с домашним доступом на 3, 6 или 12 месяцев.</p>
      <div className="home-offer-terms">{catalog.routers.map(router => <div className="home-offer-price" key={router.model}><span>{router.name}<small>Модель {router.speed_mbps} Мбит/с</small></span><strong>{router.plans[0] ? `от ${commerceMoney(router.plans[0].price)}` : "Уточняется"}</strong></div>)}</div>
      <Link className="home-offer-action" to="/shop?kind=router">Выбрать роутер <ArrowRight size={18} aria-hidden="true" /></Link>
    </article>
  </div><p className="home-subscriptions-note">Скорость VPN зависит от сети, устройства и сервера. Доставка роутера рассчитывается отдельно.</p></div>;
}
