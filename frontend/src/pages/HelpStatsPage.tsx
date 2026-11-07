import { Link } from "react-router-dom";
import { BarChart3, ThumbsDown, ThumbsUp } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { SectionHeading } from "@/components/common/SectionHeading";
import { DataBoundary } from "@/components/common/DataBoundary";
import { EmptyState } from "@/components/common/EmptyState";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { cn } from "@/lib/utils";

const pctCls = (p: number | null) => (p === null ? "text-muted-foreground" : p < 60 ? "text-destructive" : p < 80 ? "text-warning" : "text-success");

export default function HelpStatsPage() {
  const { demoMode } = useDemoMode();
  const query = useServiceQuery((s) => s.getArticleFeedbackStats());
  return (
    <>
      <Seo title="Статистика базы знаний" path="/help/stats" description="Демо-статистика отзывов о статьях базы знаний." noindex />
      <section className="pb-16 pt-28 sm:pt-36">
        <div className="container-x max-w-5xl">
          <SectionHeading as="h1" testId="help-stats-title" eyebrow="База знаний" title="Отзывы о статьях" description="Сначала — статьи, которые помогают хуже всего." />
          <p data-testid="help-stats-demo-label" className="mt-6 inline-flex items-center gap-2 rounded-full border border-warning/40 bg-warning/10 px-3 py-1.5 text-xs font-semibold text-warning">
            <BarChart3 className="size-3.5" /> Демо-статистика — реальные данные появятся после подключения backend
          </p>
          <div className="mt-8">
            {!demoMode ? (
              <EmptyState testId="help-stats-unavailable" title="Статистика будет доступна после подключения сервиса" />
            ) : (
              <DataBoundary query={query} skeleton={<LoadingSkeleton count={4} />}>
                {(rows) => (
                  <div className="glass overflow-x-auto rounded-3xl">
                    <table data-testid="help-stats-table" className="w-full min-w-[640px] text-sm">
                      <thead>
                        <tr className="border-b border-border/60 text-left text-xs uppercase tracking-wider text-muted-foreground">
                          <th className="p-4 font-semibold">Статья</th>
                          <th className="p-4 font-semibold"><ThumbsUp className="inline size-3.5" /> Да</th>
                          <th className="p-4 font-semibold"><ThumbsDown className="inline size-3.5" /> Нет</th>
                          <th className="p-4 font-semibold">Помогла</th>
                          <th className="p-4 font-semibold">Частые причины</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((r) => (
                          <tr key={r.slug} data-testid={`help-stats-row-${r.slug}`} className="border-b border-border/40 last:border-0">
                            <td className="p-4"><Link to={`/help/${r.slug}`} className="font-semibold hover:text-primary">{r.title}</Link></td>
                            <td className="p-4 tabular-nums">{r.up}</td>
                            <td className="p-4 tabular-nums">{r.down}</td>
                            <td data-testid={`help-stats-pct-${r.slug}`} className={cn("p-4 font-bold tabular-nums", pctCls(r.helpfulPct))}>{r.helpfulPct === null ? "—" : `${r.helpfulPct}%`}</td>
                            <td className="p-4 text-xs text-muted-foreground">{r.topReasons.length ? r.topReasons.map((t) => `${t.reason} (${t.count})`).join(", ") : "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </DataBoundary>
            )}
          </div>
        </div>
      </section>
    </>
  );
}
