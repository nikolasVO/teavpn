import { Link, useParams } from "react-router-dom";
import { FileText } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { LEGAL_DOCS, type LegalDocId } from "@/content/legal";
import { cn } from "@/lib/utils";
import NotFoundPage from "./NotFoundPage";
import "@/styles/legal.css";

const PLACEHOLDER_RE = /(\[ПЛЕЙСХОЛДЕР:[^\]]*\])/g;

function WithPlaceholders({ text }: { text: string }) {
  return (
    <>
      {text.split(PLACEHOLDER_RE).map((part, i) =>
        part.startsWith("[ПЛЕЙСХОЛДЕР") ? (
          <mark key={i} data-testid="legal-placeholder" className="placeholder-mark">{part}</mark>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  );
}

export default function LegalPage() {
  const { doc } = useParams();
  const data = doc && doc in LEGAL_DOCS ? LEGAL_DOCS[doc as LegalDocId] : undefined;
  if (!data) return <NotFoundPage />;

  return (
    <>
      <Seo title={data.title} path={`/legal/${data.id}`} description={data.description} />
      <section className="legal-page pb-16 pt-28 sm:pt-36">
        <div className="container-x grid gap-10 lg:grid-cols-[240px_1fr] lg:gap-16">
          <nav aria-label="Документы" className="flex gap-2 overflow-x-auto pb-2 lg:sticky lg:top-28 lg:flex-col lg:self-start lg:overflow-visible">
            <Link to="/legal/company" className="shrink-0 rounded-xl px-4 py-2.5 text-sm font-medium text-muted-foreground hover:bg-muted/60 hover:text-foreground">Реквизиты и контакты</Link>
            {Object.values(LEGAL_DOCS).map((d) => (
              <Link
                key={d.id}
                to={`/legal/${d.id}`}
                data-testid={`legal-nav-${d.id}`}
                className={cn(
                  "shrink-0 rounded-xl px-4 py-2.5 text-sm font-medium transition-colors",
                  d.id === data.id ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                )}
              >
                {d.title}
              </Link>
            ))}
          </nav>
          <article data-testid={`legal-doc-${data.id}`} className="glass min-w-0 rounded-3xl p-6 sm:p-10">
            {!data.edition && <div className="mb-6 inline-flex items-center gap-2 rounded-full bg-warning/10 px-3 py-1 text-xs font-semibold text-warning">
              <FileText className="size-3.5" /> Шаблон: заполните поля и согласуйте текст с юристом
            </div>}
            <h1 data-testid="legal-title" className="text-2xl font-bold leading-tight tracking-tight sm:text-3xl">{data.title}</h1>
            {data.edition && <p className="legal-edition">Редакция от {data.edition}</p>}
            {data.id === "terms" && <div className="legal-actions"><a href="/offer.html">Версия для сохранения и печати</a><a href="#referrals">Реферальная программа</a></div>}
            <div className="mt-8 space-y-8">
              {data.sections.map((s) => (
                <section key={s.title} id={s.id}>
                  <h2 className="text-base font-semibold sm:text-lg">{s.title}</h2>
                  <div className="mt-3 space-y-3 text-sm leading-relaxed text-muted-foreground">
                    {s.paragraphs.map((p) => (
                      <p key={p}><WithPlaceholders text={p} /></p>
                    ))}
                  </div>
                  {s.table && <div className="legal-table-scroll" role="region" aria-label={s.table.caption} tabIndex={0}><table>
                    <caption>{s.table.caption}</caption>
                    <thead><tr>{s.table.columns.map(column => <th scope="col" key={column}>{column}</th>)}</tr></thead>
                    <tbody>{s.table.rows.map(row => <tr key={row[0] + row[1]}>{row.map((cell, index) => index === 0 ? <th scope="row" key={index}>{cell}</th> : <td key={index}>{cell}</td>)}</tr>)}</tbody>
                  </table></div>}
                </section>
              ))}
            </div>
          </article>
        </div>
      </section>
    </>
  );
}
