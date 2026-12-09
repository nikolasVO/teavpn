import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Seo } from "@/components/common/Seo";
import { AccountLink } from "@/lib/accountNavigation";
import { ArrowRight, Check, ShieldCheck, Smartphone, ChevronLeft } from "lucide-react";
import { TELEGRAM_BOT_URL } from "@/config/brand";
import company from "@/config/company.json";
import { useAuth } from "@/contexts/AuthContext";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { telegram } from "@/telegram";
import { verifiedPaymentUrl } from "@/services/api/http";
import { commerceMoney, createPurchase, getCommerceCatalog, getPurchase, listPurchases, purchaseInvoice,
  type CommerceCatalog, type CommerceOrder, type CommerceMethod, type DeliveryAddress, type PurchaseKind } from "@/services/commerce";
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
  const [buyerConsent, setBuyerConsent] = useState(false);
  const [buyerEmail, setBuyerEmail] = useState(""); const [buyerPhone, setBuyerPhone] = useState("");
  const [paymentUrl, setPaymentUrl] = useState("");
  const [selectedMethod, setSelectedMethod] = useState<CommerceMethod>("sbp");
  const paymentHeading = useRef<HTMLHeadingElement>(null);
  const errorPanel = useRef<HTMLParagraphElement>(null);
  useEffect(() => { if (error) errorPanel.current?.scrollIntoView({ block: "center", behavior: "auto" }); }, [error]);
  const paymentOrderId = order?.id;
  useEffect(() => { if (paymentOrderId) { paymentHeading.current?.focus({ preventScroll: true }); paymentHeading.current?.scrollIntoView({ block: "start", behavior: "auto" }); } }, [paymentOrderId]);
  const key = useRef(crypto.randomUUID()); const inFlight = useRef(false);
  useEffect(() => { let alive = true; getCommerceCatalog().then(value => { if (alive) setCatalog(value); }).catch(() => { if (alive) setCatalogError("Каталог временно недоступен. Попробуйте открыть страницу позже."); }); return () => { alive = false; }; }, []);
  useEffect(() => { if (!session || demoMode) { setHistory([]); return; } let alive = true; listPurchases().then(rows => { if (alive) setHistory(rows); }).catch(() => undefined); return () => { alive = false; }; }, [session, demoMode]);
  useEffect(() => { setOrder(null); setError(""); setPaymentNote(""); setPaymentUrl(""); key.current = crypto.randomUUID(); }, [kind, model, vpnMonths, routerMonths, extraDevices, trafficPacks, routerId, delivery]);
  useEffect(() => { if (kind !== "router_renewal" && routerMonths === 1) setRouterMonths(3); }, [kind, routerMonths]);
  useEffect(() => { if (route.model === "max" || route.model === "ultra") { setModel(route.model); setKind("router"); } }, [route.model]);
  const hasRouter = kind === "router" || kind === "combined"; const hasVpn = kind === "vpn" || kind === "combined";
  const product = catalog?.routers.find(item => item.model === model);
  const routerPrice = routerMonths === 1 ? product?.renewal_monthly_price : product?.plans.find(item => item.months === routerMonths)?.price;
  const vpnPrice = catalog?.vpn.plans.find(item => item.months === vpnMonths)?.price;
  const total = (hasRouter || kind === "router_renewal" ? routerPrice ?? 0 : 0) + (hasVpn ? (vpnPrice ?? 0) + extraDevices * (catalog?.vpn.extra_device_monthly_price ?? 0) * vpnMonths + trafficPacks * (catalog?.vpn.extra_100gb_price ?? 0) : 0);
  const savedSelection = new URLSearchParams({ kind, model, vpn_months: String(vpnMonths), router_months: String(routerMonths), extra_devices: String(extraDevices), traffic_packs: String(trafficPacks), ...(routerId ? { router: routerId } : {}) });
  const destination = `${location.pathname}?${savedSelection.toString()}`;
  const login = `/login?redirect=${encodeURIComponent(destination)}`;
  const finish = (id: string) => navigate(`${tg ? "/tg" : ""}/purchase/${encodeURIComponent(id)}/status`);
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
  const payXhub = async (method: CommerceMethod) => {
    if (!order || inFlight.current) return;
    if (!buyerConsent || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(buyerEmail.trim()) || !/^\+[1-9][0-9]{9,14}$/.test(buyerPhone.replace(/[ ()-]/g, ""))) {
      setError("Укажите email, телефон с кодом страны и согласие на передачу данных для оплаты."); return;
    }
    inFlight.current = true; setBusy(true); setError("");
    try {
      const invoice = await purchaseInvoice(order.id, method, { customer_email: buyerEmail.trim(), customer_phone: buyerPhone.trim(), consent_to_payment_data: true });
      if (invoice.currency !== "RUB") throw new Error("Сервер не подтвердил рублёвый счёт");
      const url = verifiedPaymentUrl(invoice.url); setPaymentUrl(url);
      setPaymentNote("Счёт создан. Оплатите его на странице X-Hub и вернитесь для проверки статуса. Повторное нажатие не создаёт второй счёт.");
      if (telegram.isInTelegram()) telegram.openLink(url);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось создать счёт"); }
    finally { inFlight.current = false; setBusy(false); }
  };
  if (!catalog) return <div className="catalog-page"><section className="catalog-section catalog-status" role={catalogError ? "alert" : "status"}>{catalogError || "Загружаем тарифы…"}</section></div>;
  const currentKind = order?.kind ?? kind;
  const amount = order ? order.quote.amount_minor / 100 : total;
  const methods = catalog.payments.filter(method => method.available);
  const cashMethods = methods.filter(method => ["sbp", "card", "sberpay"].includes(method.id));
  const chosen = methods.find(method => method.id === selectedMethod) ?? methods[0];
  const canPay = currentKind === "vpn" && chosen && (chosen.id !== "stars" || telegram.isInTelegram());
  const backToSelection = () => { setOrder(null); setPaymentUrl(""); setPaymentNote(""); setError(""); key.current = crypto.randomUUID(); };
  const primaryAction = !order ? !session ? <Link className="catalog-button catalog-button-primary" to={login}>Войти и продолжить <ArrowRight size={19} aria-hidden="true" /></Link> : demoMode ? <p role="status">Для покупки войдите в настоящий аккаунт. В демо-режиме заказы не создаются.</p> : <button type="submit" form="commerce-order-form" className="catalog-button catalog-button-primary" disabled={busy}>{busy ? "Сохраняем…" : `Продолжить · ${commerceMoney(total)}`}<ArrowRight size={19} aria-hidden="true" /></button> : <>
          {order.instructions_url ? <AccountLink className="catalog-button catalog-button-primary" to={order.instructions_url}>Настроить подключение <ArrowRight size={19} aria-hidden="true" /></AccountLink> : paymentUrl ? <a className="catalog-button catalog-button-primary" href={paymentUrl} target="_blank" rel="noreferrer">Перейти к оплате <ArrowRight size={19} aria-hidden="true" /></a> : <button type="button" className="catalog-button catalog-button-primary" disabled={busy || !canPay} onClick={() => chosen?.id === "stars" ? payStars() : chosen && payXhub(chosen.id)}>{busy ? "Создаём счёт…" : chosen ? `Оплатить ${commerceMoney(amount)} · ${chosen.title}` : "Оплата пока недоступна"}<ArrowRight size={19} aria-hidden="true" /></button>}
        </>;
  return <div className="catalog-page commerce-page">
    <Seo title="Подключить VPN и выбрать роутер" path="/shop" description="VPN от 450 ₽, роутеры MAX и ULTRA. Выберите срок, оплатите и подключите устройство." />
    <section className="catalog-section catalog-intro commerce-intro"><span className="catalog-kicker">[ TEA / Подключение ]</span><h1>{order ? "Оплата заказа" : "Подключите свой VPN"}</h1><p>{order ? "Проверьте сумму и выберите способ оплаты." : "Выберите срок. После оплаты поможем подключить телефон или компьютер."}</p>
      <ol className="commerce-steps" aria-label="Этапы подключения">{["Выбор", "Оплата", "Подключение"].map((label, index) => <li key={label} aria-current={index === (order ? 1 : 0) ? "step" : undefined} data-complete={order && index === 0 ? "true" : undefined}><span>{order && index === 0 ? <Check size={15} aria-hidden="true" /> : index + 1}</span>{label}</li>)}</ol>
    </section>
    <section className="catalog-section commerce-grid">
      {!order ? <form id="commerce-order-form" onSubmit={prepare} className="commerce-form">
        <fieldset disabled={busy} className="commerce-product-choice"><legend>Что подключаем</legend><div className="commerce-choices">{Object.entries(kindNames).map(([value, title]) => <label key={value}><input type="radio" name="purchase-kind" checked={kind === value} onChange={() => setKind(value as PurchaseKind)} /><span>{title}</span></label>)}</div></fieldset>
        {(hasRouter || kind === "router_renewal") && <fieldset disabled={busy}><legend>{kind === "router_renewal" ? "Продление домашнего доступа" : "Роутер с включённым VPN"}</legend>
          <label className="catalog-field"><span>Модель</span><select value={model} onChange={event => setModel(event.target.value as "max" | "ultra")}>{catalog.routers.map(item => <option key={item.model} value={item.model}>{item.name} · модель {item.speed_mbps} Мбит/с</option>)}</select></label>
          <label className="catalog-field"><span>Срок доступа</span><select value={routerMonths} onChange={event => setRouterMonths(Number(event.target.value))}>{kind === "router_renewal" && <option value={1}>1 месяц — {commerceMoney(product?.renewal_monthly_price ?? 2500)}</option>}{product?.plans.map(plan => <option key={plan.months} value={plan.months}>{plan.months} мес. — {commerceMoney(plan.price)}</option>)}</select></label>
          {kind === "router_renewal" && <label className="catalog-field"><span>ID вашего роутера</span><input required maxLength={100} value={routerId} onChange={event => setRouterId(event.target.value)} /><small>ID доступен в разделе «Мои роутеры». При продлении можно менять срок оплаты.</small></label>}
          <p className="catalog-footnote">Скорость зависит от подключения и нагрузки. Условия трафика домашнего доступа уточняются. {hasRouter && product?.shipping}</p>
        </fieldset>}
        {hasVpn && <fieldset disabled={busy} className="commerce-vpn-plans"><legend>{kind === "combined" ? "Отдельный VPN для личных устройств" : "На какой срок?"}</legend>
          <p className="commerce-included"><Smartphone size={18} aria-hidden="true" /> {catalog.vpn.devices} устройств · {catalog.vpn.monthly_traffic_gb} ГБ каждые 30 дней</p>
          {kind === "combined" && <p className="catalog-footnote">Домашний VPN уже включён в роутер. Здесь добавляется отдельная подписка для телефона и других устройств.</p>}
          <div className="commerce-plan-options" role="group" aria-label="Срок подписки">{catalog.vpn.plans.map(plan => {
            const base = catalog.vpn.plans.find(item => item.months === 1);
            const saving = base ? base.price * plan.months - plan.price : 0;
            return <label className="commerce-plan-option" key={plan.months}><input type="radio" name="vpn-period" checked={vpnMonths === plan.months} onChange={() => setVpnMonths(plan.months)} /><span><strong>{plan.months * 30} дней</strong><small>{plan.months > 1 ? `${commerceMoney(plan.price / plan.months)} за 30 дней` : "Для первого знакомства"}{saving > 0 ? ` · экономия ${commerceMoney(saving)}` : ""}</small></span><b>{commerceMoney(plan.price)}</b></label>;
          })}</div>
          <details className="commerce-addons" open={extraDevices > 0 || trafficPacks > 0 ? true : undefined}><summary>Добавить устройства или трафик <span aria-hidden="true">[ + ]</span></summary><div>
            <label className="catalog-field"><span>Дополнительные устройства · {commerceMoney(catalog.vpn.extra_device_monthly_price)}/мес. каждое</span><input type="number" min={0} max={5} step={1} value={extraDevices} onChange={event => setExtraDevices(Number(event.target.value))} /></label>
            <label className="catalog-field"><span>Пакеты по 100 ГБ · {commerceMoney(catalog.vpn.extra_100gb_price)} за пакет</span><input type="number" min={0} max={20} step={1} value={trafficPacks} onChange={event => setTrafficPacks(Number(event.target.value))} /><small>Дополнительный трафик действует первые 30 дней подписки. Квота общая для всех устройств этой покупки.</small></label>
          </div></details>
        </fieldset>}
        {hasRouter && session && <fieldset disabled={busy}><legend>Доставка роутера</legend><div className="commerce-delivery">{fields.map(field => <label key={field.name} className="catalog-field"><span>{field.title} *</span><input required name={field.name} type={field.type || "text"} autoComplete={field.autoComplete} maxLength={field.max} value={delivery[field.name]} onChange={event => setDelivery({ ...delivery, [field.name]: event.target.value })} /></label>)}</div><label className="catalog-field"><span>Комментарий</span><textarea maxLength={500} rows={2} value={delivery.note} onChange={event => setDelivery({ ...delivery, note: event.target.value })} /></label><p className="catalog-footnote">Адрес используется для организации доставки.</p></fieldset>}
        {hasRouter && !session && <p>Войдите в аккаунт, чтобы указать адрес доставки и сохранить заказ.</p>}
      </form> : <div className="commerce-form commerce-payment-panel"><div><button type="button" className="commerce-back" onClick={backToSelection}><ChevronLeft size={18} aria-hidden="true" /> Изменить состав · новый заказ</button><h2 ref={paymentHeading} tabIndex={-1}>Как оплатим?</h2></div>
        {order.delivery && <details className="commerce-addons"><summary>Доставка <span aria-hidden="true">[ + ]</span></summary><div><p>{order.delivery.recipient}</p><p>{[order.delivery.country, order.delivery.city, order.delivery.postal_code, order.delivery.address].join(", ")}</p><p>{order.delivery.phone} · {order.delivery.email}</p></div></details>}
        {currentKind !== "vpn" && <p className="catalog-notice">Заказ сохранён. Для роутера сначала согласуйте доставку и активацию с поддержкой. До согласования оплата недоступна.</p>}
        {currentKind === "vpn" && methods.length > 1 && <fieldset disabled={busy}><legend>Способ оплаты</legend><div className="commerce-choices">{methods.map(method => <label key={method.id}><input type="radio" name="payment-method" checked={chosen?.id === method.id} onChange={() => setSelectedMethod(method.id)} /><span>{method.title}</span></label>)}</div></fieldset>}
        {currentKind === "vpn" && cashMethods.length > 0 && chosen && ["sbp", "card", "sberpay"].includes(chosen.id) && <div className="commerce-form"><div className="commerce-payment-method"><ShieldCheck size={22} aria-hidden="true" /><div><strong>{chosen.title === "СБП" ? "Оплата через СБП" : chosen.title}</strong><p>На защищённой странице X-Hub{chosen.id === "sbp" ? " и в приложении вашего банка" : ""}.</p></div></div><label className="catalog-field"><span>Email плательщика</span><input type="email" autoComplete="email" maxLength={254} value={buyerEmail} onChange={event => setBuyerEmail(event.target.value)} placeholder="you@example.com" /></label><label className="catalog-field"><span>Телефон плательщика с кодом страны</span><input type="tel" autoComplete="tel" placeholder="+79001234567" maxLength={30} value={buyerPhone} onChange={event => setBuyerPhone(event.target.value)} /></label><label className="commerce-payment-consent"><input type="checkbox" checked={buyerConsent} onChange={event => setBuyerConsent(event.target.checked)} /><span>Согласен на обработку и передачу email, телефона и данных заказа X-Hub для оплаты согласно <Link to="/legal/privacy">политике конфиденциальности</Link>.</span></label></div>}
        {chosen?.id === "stars" && !telegram.isInTelegram() && <p>Для оплаты Stars откройте магазин в Telegram Mini App.</p>}
        <details className="commerce-addons"><summary>Другие способы оплаты <span aria-hidden="true">[ + ]</span></summary><div className="commerce-methods">{catalog.payments.filter(method => !method.available).map(method => <div key={method.id}><button type="button" className="catalog-button" disabled>{method.title} · скоро</button><p className="catalog-footnote">{method.reason}</p></div>)}</div></details>
        {currentKind === "vpn" && catalog.recurring?.available && <p className="catalog-footnote">После оплаты и активации можно отдельно подключить автопродление. Сумма и период будут показаны перед согласием; привязка подтверждается в банке.</p>}
      </div>}
      <aside className="commerce-summary"><span className="catalog-kicker">[ Ваш заказ ]</span><h2>{kindNames[currentKind]}</h2><strong className="commerce-total" aria-live="polite">{commerceMoney(amount)}</strong><span className="commerce-total-caption">За весь выбранный срок</span>
        {order ? <><p className="commerce-order-number">Заказ {order.id.slice(0, 8)} · {order.instructions_url ? "оплачен" : "ожидает оплаты"}</p><ul className="commerce-line-items">{order.quote.lines.map(line => <li key={line.code}><span>{line.title}</span><strong>{commerceMoney(line.amount_minor / 100)}</strong></li>)}</ul></> : <ul className="commerce-line-items">{hasVpn && <><li><span>VPN · {vpnMonths * 30} дней</span><strong>{commerceMoney(vpnPrice ?? 0)}</strong></li>{extraDevices > 0 && <li><span>Доп. устройства · {extraDevices}</span><strong>{commerceMoney(extraDevices * catalog.vpn.extra_device_monthly_price * vpnMonths)}</strong></li>}{trafficPacks > 0 && <li><span>Доп. трафик · {trafficPacks * 100} ГБ</span><strong>{commerceMoney(trafficPacks * catalog.vpn.extra_100gb_price)}</strong></li>}</>}{(hasRouter || kind === "router_renewal") && <li><span>{model.toUpperCase()} · {routerMonths} мес.</span><strong>{commerceMoney(routerPrice ?? 0)}</strong></li>}</ul>}
        {(order?.quote.physical ?? hasRouter) && <p className="catalog-footnote">Доставка рассчитывается отдельно и согласовывается до оплаты.</p>}
        <div className="commerce-main-action">{primaryAction}</div>
        {order && <>
          <AccountLink className="catalog-text-link" to={`/purchase/${encodeURIComponent(order.id)}/status`}>Статус платежа →</AccountLink>
          <button type="button" className="catalog-button" disabled={busy} onClick={() => { setBusy(true); refresh(order.id).catch(cause => setError(cause.message)).finally(() => setBusy(false)); }}>Проверить оплату</button>
        </>}
        {paymentNote && <p className="commerce-feedback" role="status">{paymentNote}</p>}{error && <p ref={errorPanel} className="commerce-feedback commerce-feedback-error" role="alert">{error}</p>}
        <p className="catalog-footnote">Оплачивая заказ, вы принимаете <Link to="/legal/terms">публичную оферту</Link>. <Link to="/legal/refund">Условия возврата</Link>.</p>
        <details className="commerce-seller"><summary>Продавец и реквизиты</summary><p className="catalog-footnote">{company.name}, БИН {company.bin}. <Link to="/legal/company">Реквизиты и контакты →</Link></p></details>
        {!tg && <a className="catalog-text-link" href={`${TELEGRAM_BOT_URL}?start=shop`} target="_blank" rel="noreferrer">Открыть в Telegram →</a>}
      </aside>
    </section>
    <div className="commerce-mobile-action" aria-label="Действие с заказом"><div><small>За весь срок</small><strong>{commerceMoney(amount)}</strong></div>{primaryAction}</div>
    {history.length > 0 && <section className="catalog-section commerce-purchases" id="orders"><div className="commerce-section-heading"><span className="catalog-kicker">[ История ]</span><h2>Ваши заказы</h2><p>Оплата, инструкции и управление автопродлением.</p></div><div className="commerce-history">{history.map(item => <article key={item.id}><div><strong>{kindNames[item.kind]} · {commerceMoney(item.quote.amount_minor / 100)}</strong><p>{item.instructions_url ? "Оплачен" : item.status === "refunded" ? "Платёж возвращён" : "Ожидает оплаты"}</p></div><AccountLink className="catalog-button" to={`/purchase/${encodeURIComponent(item.id)}/status`}>{item.instructions_url ? "Инструкция и автоплатёж →" : "Проверить статус →"}</AccountLink>{!item.instructions_url && item.status === "awaiting_payment" && <button type="button" className="catalog-button" onClick={() => { getPurchase(item.id).then(next => { setOrder(next); setPaymentUrl(""); }).catch(cause => setError(cause.message)); setPaymentNote("Состав заказа зафиксирован сервером."); }}>Продолжить оплату</button>}</article>)}</div></section>}
  </div>;
}
