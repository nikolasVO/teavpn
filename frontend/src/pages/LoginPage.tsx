import { useCallback, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { Seo } from "@/components/common/Seo";
import { BotLogin } from "@/components/auth/TelegramLogins";
import { EmailLogin } from "@/components/auth/EmailLogin";
import { useAuth } from "@/contexts/AuthContext";
import { useDemoMode } from "@/contexts/DemoModeContext";
import type { AuthSession } from "@/types";

export default function LoginPage() {
  const [view, setView] = useState<"choose" | "bot" | "email">("choose");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { session, signIn } = useAuth();
  const { demoMode } = useDemoMode();
  const requested = params.get("redirect") || "";
  const redirect = requested.startsWith("/") && !requested.startsWith("//") && !requested.includes("\\") ? requested : "/dashboard";
  const done = useCallback((next: AuthSession) => { signIn(next); navigate(redirect, { replace: true }); }, [signIn, navigate, redirect]);
  if (session) return <Navigate to={redirect} replace />;

  return <><Seo title="Вход в аккаунт" path="/login" description="Войдите в TeaVPN через Telegram или email и пароль." noindex />
    <section className="terminal-page container-x" style={{ maxWidth: 620 }}>
      <div className="terminal-panel" data-testid="login-page">
        <p className="terminal-kicker">&gt; AUTHENTICATION_ / {demoMode ? "PREVIEW" : "SECURE ACCESS"}</p>
        <h1>Вход в аккаунт<span className="terminal-cursor">_</span></h1>
        <p className="terminal-muted">Подписки. Устройства. Ваша сеть.</p>
        {demoMode && <p className="terminal-error" data-testid="login-demo-notice">PREVIEW / Демо-сессия. Доступ к VPN не предоставляется.</p>}
        {view === "choose" && <div className="terminal-form" style={{ marginTop: 28 }}>
          <button className="terminal-button" onClick={() => setView("bot")} data-testid="login-method-bot">[ TELEGRAM &gt; ]</button>
          <button className="terminal-button secondary" onClick={() => setView("email")} data-testid="login-method-email">[ {demoMode ? "EMAIL / PREVIEW" : "EMAIL И ПАРОЛЬ"} &gt; ]</button>
        </div>}
        {view === "bot" && <BotLogin onDone={done} />}
        {view === "email" && <EmailLogin onDone={done} />}
        {view !== "choose" && <button className="terminal-button secondary" onClick={() => setView("choose")} style={{ marginTop: 20 }} data-testid="login-back-button">[ &lt; ДРУГОЙ СПОСОБ ]</button>}
        <p className="terminal-muted" style={{ marginTop: 28 }}>Нужна помощь со входом? <Link to="/support">Поддержка &gt;</Link></p>
      </div>
    </section>
  </>;
}
