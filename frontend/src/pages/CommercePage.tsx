import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Seo } from "@/components/common/Seo";
import { TELEGRAM_BOT_URL } from "@/config/brand";
import company from "@/config/company.json";
import { useAuth } from "@/contexts/AuthContext";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { telegram } from "@/telegram";
import { commerceMoney, createPurchase, getCommerceCatalog, getPurchase, listPurchases, purchaseInvoice,
  type CommerceCatalog, type CommerceOrder, type DeliveryAddress, type PurchaseKind } from "@/services/commerce";
import "@/styles/catalog.css";
import "@/styles/commerce.css";

const fields: { name: keyof DeliveryAddress; title: string; autoComplete: string; type?: string; max: number }[] = [
  { name: "recipient", title: "Получатель", autoComplete: "name", max: 120 },
  { name: "phone", title: "Телефон", autoComplete: "tel", type: "tel", max: 30 },
  { name: "email", title: "Email", autoComplete: "email", type: "email", max: 254 },
  { name: "country", title: "Страна", autoComplete: "country-name", max: 80 },
  { name: "city", title: "Город", autoComplete: "address-level2", max: 100 },
  { name: "postal_code", title: "Почтовый индекс", autoComplete: "postal-code", max: 12 },
  { name: "address", title: "Улица, дом, квартира", autoComplete: "street-address", max: 250 },
];
const kindNames: Record<PurchaseKind, string> = { vpn: "VPN", router: "Роутер с VPN", combined: "Роутер + отдельный VPN", router_renewal: "Продление роутера" };

