import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Seo } from "@/components/common/Seo";
import { SUPPORT_TELEGRAM_URL } from "@/config/brand";
import { EMPTY_ROUTER_DELIVERY, getRouterProduct, validateRouterDelivery, type RouterDeliveryDraft, type RouterDeliveryErrors, type RouterOrderDraft } from "@/config/routerCatalog";
import { formatCatalogMoney } from "@/config/subscriptionPresentation";
import "@/styles/catalog.css";

type DeliveryFieldName = Exclude<keyof RouterDeliveryDraft, "note" | "bundleId">;
const DELIVERY_FIELDS: { name: DeliveryFieldName; label: string; autoComplete: string; type?: string; required?: boolean; placeholder?: string; maxLength: number }[] = [
  { name: "recipient", label: "Получатель", autoComplete: "shipping name", required: true, placeholder: "Имя и фамилия", maxLength: 120 },
  { name: "email", label: "Email для связи", autoComplete: "email", type: "email", required: true, placeholder: "you@example.com", maxLength: 254 },
  { name: "phone", label: "Телефон · необязательно", autoComplete: "shipping tel", type: "tel", maxLength: 25 },
  { name: "country", label: "Страна доставки", autoComplete: "shipping country-name", required: true, maxLength: 80 },
  { name: "city", label: "Город", autoComplete: "shipping address-level2", required: true, maxLength: 100 },
  { name: "postalCode", label: "Индекс · необязательно", autoComplete: "shipping postal-code", maxLength: 12 },
  { name: "address", label: "Адрес доставки", autoComplete: "shipping street-address", required: true, placeholder: "Улица, дом, квартира", maxLength: 250 },
];

