import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { getPurchaseInstructions, type PurchaseInstructions } from "@/services/commerce";
import { Seo } from "@/components/common/Seo";
import "@/styles/catalog.css";
import "@/styles/commerce.css";

export default function PurchaseInstructionsPage() {
  const { orderId = "" } = useParams(); const location = useLocation(); const { session } = useAuth();
  const [data, setData] = useState<PurchaseInstructions | null>(null); const [error, setError] = useState("");
  useEffect(() => { let alive = true; setData(null); setError(""); if (session) getPurchaseInstructions(orderId).then(value => { if (alive) setData(value); }).catch(cause => { if (alive) setError(cause.message); }); return () => { alive = false; }; }, [orderId, session]);
  return <div className="catalog-page"><Seo title="Инструкция по вашей покупке" description="Инструкция TeaVPN для оплаченной VPN-подписки, роутера или комплекта." path={location.pathname} noindex /><section className="catalog-section catalog-intro"><div className="catalog-kicker">&gt; TEAVPN / GET STARTED</div><h1>Ваше подключение.<br /><em>Шаг за шагом.</em></h1>
    {!session ? <Link className="catalog-button" to={`/login?redirect=${encodeURIComponent(location.pathname)}`}>ВОЙТИ И ОТКРЫТЬ ИНСТРУКЦИЮ ↗</Link> : error ? <p role="alert">{error}</p> : !data ? <p role="status">Проверяем вашу покупку…</p> : <>
      <p>Оплата подтверждена.</p>{data.fulfillment_status !== "fulfilled" && <p className="catalog-notice">Заказ обрабатывается. Подключение появится в кабинете после активации. Для роутера отдельно подтвердим доставку.</p>}
      {data.sections.map(section => <article key={section.title} className="commerce-instructions"><h2>{section.title}</h2><ol>{section.steps.map(step => <li key={step}>{step}</li>)}</ol><div className="commerce-choices">{section.links.map(link => <Link className="catalog-button" key={link.url} to={link.url}>{link.title} ↗</Link>)}</div>{section.app_store && <p><button type="button" className="catalog-button" disabled>{section.app_store}</button></p>}</article>)}
    </>}
  </section></div>;
}
