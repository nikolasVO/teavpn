import { useState, type FormEvent } from "react";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { DEMO_OTP_CODE, EMAIL_RE } from "@/services/auth";
import type { AuthSession, EmailOtpRequest } from "@/types";

export function EmailLogin({ onDone }: { onDone: (s: AuthSession) => void }) {
  const { auth, demoMode } = useDemoMode();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [request, setRequest] = useState<EmailOtpRequest | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (loading) return;
    setError("");
    if (!EMAIL_RE.test(email.trim())) return setError("Введите корректный email");
    setLoading(true);
    try {
      if (!demoMode) {
        if (!password) throw new Error("Введите пароль аккаунта");
        onDone(await auth.loginWithEmailPassword(email, password));
        setPassword("");
      } else if (!request) setRequest(await auth.requestEmailOtp(email));
      else onDone(await auth.verifyEmailOtp(request.requestId, code));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось войти"); }
    finally { setLoading(false); }
  };

  return <form data-testid="login-email-view" onSubmit={submit} className="terminal-form">
    <label htmlFor="login-email">EMAIL
      <input id="login-email" className="terminal-input" type="email" autoComplete="email" required value={email} disabled={!!request || loading} onChange={(event) => setEmail(event.target.value)} data-testid="login-email-input" />
    </label>
    {!demoMode && <label htmlFor="login-password">ПАРОЛЬ
      <input id="login-password" className="terminal-input" type="password" autoComplete="current-password" required maxLength={128} value={password} disabled={loading} onChange={(event) => setPassword(event.target.value)} data-testid="login-password-input" />
    </label>}
    {demoMode && request && <label htmlFor="login-code">КОД ПОДТВЕРЖДЕНИЯ
      <input id="login-code" className="terminal-input" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, request.codeLength))} data-testid="login-otp-input" />
      <span className="terminal-muted">PREVIEW / Демо-код: {DEMO_OTP_CODE}</span>
    </label>}
    {error && <p className="terminal-error" role="alert" data-testid="login-email-error">{error}</p>}
    <button className="terminal-button" type="submit" disabled={loading} data-testid="login-email-submit">[ {loading ? "ПРОВЕРЯЕМ…" : demoMode && !request ? "ПОЛУЧИТЬ ДЕМО-КОД >" : "ВОЙТИ >"} ]</button>
  </form>;
}
