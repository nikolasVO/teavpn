import { useState } from "react";
import { Loader2, RotateCcw, ThumbsDown, ThumbsUp } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export function ReasonChips({ options, value, onChange, testIdPrefix }: { options: string[]; value: string[]; onChange: (v: string[]) => void; testIdPrefix: string }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((o, i) => {
        const on = value.includes(o);
        return (
          <button
            key={o}
            type="button"
            aria-pressed={on}
            data-testid={`${testIdPrefix}-reason-${i}`}
            onClick={() => onChange(on ? value.filter((x) => x !== o) : [...value, o])}
            className={cn("min-h-[36px] rounded-full border px-3 text-xs font-semibold transition-colors", on ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground hover:text-foreground")}
          >
            {o}
          </button>
        );
      })}
    </div>
  );
}

export function VoteButtons({ onUp, onDown, down, busy, testIdPrefix }: { onUp: () => void; onDown: () => void; down: boolean; busy: boolean; testIdPrefix: string }) {
  return (
    <div className="flex gap-2">
      <Button variant="outline" size="lg" disabled={busy} data-testid={`${testIdPrefix}-up`} onClick={onUp} className="flex-1 sm:flex-none">
        <ThumbsUp className="text-success" /> Да
      </Button>
      <Button variant="outline" size="lg" disabled={busy} data-testid={`${testIdPrefix}-down`} onClick={onDown} className={cn("flex-1 sm:flex-none", down && "border-primary/60 bg-primary/10")}>
        <ThumbsDown className="text-muted-foreground" /> Нет
      </Button>
    </div>
  );
}

interface DownFormProps {
  reasons: string[];
  testIdPrefix: string;
  onSubmit: (reasons: string[], comment: string) => Promise<void>;
  extra?: React.ReactNode;
}

export function DownForm({ reasons, testIdPrefix, onSubmit, extra }: DownFormProps) {
  const [picked, setPicked] = useState<string[]>([]);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try {
      await onSubmit(picked, comment);
    } catch {
      toast.error("Функция будет доступна после подключения сервиса");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div data-testid={`${testIdPrefix}-down-form`} className="space-y-3">
      <p className="text-xs text-muted-foreground">Что пошло не так? (необязательно)</p>
      <ReasonChips options={reasons} value={picked} onChange={setPicked} testIdPrefix={testIdPrefix} />
      <Textarea data-testid={`${testIdPrefix}-comment`} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Комментарий (необязательно)" className="min-h-[64px]" />
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
        <Button size="lg" disabled={busy} data-testid={`${testIdPrefix}-submit`} onClick={submit}>{busy && <Loader2 className="animate-spin" />} Отправить</Button>
        {extra}
      </div>
    </div>
  );
}

export const ReopenIcon = RotateCcw;
