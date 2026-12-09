import { useParams } from "react-router-dom";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { ArrowLeft } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { HelpArticleBody, HelpArticleList, HelpSupportCta } from "@/components/help/HelpParts";
import { HELP_CATEGORIES, articlesByCategory, getHelpArticle } from "@/content/help";
import NotFoundPage from "@/pages/NotFoundPage";
import { ArticleFeedback } from "@/components/help/ArticleFeedback";

export default function HelpArticlePage() {
  const { slug } = useParams();
  const article = getHelpArticle(slug);
  if (!article) return <NotFoundPage />;
  const category = HELP_CATEGORIES.find((c) => c.id === article.category);
  const related = articlesByCategory(article.category).filter((a) => a.slug !== article.slug);
  return (
    <>
      <Seo title={`${article.title} — База знаний`} path={`/help/${article.slug}`} description={article.summary} />
      <section className="help-article-page pb-16 pt-28 sm:pt-36">
        <div className="container-x max-w-3xl">
          <Link to="/help" data-testid="help-back-link" className="inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-primary"><ArrowLeft className="size-4" /> База знаний</Link>
          <p className="mt-6 text-xs font-bold uppercase tracking-[0.18em] text-primary">{category?.title}</p>
          <h1 data-testid="help-article-title" className="mt-3 font-display text-3xl font-bold leading-tight sm:text-4xl">{article.title}</h1>
          <p className="mt-3 text-muted-foreground">{article.summary}</p>
          <div className="glass mt-8 rounded-3xl p-5 sm:p-8"><HelpArticleBody article={article} /></div>
          <div className="mt-8"><ArticleFeedback key={article.slug} slug={article.slug} /></div>
          <HelpSupportCta className="mt-8" />
          {related.length > 0 && (
            <div className="mt-12">
              <h2 className="mb-4 font-display text-base font-semibold">Ещё в разделе «{category?.title}»</h2>
              <HelpArticleList articles={related} hrefFor={(s) => `/help/${s}`} testIdPrefix="help-related" />
            </div>
          )}
        </div>
      </section>
    </>
  );
}
