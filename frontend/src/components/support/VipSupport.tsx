import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ArrowLeft, ChevronRight, Headset, Info, Loader2, RotateCcw, Send, ThumbsDown, ThumbsUp } from "lucide-react";
import { DownForm, VoteButtons } from "@/components/common/Feedback";
import { SupportHoursStatus } from "./SupportHours";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { SUPPORT_ASK, SUPPORT_GREETING, TICKET_DOWN_REASONS, TICKET_STATUS_META, getSupportTopic, supportTopicLine, type SupportTopic } from "@/config/support";
import { cn, formatDate } from "@/lib/utils";
import type { SupportMessage, SupportTicket, TicketFeedbackInput, TicketStatus } from "@/types";
import { TopicPicker } from "./SupportTopics";
import { VipSupportBadge } from "./SupportGate";

const time = (iso: string) => new Date(iso).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });

export function TicketStatusChip({ status, testId }: { status: TicketStatus; testId?: string }) {
  const m = TICKET_STATUS_META[status];
  return <span data-testid={testId} className={cn("shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold", m.cls)}>{m.label}</span>;
}

export function TicketList({ tickets, hrefFor, testIdPrefix = "ticket" }: { tickets: SupportTicket[]; hrefFor: (id: string) => string; testIdPrefix?: string }) {
  if (!tickets.length) return <p data-testid={`${testIdPrefix}s-empty`} className="rounded-2xl bg-muted/40 p-4 text-sm text-muted-foreground">Обращений пока нет.</p>;
  return (
    <ul data-testid={`${testIdPrefix}s-list`} className="space-y-2.5">
      {tickets.map((t) => (
        <li key={t.id}>
          <Link to={hrefFor(t.id)} data-testid={`${testIdPrefix}-${t.id}`} className="glass card-hover flex min-h-[64px] items-center gap-3 rounded-2xl p-4">
            <span className="min-w-0 flex-1">
              <span className="block text-[11px] font-bold text-primary">#{t.number}</span>
              <span className="block truncate text-sm font-semibold">{t.subject}</span>
              <span className="block text-[11px] text-muted-foreground">{formatDate(t.updatedAt)} · {t.messages.length} сообщ.</span>
            </span>
            {t.feedback && (t.feedback.rating === "up" ? <ThumbsUp data-testid={`${testIdPrefix}-${t.id}-rating-up`} aria-label="Оценка: помогли" className="size-4 shrink-0 text-success" /> : <ThumbsDown data-testid={`${testIdPrefix}-${t.id}-rating-down`} aria-label="Оценка: не помогли" className="size-4 shrink-0 text-muted-foreground" />)}
            <TicketStatusChip status={t.status} />
            <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Bubble({ m }: { m: Pick<SupportMessage, "author" | "text"> & { createdAt?: string } }) {
  if (m.author === "system") {
    return (
      <li data-testid="system-message" className="flex justify-center">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-muted/70 px-3 py-1 text-center text-[11px] text-muted-foreground"><Info className="size-3 shrink-0" /> {m.text}</span>
      </li>
    );
  }
  const user = m.author === "user";
  return (
    <li className={cn("flex", user ? "justify-end" : "justify-start")}>
      <div className={cn("max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm sm:max-w-[75%]", user ? "rounded-br-md bg-primary text-primary-foreground" : "rounded-bl-md bg-muted")}>
        {!user && <p className="mb-0.5 text-[10px] font-bold uppercase tracking-wider text-primary">Поддержка</p>}
        <p className="whitespace-pre-wrap leading-relaxed">{m.text}</p>
        {m.createdAt && <p className="mt-1 text-right text-[10px] opacity-60">{time(m.createdAt)}</p>}
      </div>
    </li>
  );
}

function Composer({ onSend, placeholder, testId }: { onSend: (text: string) => Promise<void>; placeholder: string; testId: string }) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return setError("Введите сообщение");
    setBusy(true);
    try {
      await onSend(text);
      setText("");
    } catch {
      toast.error("Функция будет доступна после подключения сервиса");
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} noValidate className="space-y-2 border-t border-border/60 pt-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
        <Textarea data-testid={`${testId}-input`} value={text} onChange={(e) => { setText(e.target.value); setError(null); }} aria-invalid={!!error} placeholder={placeholder} className="min-h-[56px] flex-1" />
        <Button type="submit" size="lg" disabled={busy} data-testid={`${testId}-send`} className="sm:h-[56px]">{busy ? <Loader2 className="animate-spin" /> : <Send />} Отправить</Button>
      </div>
      {error && <p data-testid={`${testId}-error`} role="alert" className="text-xs font-semibold text-destructive">{error}</p>}
    </form>
  );
}

function ThreadHeader({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div className="flex items-center gap-3 border-b border-border/60 pb-3">
      <span className="grid size-10 place-items-center rounded-full bg-gradient-to-br from-primary to-secondary text-primary-foreground"><Headset className="size-5" /></span>
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold">{title}</p>
        <p className="text-[11px] text-muted-foreground">{subtitle}</p>
      </div>
    </div>
  );
}

export function NewTicketFlow({ onCreated, kbHref, compact = false }: { onCreated: (t: SupportTicket) => void; kbHref: string; compact?: boolean }) {
  const { service } = useDemoMode();
  const [topic, setTopic] = useState<SupportTopic | null>(null);

  const send = async (message: string) => {
    if (!topic) return;
    const t = await service.createSupportTicket({ topic: topic.id, message });
    toast.success(`Обращение #${t.number} создано (демо)`);
    onCreated(t);
  };

  return (
    <div data-testid="new-ticket-flow" className={cn("glass space-y-4 rounded-3xl", compact ? "p-4" : "p-5 sm:p-6")}>
      {!topic ? (
        <>
          <div>
            <h2 className="font-display text-base font-semibold">Новое обращение</h2>
            <p className="mt-1 text-xs text-muted-foreground">Выберите тему — так оператор быстрее поможет.</p>
          </div>
          <TopicPicker onPick={setTopic} kbHref={kbHref} testIdPrefix="vip-topic" compact />
        </>
      ) : (
        <>
          <ThreadHeader title="Поддержка VPN TEA" subtitle="Приоритетная поддержка VIP" />
          <ul data-testid="new-ticket-thread" className="space-y-2">
            <Bubble m={{ author: "support", text: SUPPORT_GREETING }} />
            <Bubble m={{ author: "support", text: supportTopicLine(topic.title) }} />
            <Bubble m={{ author: "support", text: SUPPORT_ASK }} />
          </ul>
          <SupportHoursStatus testId="new-ticket-hours" />
          <Composer onSend={send} placeholder="Что случилось, на каком устройстве и в каком приложении" testId="new-ticket" />
          <Button variant="ghost" size="sm" data-testid="new-ticket-back" onClick={() => setTopic(null)}><ArrowLeft /> Назад</Button>
        </>
      )}
    </div>
  );
}

function TicketRatingCard({ ticket, onRate, onReopen }: { ticket: SupportTicket; onRate: (i: TicketFeedbackInput) => Promise<void>; onReopen: () => Promise<void> }) {
  const [down, setDown] = useState(false);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch {
      toast.error("Функция будет доступна после подключения сервиса");
    } finally {
      setBusy(false);
    }
  };
  const fb = ticket.feedback;
  if (fb) {
    return (
      <div data-testid="ticket-rating-thanks" className="flex items-center gap-3 rounded-2xl bg-muted/40 p-4">
        <span className={cn("grid size-9 shrink-0 place-items-center rounded-full", fb.rating === "up" ? "bg-success/10 text-success" : "bg-muted text-muted-foreground")}>{fb.rating === "up" ? <ThumbsUp className="size-4" /> : <ThumbsDown className="size-4" />}</span>
        <div>
          <p className="text-sm font-semibold">Спасибо за оценку!</p>
          <p className="text-xs text-muted-foreground">{fb.rating === "up" ? "Вы отметили: помогли" : `Вы отметили: не помогли${fb.reasons?.length ? ` · ${fb.reasons.join(", ")}` : ""}`}</p>
        </div>
      </div>
    );
  }
  const reopen = (
    <Button size="lg" variant="outline" disabled={busy} data-testid="ticket-reopen" onClick={() => run(async () => { await onReopen(); toast.success("Обращение открыто заново (демо)"); })}><RotateCcw /> Открыть обращение заново</Button>
  );
  return (
    <div data-testid="ticket-rating" className="space-y-4 rounded-2xl border border-border/70 bg-muted/30 p-4">
      <p className="font-display text-sm font-semibold">Помогли ли мы?</p>
      <VoteButtons testIdPrefix="ticket-rating" busy={busy} down={down} onUp={() => run(() => onRate({ rating: "up" }))} onDown={() => setDown(true)} />
      {down && <DownForm reasons={TICKET_DOWN_REASONS} testIdPrefix="ticket-rating" onSubmit={(reasons, comment) => onRate({ rating: "down", reasons, comment: comment.trim() || undefined })} extra={reopen} />}
    </div>
  );
}

interface TicketThreadProps {
  ticket: SupportTicket;
  onSend: (text: string) => Promise<void>;
  onRate: (i: TicketFeedbackInput) => Promise<void>;
  onReopen: () => Promise<void>;
  compact?: boolean;
}

export function TicketThread({ ticket, onSend, onRate, onReopen, compact = false }: TicketThreadProps) {
  const topic = getSupportTopic(ticket.topic);
  return (
    <div data-testid="ticket-thread" className={cn("glass space-y-4 rounded-3xl", compact ? "p-4" : "p-5 sm:p-6")}>
      <div className="flex flex-wrap items-center gap-2">
        <span data-testid="ticket-number" className="font-display text-base font-bold">#{ticket.number}</span>
        <TicketStatusChip status={ticket.status} testId="ticket-status" />
        {ticket.priority === "vip" && <VipSupportBadge />}
      </div>
      <p className="text-xs text-muted-foreground">{topic ? supportTopicLine(topic.title) : ticket.subject} · создано {formatDate(ticket.createdAt)}</p>
      <ul data-testid="thread-messages" className="space-y-2">
        {ticket.messages.map((m) => <Bubble key={m.id} m={m} />)}
      </ul>
      {ticket.status === "resolved" && <p className="rounded-xl bg-success/10 p-3 text-xs text-success">Обращение решено. Если вопрос остался — напишите, и мы откроем его снова.</p>}
      {ticket.status === "resolved" && <TicketRatingCard ticket={ticket} onRate={onRate} onReopen={onReopen} />}
      <SupportHoursStatus testId="thread-hours" />
      <Composer onSend={onSend} placeholder="Напишите сообщение…" testId="thread" />
    </div>
  );
}
