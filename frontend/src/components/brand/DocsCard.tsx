import { ExternalLink, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";

export const DOCS_PDF_URL = "/docs/VPN_TEA_Frontend_Docs.pdf";

export function DocsCard() {
  return (
    <div data-testid="brand-docs-card" className="glass flex flex-col gap-4 rounded-3xl p-5 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-3">
        <FileText className="mt-0.5 size-6 shrink-0 text-primary" />
        <div>
          <p className="font-display text-sm font-semibold">VPN TEA — Frontend. Документация для разработчиков</p>
          <p className="mt-1 text-xs text-muted-foreground">PDF, A4, 40 страниц · ноябрь 2026 · архитектура, типы, API, авторизация, платежи, Telegram, поддержка, смена домена</p>
        </div>
      </div>
      <div className="flex w-full min-w-0 flex-wrap gap-2 sm:w-auto">
        <Button asChild data-testid="brand-docs-download" className="h-auto w-full max-w-full whitespace-normal py-2.5 text-left sm:w-auto">
          <a href={DOCS_PDF_URL} download="VPN_TEA_Frontend_Docs.pdf"><FileText /> Документация для разработчиков (PDF)</a>
        </Button>
        <Button asChild variant="ghost" data-testid="brand-docs-open">
          <a href={DOCS_PDF_URL} target="_blank" rel="noreferrer"><ExternalLink /> Открыть</a>
        </Button>
      </div>
    </div>
  );
}
