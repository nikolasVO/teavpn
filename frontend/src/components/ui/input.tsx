import * as React from "react";
import { cn } from "@/lib/utils";

const field =
  "w-full rounded-[14px] border border-transparent bg-muted px-4 text-[15px] text-foreground transition-[border-color,box-shadow] placeholder:text-muted-foreground focus-visible:border-[#baf57b] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#baf57b]/35 disabled:opacity-50 aria-[invalid=true]:border-destructive/70";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => <input ref={ref} className={cn(field, "h-[52px]", className)} {...props} />,
);
Input.displayName = "Input";

export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...props }, ref) => <textarea ref={ref} className={cn(field, "min-h-[120px] resize-y py-3", className)} {...props} />,
);
Textarea.displayName = "Textarea";

interface FieldProps {
  label: string;
  htmlFor: string;
  error?: string;
  errorTestId?: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
}

export function Field({ label, htmlFor, error, errorTestId, hint, children }: FieldProps) {
  return (
    <div className="space-y-2">
      <label htmlFor={htmlFor} className="block text-sm font-semibold">{label}</label>
      {children}
      {error ? (
        <p data-testid={errorTestId} role="alert" className="text-xs font-semibold text-destructive">{error}</p>
      ) : (
        hint && <p className="text-xs text-muted-foreground">{hint}</p>
      )}
    </div>
  );
}