export default function CommercePage() {
  const location = useLocation(); const navigate = useNavigate(); const route = useParams(); const [params] = useSearchParams();
  const { session } = useAuth(); const { demoMode } = useDemoMode();
  const tg = location.pathname.startsWith("/tg");
  const [catalog, setCatalog] = useState<CommerceCatalog | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [kind, setKind] = useState<PurchaseKind>(() => route.model ? "router" : (["vpn", "router", "combined", "router_renewal"].includes(params.get("kind") || "") ? params.get("kind") as PurchaseKind : "vpn"));
  const [model, setModel] = useState<"max" | "ultra">(route.model === "max" || params.get("model") === "max" ? "max" : "ultra");
  const [vpnMonths, setVpnMonths] = useState(params.get("vpn_months") === "3" || params.get("period") === "3" ? 3 : 1);
  const [routerMonths, setRouterMonths] = useState([1,3,6,12].includes(Number(params.get("router_months"))) ? Number(params.get("router_months")) : 3);
  const [extraDevices, setExtraDevices] = useState(Math.max(0, Math.min(5, Number(params.get("extra_devices")) || 0)));
  const [trafficPacks, setTrafficPacks] = useState(Math.max(0, Math.min(20, Number(params.get("traffic_packs")) || 0)));
  const [routerId, setRouterId] = useState(params.get("router") || "");
  const [delivery, setDelivery] = useState<DeliveryAddress>({ recipient: "", phone: "", email: "", country: "", city: "", postal_code: "", address: "", note: "" });
  const [order, setOrder] = useState<CommerceOrder | null>(null); const [history, setHistory] = useState<CommerceOrder[]>([]);
  const [busy, setBusy] = useState(false); const [error, setError] = useState(""); const [paymentNote, setPaymentNote] = useState("");
  const key = useRef(crypto.randomUUID()); const inFlight = useRef(false);
  useEffect(() => { let alive = true; getCommerceCatalog().then(value => { if (alive) setCatalog(value); }).catch(() => { if (alive) setCatalogError("Каталог временно недоступен. Попробуйте открыть страницу позже."); }); return () => { alive = false; }; }, []);
  useEffect(() => { if (!session || demoMode) { setHistory([]); return; } let alive = true; listPurchases().then(rows => { if (alive) setHistory(rows); }).catch(() => undefined); return () => { alive = false; }; }, [session, demoMode]);
  useEffect(() => { setOrder(null); setError(""); setPaymentNote(""); key.current = crypto.randomUUID(); }, [kind, model, vpnMonths, routerMonths, extraDevices, trafficPacks, routerId, delivery]);
  useEffect(() => { if (kind !== "router_renewal" && routerMonths === 1) setRouterMonths(3); }, [kind, routerMonths]);
  useEffect(() => { if (route.model === "max" || route.model === "ultra") { setModel(route.model); setKind("router"); } }, [route.model]);
  const hasRouter = kind === "router" || kind === "combined"; const hasVpn = kind === "vpn" || kind === "combined";
  const product = catalog?.routers.find(item => item.model === model);
  const routerPrice = routerMonths === 1 ? product?.renewal_monthly_price : product?.plans.find(item => item.months === routerMonths)?.price;
  const vpnPrice = catalog?.vpn.plans.find(item => item.months === vpnMonths)?.price;
  const total = (hasRouter || kind === "router_renewal" ? routerPrice ?? 0 : 0) + (hasVpn ? (vpnPrice ?? 0) + extraDevices * 200 * vpnMonths + trafficPacks * 100 : 0);
  const savedSelection = new URLSearchParams({ kind, model, vpn_months: String(vpnMonths), router_months: String(routerMonths), extra_devices: String(extraDevices), traffic_packs: String(trafficPacks), ...(routerId ? { router: routerId } : {}) });
  const destination = `${location.pathname}?${savedSelection.toString()}`;
  const login = `/login?redirect=${encodeURIComponent(destination)}`;
  const finish = (id: string) => navigate(`${tg ? "/tg" : ""}/purchase/${encodeURIComponent(id)}/instructions`);
  const refresh = async (id: string) => { const next = await getPurchase(id); setOrder(next); if (next.instructions_url) finish(next.id); return next; };
  const prepare = async (event: React.FormEvent) => {
    event.preventDefault(); if (!catalog || !session || demoMode || inFlight.current) return;
    inFlight.current = true; setBusy(true); setError("");
    try {
      const result = await createPurchase({ idempotency_key: key.current, kind, vpn_months: vpnMonths, router_model: model, router_months: routerMonths,
        extra_devices: hasVpn ? extraDevices : 0, traffic_packs: hasVpn ? trafficPacks : 0,
        ...(hasRouter ? { delivery } : {}), ...(kind === "router_renewal" ? { router_id: routerId } : {}) });
      setOrder(result); setHistory(rows => [result, ...rows.filter(item => item.id !== result.id)]);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось сохранить заказ"); }
    finally { inFlight.current = false; setBusy(false); }
  };
  const payStars = async () => {
    if (!order || inFlight.current || !telegram.isInTelegram()) return;
    inFlight.current = true; setBusy(true); setError("");
    try {
      const invoice = await purchaseInvoice(order.id, "stars");
      if (!/^https:\/\/t\.me\/\$[A-Za-z0-9_-]+$/.test(invoice.url)) throw new Error("Сервер не подтвердил ссылку Telegram");
      const result = await telegram.openInvoice(invoice.url);
      if (result === "cancelled") setPaymentNote("Оплата отменена. Заказ сохранён.");
      else { await refresh(order.id); setPaymentNote("Проверяем подтверждение оплаты. Если статус ещё не обновился, нажмите «Проверить оплату»."); }
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось открыть Stars"); }
    finally { inFlight.current = false; setBusy(false); }
  };
  if (!catalog) return <div className="catalog-page"><section className="catalog-section catalog-status" role={catalogError ? "alert" : "status"}>{catalogError || "Загружаем тарифы…"}</section></div>;
  return <div className="catalog-page commerce-page">
    <Seo title="VPN и роутеры TeaVPN" path="/shop" description="VPN от 450 ₽, роутеры MAX и ULTRA с подпиской на 3, 6 и 12 месяцев." />
    <section className="catalog-section catalog-intro"><div className="catalog-kicker">&gt; TEAVPN / SHOP</div><h1>Подключение<br /><em>по вашим правилам.</em></h1><p>Выберите VPN, готовый роутер или комплект для дома и личных устройств.</p></section>
    <section className="catalog-section commerce-grid">
      {!order ? <form onSubmit={prepare} className="commerce-form">
        <fieldset disabled={busy}><legend>Что подключаем</legend><div className="commerce-choices">{Object.entries(kindNames).map(([value, title]) => <label key={value}><input type="radio" name="purchase-kind" checked={kind === value} onChange={() => setKind(value as PurchaseKind)} /> {title}</label>)}</div></fieldset>
        {(hasRouter || kind === "router_renewal") && <fieldset disabled={busy}><legend>{kind === "router_renewal" ? "Продление домашнего доступа" : "Роутер с включённым VPN"}</legend>
          <label className="catalog-field"><span>Модель</span><select value={model} onChange={event => setModel(event.target.value as "max" | "ultra")}>{catalog.routers.map(item => <option key={item.model} value={item.model}>{item.name} · модель {item.speed_mbps} Мбит/с</option>)}</select></label>
          <label className="catalog-field"><span>Срок доступа</span><select value={routerMonths} onChange={event => setRouterMonths(Number(event.target.value))}>{kind === "router_renewal" && <option value={1}>1 месяц — {commerceMoney(product?.renewal_monthly_price ?? 2500)}</option>}{product?.plans.map(plan => <option key={plan.months} value={plan.months}>{plan.months} мес. — {commerceMoney(plan.price)}</option>)}</select></label>
          {kind === "router_renewal" && <label className="catalog-field"><span>ID вашего роутера</span><input required maxLength={100} value={routerId} onChange={event => setRouterId(event.target.value)} /><small>ID доступен в разделе «Мои роутеры». При продлении можно менять срок оплаты.</small></label>}
          <p className="catalog-footnote">Скорость зависит от подключения и нагрузки. Условия трафика домашнего доступа уточняются. {hasRouter && product?.shipping}</p>
        </fieldset>}
        {hasVpn && <fieldset disabled={busy}><legend>{kind === "combined" ? "Отдельный VPN для личных устройств" : "VPN-подписка"}</legend>
          <p>До {catalog.vpn.devices} устройств · {catalog.vpn.monthly_traffic_gb} ГБ каждый месяц на весь аккаунт.</p>
          {kind === "combined" && <p className="catalog-footnote">Домашний VPN уже включён в роутер. Здесь добавляется отдельная подписка для телефона и других устройств.</p>}
          <label className="catalog-field"><span>Срок подписки</span><select value={vpnMonths} onChange={event => setVpnMonths(Number(event.target.value))}>{catalog.vpn.plans.map(plan => <option key={plan.months} value={plan.months}>{plan.months} мес. — {commerceMoney(plan.price)}</option>)}</select></label>
          <label className="catalog-field"><span>Дополнительные устройства · {commerceMoney(catalog.vpn.extra_device_monthly_price)}/мес. каждое</span><input type="number" min={0} max={5} step={1} value={extraDevices} onChange={event => setExtraDevices(Number(event.target.value))} /></label>
          <label className="catalog-field"><span>Пакеты по 100 ГБ · {commerceMoney(catalog.vpn.extra_100gb_price)} за пакет</span><input type="number" min={0} max={20} step={1} value={trafficPacks} onChange={event => setTrafficPacks(Number(event.target.value))} /><small>Дополнительный трафик действует в первом месяце подписки. Квота общая для всех устройств.</small></label>
        </fieldset>}
        {hasRouter && session && <fieldset disabled={busy}><legend>Доставка роутера</legend><div className="commerce-delivery">{fields.map(field => <label key={field.name} className="catalog-field"><span>{field.title} *</span><input required name={field.name} type={field.type || "text"} autoComplete={field.autoComplete} maxLength={field.max} value={delivery[field.name]} onChange={event => setDelivery({ ...delivery, [field.name]: event.target.value })} /></label>)}</div><label className="catalog-field"><span>Комментарий</span><textarea maxLength={500} rows={2} value={delivery.note} onChange={event => setDelivery({ ...delivery, note: event.target.value })} /></label><p className="catalog-footnote">Адрес сохраняется в вашем заказе и используется для организации доставки.</p></fieldset>}
        {hasRouter && !session && <p>Войдите в аккаунт, чтобы указать адрес доставки и сохранить заказ.</p>}
        {!session ? <Link className="catalog-button catalog-button-primary" to={login}>ВОЙТИ ДЛЯ ОФОРМЛЕНИЯ ↗</Link> : demoMode ? <p role="status">Для покупки войдите в настоящий аккаунт. В демо-режиме заказы не создаются.</p> : <button type="submit" className="catalog-button catalog-button-primary" disabled={busy}>{busy ? "СОХРАНЯЕМ…" : "ПОДТВЕРДИТЬ СОСТАВ ЗАКАЗА →"}</button>}
      </form> : <div className="commerce-form"><h2>Состав заказа подтверждён</h2><p>Проверьте выбранные сроки и сумму перед оплатой.</p>{order.delivery && <div><h3>Доставка</h3><p>{order.delivery.recipient}</p><p>{[order.delivery.country, order.delivery.city, order.delivery.postal_code, order.delivery.address].join(", ")}</p><p>{order.delivery.phone} · {order.delivery.email}</p></div>}<button type="button" className="catalog-button" onClick={() => { setOrder(null); key.current = crypto.randomUUID(); }}>ИЗМЕНИТЬ СОСТАВ · НОВЫЙ ЗАКАЗ</button></div>}
      <aside className="commerce-summary"><h2>Ваш заказ</h2><p>{kindNames[order?.kind ?? kind]}</p><strong className="commerce-total">{commerceMoney(order ? order.quote.amount_minor / 100 : total)}</strong>{(order?.quote.physical ?? hasRouter) && <p className="catalog-footnote">Стоимость товаров. Доставка рассчитывается отдельно до оплаты.</p>}
        <p className="catalog-footnote">Продавец услуг VPN: {company.name}, БИН {company.bin}. <Link to="/legal/company">Реквизиты и контакты ↗</Link></p>
        {order && <><p className="catalog-footnote">Заказ {order.id.slice(0, 8)} · ожидает оплаты</p><ul>{order.quote.lines.map(line => <li key={line.code}>{line.title}: {commerceMoney(line.amount_minor / 100)}</li>)}</ul></>}
        <h3>Способ оплаты</h3><div className="commerce-methods">{catalog.payments.map(method => {
          const enabled = method.id === "stars" && method.available && order?.kind === "vpn" && telegram.isInTelegram() && !busy;
          return <div key={method.id}><button type="button" className="catalog-button" disabled={!enabled} onClick={payStars}>{method.title}{!method.available ? " · скоро" : ""}</button><p className="catalog-footnote">{method.id === "stars" && kind !== "vpn" ? "Для цифрового VPN. Оплата заказов с роутером пока недоступна." : method.id === "stars" && !telegram.isInTelegram() ? "Оплата Stars открывается в Telegram Mini App." : method.reason}</p></div>;
        })}</div>
        {!tg && <a className="catalog-text-link" href={`${TELEGRAM_BOT_URL}?start=shop`} target="_blank" rel="noreferrer">ОТКРЫТЬ МАГАЗИН В TELEGRAM ↗</a>}
        {order && <button type="button" className="catalog-button" disabled={busy} onClick={() => { setBusy(true); refresh(order.id).catch(cause => setError(cause.message)).finally(() => setBusy(false)); }}>ПРОВЕРИТЬ ОПЛАТУ</button>}
        <p className="catalog-footnote">После подтверждения оплаты откроется инструкция именно для вашей покупки. Ссылка также придёт в связанный Telegram.</p>
        {paymentNote && <p role="status">{paymentNote}</p>}{error && <p role="alert">{error}</p>}
      </aside>
    </section>
    {history.length > 0 && <section className="catalog-section"><h2>Ваши заказы</h2><div className="commerce-history">{history.map(item => <div key={item.id}><span>{kindNames[item.kind]} · {commerceMoney(item.quote.amount_minor / 100)}</span>{item.instructions_url ? <Link to={`${tg ? "/tg" : ""}${item.instructions_url}`}>Инструкция ↗</Link> : <button type="button" className="catalog-button" onClick={() => { getPurchase(item.id).then(setOrder).catch(cause => setError(cause.message)); setPaymentNote("Состав заказа зафиксирован сервером."); }}>Продолжить оплату</button>}</div>)}</div></section>}
  </div>;
}
