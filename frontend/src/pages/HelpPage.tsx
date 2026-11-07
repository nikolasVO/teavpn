import { useState } from "react";
import { BookOpen, SearchX } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { SectionHeading } from "@/components/common/SectionHeading";
import { EmptyState } from "@/components/common/EmptyState";
import { HelpArticleList, HelpSearchField, HelpSupportCta } from "@/components/help/HelpParts";
import { HELP_CATEGORIES, articlesByCategory, searchHelp } from "@/content/help";

const href = (slug: string) => `/help/${slug}`;

export default function HelpPage() {
  const [query, setQuery] = useState("");
  const results = query.trim() ? searchHelp(query) : null;
  return (
    <>
      <Seo title="База знаний" path="/help" description="Ответы на частые вопросы: VPN не подключается, низкая скорость, оплата и продление, настройка Happ, Hiddify и v2rayNG." />
      <section className="pb-16 pt-28 sm:pt-36">
        <div className="container-x max-w-4xl">
          <SectionHeading as="h1" testId="help-page-title" eyebrow="База знаний" title="Чем помочь?" description="Короткие практичные инструкции. Если ответа нет — напишите в поддержку в Telegram." />
          <div className="mt-10"><HelpSearchField value={query} onChange={setQuery} /></div>
          {results ? (
            <div data-testid="help-search-results" className="mt-8">
              {results.length ? (
                <HelpArticleList articles={results} hrefFor={href} />
              ) : (
                <EmptyState testId="help-search-empty" icon={SearchX} title="Ничего не нашлось" description="Попробуйте другие слова или напишите в поддержку." />
              )}
            </div>
          ) : (
            <div className="mt-10 space-y-10">
              {HELP_CATEGORIES.map((c) => (
                <section key={c.id} data-testid={`help-category-${c.id}`}>
                  <div className="mb-4 flex items-center gap-3">
                    <span className="grid size-9 place-items-center rounded-xl bg-primary/10 text-primary"><BookOpen className="size-4" /></span>
                    <div>
                      <h2 className="font-display text-base font-semibold">{c.title}</h2>
                      <p className="text-xs text-muted-foreground">{c.description}</p>
                    </div>
                  </div>
                  <HelpArticleList articles={articlesByCategory(c.id)} hrefFor={href} />
                </section>
              ))}
            </div>
          )}
          <HelpSupportCta className="mt-12" />
        </div>
      </section>
    </>
  );
}
