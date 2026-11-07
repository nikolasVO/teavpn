import { useEffect, useRef, useState } from "react";
import { Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { copyToClipboard } from "@/lib/clipboard";
import { cn } from "@/lib/utils";

interface CopyLinkFieldProps {
  value: string;
  testId?: string;
  className?: string;
}

export function CopyLinkField({ value, testId = "copy-link", className }: CopyLinkFieldProps) {
  const [manual, setManual] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (manual) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [manual]);

  return (
    <div className={cn("flex flex-col gap-2.5 sm:flex-row sm:items-stretch", className)}>
      {manual ? (
        <input
          ref={inputRef}
          readOnly
          value={value}
          data-testid={`${testId}-manual-input`}
          onFocus={(e) => e.currentTarget.select()}
          className="min-w-0 flex-1 rounded-xl border border-primary/60 bg-muted/60 px-3.5 py-3 font-mono text-xs outline-none ring-4 ring-primary/15"
        />
      ) : (
        <p data-testid={`${testId}-value`} className="min-w-0 flex-1 break-all rounded-xl bg-muted/60 px-3.5 py-3 font-mono text-xs">
          {value}
        </p>
      )}
      <Button
        variant="secondary"
        data-testid={`${testId}-button`}
        onClick={async () => {
          if (!(await copyToClipboard(value))) setManual(true);
        }}
      >
        <Copy /> Скопировать
      </Button>
    </div>
  );
}