export default function RouterOrderPage() {
  const { model } = useParams();
  const product = getRouterProduct(model);
  const [delivery, setDelivery] = useState<RouterDeliveryDraft>({ ...EMPTY_ROUTER_DELIVERY });
  const [errors, setErrors] = useState<RouterDeliveryErrors>({});
  const [draft, setDraft] = useState<RouterOrderDraft | null>(null);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const reviewHeadingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    setDelivery({ ...EMPTY_ROUTER_DELIVERY });
    setErrors({});
    setDraft(null);
    setCopied(false);
    setCopyError(false);
  }, [model]);

  useEffect(() => {
    if (draft) reviewHeadingRef.current?.focus();
  }, [draft]);

  if (!product) return <div className="catalog-page"><section className="catalog-section catalog-status"><h1>[ 404 ] Устройство не найдено</h1><Link to="/routers" className="catalog-button">К КАТАЛОГУ ↗</Link></section></div>;
  const bundles = product.bundles.filter((bundle) => bundle.confirmed);
  const selectedBundle = bundles.find((bundle) => bundle.id === delivery.bundleId);
  const price = selectedBundle?.price ?? product.price;

  const updateField = (name: keyof RouterDeliveryDraft, value: string) => {
    setDelivery((previous) => ({ ...previous, [name]: value }));
    setErrors((previous) => ({ ...previous, [name]: undefined }));
    if (name === "bundleId") setCopied(false);
  };

  const review = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const validation = validateRouterDelivery(delivery, product);
    setErrors(validation);
    const firstInvalidField = Object.keys(validation)[0];
    if (firstInvalidField) {
      const field = formRef.current?.elements.namedItem(firstInvalidField);
      if (field instanceof HTMLElement) field.focus();
      return;
    }
    setDraft({ model: product.model, delivery: { ...delivery }, status: "not_submitted", payment: "unavailable" });
  };

  const copyRequest = async () => {
    setCopied(false);
    setCopyError(false);
    try {
      // Deliberately omit delivery details from the share text. Telegram only
      // receives a message when the user explicitly sends one themselves.
      await navigator.clipboard.writeText(`Здравствуйте! Хочу уточнить заказ ${product.name}. Комплектация: ${selectedBundle?.title ?? "требует уточнения"}. Подскажите, пожалуйста, цену, наличие, доставку и условия VPN-подписки.`);
      setCopied(true);
    } catch { setCopyError(true); }
  };

  return <div className="catalog-page">
    <Seo title={`Запрос на ${product.name}`} path={`/routers/${product.model}/order`} description="Подготовка запроса на роутер TeaVPN. Уточните наличие, стоимость и условия доставки перед оформлением." noindex />
    <section className="catalog-section catalog-order-page">
      <Link to={`/routers/${product.model}`} className="catalog-text-link catalog-back">&lt; К УСТРОЙСТВУ</Link>
      <div className="catalog-kicker">&gt; ROUTER_REQUEST / {draft ? "02_REVIEW" : "01_PREPARE"}</div>
      <h1>{draft ? "Проверьте черновик." : "Начнём с деталей."}</h1>
      <div className="catalog-notice catalog-order-notice" role="status"><b>[ ЧЕРНОВИК · НЕ ОТПРАВЛЕН ]</b><p>Онлайн-заказы и оплата роутеров ещё не подключены. Эта форма проверяет данные только в открытой вкладке. Для согласования цены, наличия и доставки обратитесь в поддержку. Данные формы автоматически туда не отправляются.</p></div>
      <div className="catalog-order-grid">
        <div>
          {!draft ? <form ref={formRef} onSubmit={review} noValidate className="catalog-delivery-form" data-testid="router-delivery-form">
            <h2><span>[ 01 ]</span> Комплектация</h2>
            {bundles.length ? <label className="catalog-field"><span>Подтверждённый вариант</span><select name="bundleId" value={delivery.bundleId} onChange={(event) => updateField("bundleId", event.target.value)} aria-invalid={Boolean(errors.bundleId)} aria-describedby={errors.bundleId ? "router-bundle-error" : undefined}><option value="">Уточнить комплектацию</option>{bundles.map((bundle) => <option key={bundle.id} value={bundle.id}>{bundle.title} — {formatCatalogMoney(bundle.price, product.currency)}</option>)}</select>{selectedBundle && <small>{selectedBundle.description}</small>}{errors.bundleId && <small id="router-bundle-error" role="alert">{errors.bundleId}</small>}</label> : <div className="catalog-order-placeholder"><span>[ — ]</span><p>Подтверждённых вариантов комплектации пока нет. Согласуйте содержимое поставки и условия VPN-доступа с поддержкой.</p></div>}
            <h2><span>[ 02 ]</span> Данные для доставки</h2><p className="catalog-form-explanation">Проверьте адрес заранее. Поддержка отдельно подтвердит возможность и стоимость доставки.</p>
            <div className="catalog-form-fields">{DELIVERY_FIELDS.map((field) => <label className={`catalog-field ${field.name === "address" ? "catalog-field-wide" : ""}`} key={field.name} htmlFor={`router-${field.name}`}><span>{field.label}{field.required && " *"}</span><input id={`router-${field.name}`} name={field.name} type={field.type ?? "text"} autoComplete={field.autoComplete} required={field.required} placeholder={field.placeholder} maxLength={field.maxLength} value={delivery[field.name]} onChange={(event) => updateField(field.name, event.target.value)} aria-invalid={Boolean(errors[field.name])} aria-describedby={errors[field.name] ? `router-${field.name}-error` : undefined} />{errors[field.name] && <small id={`router-${field.name}-error`} role="alert">{errors[field.name]}</small>}</label>)}<label className="catalog-field catalog-field-wide" htmlFor="router-note"><span>Комментарий · необязательно</span><textarea id="router-note" name="note" maxLength={500} rows={3} value={delivery.note} placeholder="Пожелания к доставке или комплектации" onChange={(event) => updateField("note", event.target.value)} aria-invalid={Boolean(errors.note)} aria-describedby={errors.note ? "router-note-error" : undefined} />{errors.note && <small id="router-note-error" role="alert">{errors.note}</small>}</label></div>
            <p className="catalog-footnote">* Обязательные поля для проверки черновика. Данные исчезнут после ухода со страницы и не сохраняются в браузере.</p>
            <button type="submit" className="catalog-button catalog-button-primary" data-testid="router-prepare-draft">ПРОВЕРИТЬ ЧЕРНОВИК <span>↗</span></button>
          </form> : <div className="catalog-draft-review" data-testid="router-order-draft"><h2 ref={reviewHeadingRef} tabIndex={-1}><span>[ 02 ]</span> Подготовленные данные</h2><dl className="catalog-device-specs"><div><dt>Получатель</dt><dd>{draft.delivery.recipient}</dd></div><div><dt>Email</dt><dd>{draft.delivery.email}</dd></div>{draft.delivery.phone && <div><dt>Телефон</dt><dd>{draft.delivery.phone}</dd></div>}<div><dt>Доставка</dt><dd>{[draft.delivery.country, draft.delivery.city, draft.delivery.postalCode, draft.delivery.address].filter(Boolean).join(", ")}</dd></div>{draft.delivery.note && <div><dt>Комментарий</dt><dd>{draft.delivery.note}</dd></div>}</dl><p className="catalog-footnote">Это черновик, а не созданный заказ. Номер заказа не присвоен; оплата недоступна.</p><button className="catalog-button" type="button" onClick={() => setDraft(null)}>ИЗМЕНИТЬ ДАННЫЕ &lt;</button></div>}
        </div>
        <aside className="catalog-order-summary"><div className="catalog-panel-top"><span>REQUEST_SUMMARY</span><span>[ {product.model.toUpperCase()} ]</span></div><div className="catalog-order-summary-body"><div className="catalog-order-art" aria-hidden="true">{`    |        |\n    |        |\n  +------------+\n /  TEA / VPN /|\n+------------+ |\n|  : : :  o  |/\n+------------+`}</div><h2>{product.name}</h2><dl className="catalog-device-specs"><div><dt>Комплектация</dt><dd>{selectedBundle?.title ?? "Уточняется"}</dd></div><div><dt>Устройство</dt><dd>{price === null ? "Цена уточняется" : formatCatalogMoney(price, product.currency)}</dd></div><div><dt>Доставка</dt><dd>Уточняется</dd></div><div><dt>VPN-подписка</dt><dd>{product.includedAccess ?? "Условия уточняются"}</dd></div><div><dt>Оплата</dt><dd>Не подключена</dd></div></dl><div className="catalog-order-total"><span>ИТОГО</span><strong>{price === null ? "Требует согласования" : "После расчёта доставки"}</strong></div><p className="catalog-footnote">Уточните условия у команды TeaVPN. Сообщение отправляете вы сами.</p><a className="catalog-button catalog-button-primary" href={SUPPORT_TELEGRAM_URL} target="_blank" rel="noreferrer">ПОДДЕРЖКА В TELEGRAM <span>↗</span></a><button className="catalog-text-link catalog-copy-request" type="button" onClick={copyRequest}>{copied ? "[ ✓ ] ТЕКСТ ЗАПРОСА СКОПИРОВАН" : "[ + ] СКОПИРОВАТЬ ТЕКСТ ЗАПРОСА"}</button><p className="catalog-footnote" aria-live="polite">{copyError ? "Не удалось скопировать. Откройте поддержку и укажите название устройства." : "Текст запроса содержит только модель и вопросы об условиях, без ваших данных доставки."}</p></div></aside>
      </div>
    </section>
  </div>;
}
