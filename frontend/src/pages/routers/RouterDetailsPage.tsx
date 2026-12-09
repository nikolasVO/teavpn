import { useNavigate, useParams, useLocation } from "react-router-dom";
import { accountDestination, AccountLink as Link } from "@/lib/accountNavigation";
import { Seo } from "@/components/common/Seo";
import { RouterViewer } from "@/components/routers/RouterViewer";
import { RouterSelector } from "@/components/routers/RouterSelector";
import { getRouterProduct, ROUTER_CATALOG, routerStockLabel } from "@/config/routerCatalog";
import { formatCatalogMoney } from "@/config/subscriptionPresentation";
import "@/styles/catalog.css";

export default function RouterDetailsPage() {
  const { model } = useParams();
  const navigate = useNavigate();
  const mini = useLocation().pathname.startsWith("/tg");
  const product = getRouterProduct(model);
  if (!product) return <div className="catalog-page"><section className="catalog-section catalog-status"><h1>[ 404 ] Устройство не найдено</h1><Link to="/routers" className="catalog-button">К РОУТЕРАМ ↗</Link></section></div>;
  return <div className="catalog-page">
    <Seo title={product.name} path={`/routers/${product.model}`} description={product.description} />
    <section className="catalog-section catalog-device-hero">
      <Link to="/routers" className="catalog-text-link catalog-back">&lt; КАТАЛОГ РОУТЕРОВ</Link>
      <div className="catalog-device-grid">
        <div className="catalog-device-stage"><div className="catalog-panel-top"><span>DEVICE_{product.model.toUpperCase()} / ASCII VIEWPORT</span><span>[ 360° ]</span></div><div className="catalog-device-view" key={product.model}><RouterViewer variant={product.model} interactive autoRotate /></div><div className="catalog-model-caption">&lt; ВРАЩАЙТЕ МЫШЬЮ ИЛИ ПАЛЬЦЕМ &gt;</div><RouterSelector value={product.model} onChange={(next) => navigate(accountDestination(`/routers/${next}`, mini))} /><p className="catalog-model-note">{product.designNote}</p></div>
        <div className="catalog-device-information"><span className="catalog-kicker">&gt; DEVICE_INFORMATION_</span><h1>TeaVPN Router<br /><em>{product.model.toUpperCase()}<span aria-hidden="true">_</span></em></h1><p className="catalog-device-description">{product.description}</p><dl className="catalog-device-status"><div><dt>STATUS</dt><dd>{routerStockLabel(product.stock)}</dd></div><div><dt>VPN</dt><dd>{product.softwareStatus === "confirmed" ? "В прошивке TeaVPN" : "Конфигурация уточняется"}</dd></div><div><dt>SETUP</dt><dd>{product.softwareStatus === "confirmed" ? "Подготовленная прошивка" : "Уточняется"}</dd></div></dl><div className="catalog-device-price"><span>РОУТЕР + 3 МЕСЯЦА VPN</span><strong>{product.price === null ? "Уточняется" : formatCatalogMoney(product.price, product.currency)}</strong></div><Link to={`/routers/${product.model}/order`} className="catalog-button catalog-button-primary" data-testid="router-order-button">ВЫБРАТЬ КОМПЛЕКТ <span>↗</span></Link><p className="catalog-footnote">Наличие и итоговая комплектация подтверждаются до оплаты.</p></div>
      </div>
    </section>
    <section className="catalog-section catalog-device-details"><div><span className="catalog-kicker">&gt; DEVICE_SPECIFICATION</span><h2>Внутри — ваш контроль.</h2><dl className="catalog-device-specs">{product.specifications.map((specification) => <div key={specification.label}><dt>{specification.label}</dt><dd>{specification.value ?? "Уточняется"}</dd></div>)}</dl></div><div><span className="catalog-kicker">&gt; {product.softwareStatus === "confirmed" ? "FIRMWARE_FEATURES" : "PLANNED_CONFIGURATION"}</span><h2>{product.softwareStatus === "confirmed" ? "Панель TeaVPN." : "Планируемая конфигурация."}</h2><ul className="catalog-feature-list">{product.software.map((feature) => <li key={feature}><span>[+]</span>{feature}</li>)}</ul><p className="catalog-footnote">{product.softwareStatus === "confirmed" ? "Для включения VPN необходим действующий доступ. Персональные адреса и реквизиты панели передаются владельцу индивидуально." : "Возможности MAX подтверждаются после выбора оборудования. Изображение показывает дизайн-концепцию."}</p></div></section>
    <section className="catalog-section catalog-access-panel"><span className="catalog-kicker">&gt; SUBSCRIPTION_TERMS</span><h2>Доступ без предположений.</h2><dl className="catalog-device-specs"><div><dt>Подписка в комплекте</dt><dd>{product.includedAccess ?? "Уточняется"}</dd></div><div><dt>Срок включённого доступа</dt><dd>{product.accessDuration ?? "Уточняется"}</dd></div><div><dt>Последующее продление</dt><dd>{product.renewal ?? "Уточняется"}</dd></div></dl></section>
    <section className="catalog-section catalog-device-compare"><div className="catalog-kicker">&gt; COMPARE_YOUR_HARDWARE</div><h2>Два формата вашей сети.</h2><div className="catalog-compare-grid">{ROUTER_CATALOG.map((item) => <Link key={item.model} to={`/routers/${item.model}`} aria-current={item.model === product.model ? "page" : undefined}><span>{item.code} / {item.model === product.model ? "ВЫБРАНО" : "ПОСМОТРЕТЬ ↗"}</span><h3>ROUTER {item.model.toUpperCase()}</h3><p>{item.description}</p><dl><div><dt>Цена</dt><dd>{item.price === null ? "Уточняется" : formatCatalogMoney(item.price, item.currency)}</dd></div><div><dt>Наличие</dt><dd>{routerStockLabel(item.stock)}</dd></div></dl></Link>)}</div></section>
  </div>;
}
