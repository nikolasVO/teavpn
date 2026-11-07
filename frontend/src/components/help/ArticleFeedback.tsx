import { useState } from "react";
import { Link } from "react-router-dom";
import { MessageCircle, ThumbsDown, ThumbsUp } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DownForm, VoteButtons } from "@/components/common/Feedback";
import { useSupportTier } from "@/components/support/SupportGate";
import { ARTICLE_DOWN_REASONS, supportDeepLink } from "@/config/support";
import { useAuth } from "@/contexts/AuthContext";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { telegram } from "@/telegram";
import type { ArticleFeedbackInput } from "@/types";

const KEY = "vpnbrand:article-votes";
type Votes = Record<string, ArticleFeedbackInput>;

const readVotes = (): Votes => {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "{}") as Votes;
  } catch {
    return {};
  }
};

function SupportLink({ inMiniApp }: { inMiniApp: boolean }) {
  const { session } = useAuth();
  const { tier } = useSupportTier();
  const url = supportDeepLink("kb", "std");
  if (session && tier === "vip") {
    return <Button asChild size="lg" variant="outline" data-testid="article-feedback-support"><Link to={inMiniApp ? "/tg/support" : "/dashboard/support"}><MessageCircle /> Написать в поддержку</Link></Button>;
  }
  if (inMiniApp) return <Button size="lg" variant="outline" data-testid="article-feedback-support" onClick={() => telegram.openTelegramLink(url)}><MessageCircle /> Написать в поддержку</Button>;
  return <Button asChild size="lg" variant="outline" data-testid="article-feedback-support"><a href={url} target="_blank" rel="noreferrer"><MessageCircle /> Написать в поддержку</a></Button>;
}

export function ArticleFeedback({ slug, inMiniApp = false }: { slug: string; inMiniApp?: boolean }) {
  const { service } = useDemoMode();
  const [vote, setVote] = useState<ArticleFeedbackInput | undefined>(() => readVotes()[slug]);
  const [down, setDown] = useState(false);
  const [busy, setBusy] = useState(false);

  const save = async (input: ArticleFeedbackInput) => {
    setBusy(true);
    try {
      await service.submitArticleFeedback(slug, input);
    } catch {
      toast.info("Отзыв сохранён на этом устройстве");
    } finally {
      setBusy(false);
    }
    localStorage.setItem(KEY, JSON.stringify({ ...readVotes(), [slug]: input }));
    setVote(input);
    setDown(false);
  };

  return (
    <div data-testid="article-feedback" className="glass rounded-3xl p-5 sm:p-6">
      {vote ? (
        <div data-testid="article-feedback-thanks" className="flex flex-wrap items-center gap-3">
          <span className="grid size-9 place-items-center rounded-full bg-primary/10 text-primary">{vote.helpful ? <ThumbsUp className="size-4" /> : <ThumbsDown className="size-4" />}</span>
          <p className="flex-1 text-sm font-semibold">Спасибо! Это поможет улучшить статью</p>
          <Button variant="ghost" size="sm" data-testid="article-feedback-change" onClick={() => setVote(undefined)}>Изменить ответ</Button>
        </div>
      ) : (
        <div className="space-y-4">
          <p className="font-display text-sm font-semibold">Статья помогла?</p>
          <VoteButtons testIdPrefix="article-feedback" busy={busy} down={down} onUp={() => save({ helpful: true })} onDown={() => setDown(true)} />
          {down && (
            <DownForm
              reasons={ARTICLE_DOWN_REASONS}
              testIdPrefix="article-feedback"
              onSubmit={(reasons, comment) => save({ helpful: false, reasons, comment: comment.trim() || undefined })}
              extra={<SupportLink inMiniApp={inMiniApp} />}
            />
          )}
        </div>
      )}
    </div>
  );
}
