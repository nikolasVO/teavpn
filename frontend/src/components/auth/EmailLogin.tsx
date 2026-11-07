import { useEffect, useState, type FormEvent } from "react";
import { ArrowLeft, Loader2 } from "lucide-react";
import { ServiceUnavailable } from "@/components/common/EmptyState";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { DEMO_OTP_CODE, EMAIL_RE } from "@/services/auth";
import type { AuthSession, EmailOtpRequest } from "@/types";
import { OtpInput } from "./OtpInput";
import { useAuthAction } from "./useAuthAction";

function useCountdown(seconds: number, key: unknown) {
  const [left, setLeft] = useState(seconds);
  useEffect(() => {
    setLeft(seconds);
    const t = window.setInterval(() => setLeft((s) => (s > 0 ? s - 1 : 0)), 1000);
    return () => window.clearInterval(t);
  }, [seconds, key]);
  return left;
}

function OtpStep({ request, onBack, onDone, onResend }: { request: EmailOtpRequest; onBack: () => void; onDone: (s: AuthSession) => void; onResend: () => void }) {
  const { auth, demoMode } = useDemoMode();
  const [code, setCode] = useState("");
  const { loading, error, setError, run, unavailable } = useAuthAction();
  const left = useCountdown(request.resendAfterSec, request.requestId);

  const verify = (c: string) => run(() => auth.verifyEmailOtp(request.requestId, c)).then((s) => s && onDone(s));

  const change = (v: string) => {
    setCode(v);
    setError(null);
    if (v.length === request.codeLength) verify(v);
  };

  if (unavailable) return <ServiceUnavailable />;

  return (
    <div data-testid="login-otp-step" className="space-y-5">
      <button type="button" data-testid="login-otp-change-email" onClick={onBack} className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-primary">
        <ArrowLeft className="size-3.5" /> Изменить email
      </button>
      <p className="text-sm text-muted-foreground">
        Мы отправили 6-значный код на <span className="font-semibold text-foreground">{request.email}</span>
      </p>
      <OtpInput value={code} onChange={change} invalid={!!error} disabled={loading} testId="login-otp-input" />
      {error && <p data-testid="login-otp-error" role="alert" className="text-xs font-semibold text-destructive">{error}</p>}
      {demoMode && (
        <p data-testid="login-otp-hint" className="rounded-xl bg-warning/10 px-3 py-2 text-xs font-semibold text-warning">
          Демо-код: {DEMO_OTP_CODE}
        </p>
      )}
      <Button size="lg" className="w-full" disabled={loading || code.length < request.codeLength} data-testid="login-otp-submit" onClick={() => verify(code)}>
        {loading && <Loader2 className="animate-spin" />} Подтвердить
      </Button>
      <div className="text-center text-xs text-muted-foreground">
        {left > 0 ? (
          <span data-testid="login-otp-timer">Отправить код повторно через 0:{String(left).padStart(2, "0")}</span>
        ) : (
          <button type="button" data-testid="login-otp-resend" onClick={onResend} className="font-semibold text-primary hover:underline">
            Отправить код ещё раз
          </button>
        )}
      </div>
    </div>
  );
}

export function EmailLogin({ onDone }: { onDone: (s: AuthSession) => void }) {
  const { auth } = useDemoMode();
  const [email, setEmail] = useState("");
  const [request, setRequest] = useState<EmailOtpRequest | null>(null);
  const { loading, error, setError, run, unavailable } = useAuthAction();

  const send = () => run(() => auth.requestEmailOtp(email)).then((r) => r && setRequest(r));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!EMAIL_RE.test(email.trim())) return setError("Введите корректный email");
    send();
  };

  if (unavailable) return <ServiceUnavailable />;
  if (request) return <OtpStep request={request} onBack={() => setRequest(null)} onDone={onDone} onResend={send} />;

  return (
    <form data-testid="login-email-view" onSubmit={submit} noValidate className="space-y-5">
      <Field label="Email" htmlFor="login-email" error={error ?? undefined} errorTestId="login-email-error" hint="Отправим одноразовый код для входа">
        <Input
          id="login-email"
          type="email"
          inputMode="email"
          autoComplete="email"
          placeholder="you@example.com"
          value={email}
          aria-invalid={!!error}
          data-testid="login-email-input"
          onChange={(e) => {
            setEmail(e.target.value);
            setError(null);
          }}
        />
      </Field>
      <Button type="submit" size="lg" className="w-full" disabled={loading} data-testid="login-email-submit">
        {loading && <Loader2 className="animate-spin" />} Получить код
      </Button>
    </form>
  );
}
