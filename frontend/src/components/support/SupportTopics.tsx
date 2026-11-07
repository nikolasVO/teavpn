import { Link } from "react-router-dom";
import { ArrowLeft, ChevronRight, MessageCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { KB_ENTRY, SUPPORT_TOPICS, type SupportTopic } from "@/config/support";
import { getHelpArticle } from "@/content/help";
import { cn } from "@/lib/utils";

interface TopicPickerProps {
  onPick: (t: SupportTopic) => void;
  kbHref: string;
  testIdPrefix?: string;
  compact?: boolean;
}

export function TopicPicker({ onPick, kbHref, testIdPrefix = "support-topic", compact = false }: TopicPickerProps) {
  const btn = "glass card-hover flex min-h-[56px] w-full items-center gap-3 rounded-2xl p-3.5 text-left";
  const KbIcon = KB_ENTRY.icon;
  return (
    <div data-testid={`${testIdPrefix}-picker`} className={cn("grid gap-2.5", !compact && "sm:grid-cols-2")}>
      {SUPPORT_TOPICS.map((t) => (
        <button key={t.id} type="button" data-testid={`${testIdPrefix}-${t.id}`} onClick={() => onPick(t)} className={btn}>
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary"><t.icon className="size-5" /></span>
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-semibold">{t.title}</span>
            <span className="block text-[11px] text-muted-foreground">{t.hint}</span>
          </span>
          <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
        </button>
      ))}
      <Link to={kbHref} data-testid={`${testIdPrefix}-kb`} className={btn}>
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-secondary/10 text-secondary"><KbIcon className="size-5" /></span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold">{KB_ENTRY.title}</span>
          <span className="block text-[11px] text-muted-foreground">{KB_ENTRY.hint}</span>
        </span>
        <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
      </Link>
    </div>
  );
}

interface QuickAnswersProps {
  topic: SupportTopic;
  articleHref: (slug: string) => string;
  onBack: () => void;
  writeHref?: string;
  onWrite?: () => void;
}

export function QuickAnswers({ topic, articleHref, onBack, writeHref, onWrite }: QuickAnswersProps) {
  const articles = topic.kb.map(getHelpArticle).filter((a): a is NonNullable<typeof a> => !!a);
  return (
    <div data-testid="support-quick-answers" className="space-y-3">
      <p data-testid="support-quick-topic" className="text-sm font-semibold">Тема: {topic.title}</p>
      <p className="text-xs text-muted-foreground">Попробуйте быстрые решения — чаще всего они помогают сразу:</p>
      <ul className="space-y-2">
        {articles.map((a) => (
          <li key={a.slug}>
            <Link to={articleHref(a.slug)} data-testid={`support-quick-${a.slug}`} className="flex items-center gap-3 rounded-2xl border border-border/70 bg-muted/30 p-3.5 transition-colors hover:border-primary/40">
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold">{a.title}</span>
                <span className="block text-[11px] text-muted-foreground">{a.summary}</span>
              </span>
              <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
            </Link>
          </li>
        ))}
      </ul>
      <div className="flex flex-col gap-2 pt-1 sm:flex-row">
        {onWrite ? (
          <Button size="lg" className="flex-1" data-testid="support-write-button" onClick={onWrite}><MessageCircle /> Не помогло — написать в поддержку</Button>
        ) : (
          <Button asChild size="lg" className="flex-1" data-testid="support-write-button"><a href={writeHref} target="_blank" rel="noreferrer"><MessageCircle /> Не помогло — написать в поддержку</a></Button>
        )}
        <Button size="lg" variant="outline" data-testid="support-back-button" onClick={onBack}><ArrowLeft /> Назад</Button>
      </div>
    </div>
  );
}
