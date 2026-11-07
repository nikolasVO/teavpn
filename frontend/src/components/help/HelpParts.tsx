import { Link } from "react-router-dom";
import { AlertCircle, ChevronRight, ExternalLink, MessageCircle, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SITE_URL } from "@/config/brand";
import { supportDeepLink } from "@/config/support";
import type { HelpArticle } from "@/content/help";
import { cn } from "@/lib/utils";
import { telegram } from "@/telegram";
import { SupportHoursStatus } from "@/components/support/SupportHours";

export function HelpSearchField({ value, onChange, testId = "help-search" }: { value: string; onChange: (v: string) => void; testId?: string }) {
  return (
    <div className="relative">
      <Search className="pointer-events-none absolute left-4 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
      <Input data-testid={testId} type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder="Поиск по статьям: оплата, скорость, Happ…" aria-label="Поиск по базе знаний" className="h-12 pl-11" />
    </div>
  );
}

export function HelpArticleList({ articles, hrefFor, testIdPrefix = "help-article" }: { articles: HelpArticle[]; hrefFor: (slug: string) => string; testIdPrefix?: string }) {
  return (
    <ul className="space-y-2">
      {articles.map((a) => (
        <li key={a.slug}>
          <Link to={hrefFor(a.slug)} data-testid={`${testIdPrefix}-${a.slug}`} className="glass card-hover flex min-h-[56px] items-center gap-3 rounded-2xl p-4">
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold">{a.title}</span>
              <span className="mt-0.5 block text-xs text-muted-foreground">{a.summary}</span>
            </span>
            <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function HelpArticleBody({ article, inMiniApp = false }: { article: HelpArticle; inMiniApp?: boolean }) {
  return (
    <div data-testid="help-article-body" className="space-y-5 text-sm leading-relaxed">
      {article.intro && <p>{article.intro}</p>}
      {article.steps && (
        <ol className="space-y-3">
          {article.steps.map((s, i) => (
            <li key={s} className="flex gap-3">
              <span className="grid size-7 shrink-0 place-items-center rounded-full bg-primary/10 text-xs font-bold text-primary">{i + 1}</span>
              <span className="pt-1">{s}</span>
            </li>
          ))}
        </ol>
      )}
      {article.paragraphs?.map((p) => <p key={p} className="text-muted-foreground">{p}</p>)}
      {article.note && (
        <p className="flex gap-2.5 rounded-2xl border border-warning/30 bg-warning/[0.07] p-4 text-xs">
          <AlertCircle className="mt-0.5 size-4 shrink-0 text-warning" /> {article.note}
        </p>
      )}
      {article.links && (
        <div className="flex flex-wrap gap-2">
          {article.links.map((l) =>
            inMiniApp ? (
              <Button key={l.to} size="sm" variant="outline" onClick={() => telegram.openLink(`${SITE_URL}${l.to}`)}><ExternalLink /> {l.label}</Button>
            ) : (
              <Button key={l.to} asChild size="sm" variant="outline"><Link to={l.to}>{l.label} <ChevronRight /></Link></Button>
            ),
          )}
        </div>
      )}
    </div>
  );
}

export function HelpSupportCta({ inMiniApp = false, className, testId = "help-support-cta" }: { inMiniApp?: boolean; className?: string; testId?: string }) {
  const url = supportDeepLink("kb", "std");
  return (
    <div className={cn("glass flex flex-col gap-4 rounded-3xl p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6", className)}>
      <div>
        <p className="font-display text-sm font-semibold">Не нашли ответ?</p>
        <p className="mt-1 text-xs text-muted-foreground">Напишите в поддержку в Telegram — поможем разобраться.</p>
        <SupportHoursStatus className="mt-3" testId={`${testId}-hours`} />
      </div>
      {inMiniApp ? (
        <Button size="lg" data-testid={testId} onClick={() => telegram.openTelegramLink(url)}><MessageCircle /> Написать в поддержку</Button>
      ) : (
        <Button asChild size="lg" data-testid={testId}><a href={url} target="_blank" rel="noreferrer"><MessageCircle /> Написать в поддержку</a></Button>
      )}
    </div>
  );
}
