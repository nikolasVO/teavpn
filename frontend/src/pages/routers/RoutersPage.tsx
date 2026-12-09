import { AccountLink as Link } from "@/lib/accountNavigation";
import { Seo } from "@/components/common/Seo";
import { RouterCard } from "@/components/routers/RouterCard";
import { ROUTER_CATALOG } from "@/config/routerCatalog";
import "@/styles/catalog.css";

export default function RoutersPage() {
  return <div className="catalog-page">
    <Seo title="Роутеры TeaVPN MAX и ULTRA" path="/routers" description="Готовые роутеры TeaVPN с VPN. Изучите MAX и ULTRA, возможности веб-панели и условия заказа." />
    <section className="catalog-section catalog-intro"><div className="catalog-kicker"><span>&gt; NETWORK_WITHOUT_LIMITS</span><span>02 / HARDWARE</span></div><h1>Одна сеть.<br /><em>Больше свободы.</em></h1><p>VPN на уровне домашней сети. Познакомьтесь с двумя роутерами TeaVPN.</p><div className="catalog-intro-status"><span aria-hidden="true">[ i ]</span> Цена, наличие и условия поставки сейчас уточняются.</div></section>
    <section className="catalog-section catalog-router-grid" aria-label="Каталог роутеров">{ROUTER_CATALOG.map((product) => <RouterCard key={product.model} product={product} />)}</section>
    <section className="catalog-section catalog-router-benefits"><div><span>[ 01 ]</span><h2>VPN в домашней сети</h2><p>Подготовленная конфигурация вместо ручной установки на каждое устройство. Возможности зависят от модели и активного доступа.</p></div><div><span>[ 02 ]</span><h2>Управление в браузере</h2><p>Локальная веб-панель для состояния VPN и настроек. Индивидуальные реквизиты получает владелец устройства.</p></div><div><span>[ 03 ]</span><h2>Понятное подключение</h2><p>Питание, интернет, Wi-Fi. Пошаговое руководство поможет пройти первый запуск.</p><Link to="/connect?mode=router" className="catalog-text-link">К ИНСТРУКЦИИ ↗</Link></div></section>
    <section className="catalog-section catalog-bottom-strip"><div><span className="catalog-kicker">&gt; ACCESS_INFORMATION</span><h2>Роутер и подписка — отдельные условия.</h2><p>Включённый VPN-доступ, срок и стоимость продления подтверждаются для выбранной комплектации.</p></div><Link to="/tariffs" className="catalog-button">VPN-ПОДПИСКИ <span>↗</span></Link></section>
  </div>;
}
