import { useState } from "react";
import { useParams } from "react-router-dom";
import { SearchX } from "lucide-react";
import { EmptyState } from "@/components/common/EmptyState";
import { HelpArticleBody, HelpArticleList, HelpSearchField, HelpSupportCta } from "@/components/help/HelpParts";
import { HELP_CATEGORIES, articlesByCategory, getHelpArticle, searchHelp } from "@/content/help";
import { TgScreen } from "../TgLayout";
import { ArticleFeedback } from "@/components/help/ArticleFeedback";

const href = (slug: string) => `/tg/help/${slug}`;

export function TgHelpScreen() {
  const [query, setQuery] = useState("");
  const results = query.trim() ? searchHelp(query) : null;
  return (
    <TgScreen title="База знаний" back="/tg/support" testId="tg-help">
      <HelpSearchField value={query} onChange={setQuery} testId="tg-help-search" />
      {results ? (
        results.length ? <HelpArticleList articles={results} hrefFor={href} testIdPrefix="tg-help-article" /> : <EmptyState testId="tg-help-empty" icon={SearchX} title="Ничего не нашлось" />
      ) : (
        HELP_CATEGORIES.map((c) => (
          <section key={c.id} className="space-y-2">
            <p className="px-1 text-xs font-bold uppercase tracking-wider text-muted-foreground">{c.title}</p>
            <HelpArticleList articles={articlesByCategory(c.id)} hrefFor={href} testIdPrefix="tg-help-article" />
          </section>
        ))
      )}
      <HelpSupportCta inMiniApp testId="tg-help-support-cta" />
    </TgScreen>
  );
}

export function TgHelpArticleScreen() {
  const { slug } = useParams();
  const article = getHelpArticle(slug);
  return (
    <TgScreen title="База знаний" back="/tg/help" testId="tg-help-article">
      {article ? (
        <>
          <h1 data-testid="tg-help-article-title" className="font-display text-lg font-bold leading-snug">{article.title}</h1>
          <div className="glass rounded-3xl p-4"><HelpArticleBody article={article} inMiniApp /></div>
          <ArticleFeedback key={article.slug} slug={article.slug} inMiniApp />
        </>
      ) : (
        <EmptyState title="Статья не найдена" />
      )}
      <HelpSupportCta inMiniApp testId="tg-help-support-cta" />
    </TgScreen>
  );
}
