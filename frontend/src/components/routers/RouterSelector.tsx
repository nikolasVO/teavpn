import type { RouterModel } from "@/config/routerCatalog";

export function RouterSelector({ value, onChange }: { value: RouterModel; onChange: (model: RouterModel) => void }) {
  return <div className="catalog-router-selector" role="group" aria-label="Модель роутера">{(["max", "ultra"] as const).map((model) => <button key={model} type="button" aria-pressed={value === model} onClick={() => onChange(model)} data-testid={`router-select-${model}`}><span aria-hidden="true">{value === model ? "[x]" : "[ ]"}</span> ROUTER {model.toUpperCase()}</button>)}</div>;
}
