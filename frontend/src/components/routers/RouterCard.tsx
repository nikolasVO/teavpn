import { AccountLink as Link } from "@/lib/accountNavigation";
import { RouterViewer } from "@/components/routers/RouterViewer";
import { routerStockLabel, type RouterProduct } from "@/config/routerCatalog";
import { formatCatalogMoney } from "@/config/subscriptionPresentation";

export function RouterCard({ product }: { product: RouterProduct }) {
  return (
    <article className="catalog-router-card" data-testid={`router-card-${product.model}`}>
      <div className="catalog-panel-top"><span>{product.code} / HOME NETWORK</span><span>[ {product.model.toUpperCase()} ]</span></div>
      <div className="catalog-router-card-view"><RouterViewer variant={product.model} interactive autoRotate /><span className="catalog-model-caption">&lt; DRAG TO ROTATE &gt;</span></div>
      <div className="catalog-router-card-body">
        <span className="catalog-kicker">{routerStockLabel(product.stock)}</span>
        <h2>TeaVPN Router <em>{product.model.toUpperCase()}</em></h2><p>{product.description}</p>
        <dl className="catalog-device-specs">{product.specifications.slice(0, 3).map((specification) => <div key={specification.label}><dt>{specification.label}</dt><dd>{specification.value ?? "Уточняется"}</dd></div>)}</dl>
        <div className="catalog-router-card-price"><span>СТОИМОСТЬ</span><strong>{product.price === null ? "Уточняется" : formatCatalogMoney(product.price, product.currency)}</strong></div>
        <div className="catalog-card-actions"><Link to={`/routers/${product.model}`} className="catalog-button catalog-button-primary">ОБ УСТРОЙСТВЕ <span>↗</span></Link><Link to={`/routers/${product.model}/order`} className="catalog-text-link">УТОЧНИТЬ ЗАКАЗ ↗</Link></div>
      </div>
    </article>
  );
}
