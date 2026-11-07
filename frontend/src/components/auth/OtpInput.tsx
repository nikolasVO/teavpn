import { useRef } from "react";
import { cn } from "@/lib/utils";

interface OtpInputProps {
  value: string;
  onChange: (v: string) => void;
  length?: number;
  invalid?: boolean;
  disabled?: boolean;
  testId?: string;
}

export function OtpInput({ value, onChange, length = 6, invalid, disabled, testId = "otp-input" }: OtpInputProps) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <div className="relative" onClick={() => ref.current?.focus()}>
      <input
        ref={ref}
        data-testid={testId}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, length))}
        inputMode="numeric"
        autoComplete="one-time-code"
        maxLength={length}
        autoFocus
        aria-label="Код подтверждения"
        aria-invalid={invalid}
        className="absolute inset-0 z-10 h-full w-full cursor-text opacity-0"
      />
      <div className="grid grid-cols-6 gap-2">
        {Array.from({ length }).map((_, i) => (
          <div
            key={i}
            className={cn(
              "grid h-14 place-items-center rounded-xl border bg-background/60 font-display text-xl font-bold transition-[border-color,box-shadow]",
              i === value.length && !disabled ? "border-primary ring-4 ring-primary/15" : "border-input",
              invalid && "border-destructive/70",
            )}
          >
            {value[i] ?? ""}
          </div>
        ))}
      </div>
    </div>
  );
}
