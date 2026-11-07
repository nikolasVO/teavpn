import { useEffect, useRef, useState } from "react";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { ApiError } from "@/services/errors";
import type { AuthSession, BotAuthRequest } from "@/types";
import { confirmTelegramHandoff, getTelegramHandoff, type TelegramHandoffRequest } from "@/services/auth/telegramHandoff";

type Props = { onDone: (s: AuthSession) => void };

export function BotLogin({ onDone }: Props) {
  const { auth, demoMode } = useDemoMode();
  const [request, setRequest] = useState<BotAuthRequest | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [nonce, setNonce] = useState(0);
  const onDoneRef = useRef(onDone);
  onDoneRef.current = onDone;

  useEffect(() => {
    let alive = true;
    setError("");
    setRequest(null);
    setDone(false);
    auth.startBotLogin().then((value) => { if (alive) setRequest(value); }).catch((cause) => { if (alive) setError(cause instanceof Error ? cause.message : "Telegram недоступен"); });
    return () => { alive = false; };
  }, [auth, nonce]);

  useEffect(() => {
    if (!request || done) return;
    let alive = true;
    let timer: number;
    const poll = async () => {
      if (Date.parse(request.expiresAt) <= Date.now()) {
        if (alive) setError("Время входа истекло. Начните заново.");
        return;
      }
      try {
        const session = await auth.checkBotLogin(request.requestId);
        if (!alive) return;
        if (session) { setDone(true); onDoneRef.current(session); return; }
      } catch (cause) {
        if (!alive) return;
        if (!(cause instanceof ApiError) || (cause.status !== 429 && cause.status !== 0)) {
          setError(cause instanceof Error ? cause.message : "Подтверждение входа недоступно");
          return;
        }
      }
      if (alive) timer = window.setTimeout(poll, (request.intervalSec || 3) * 1000);
    };
    timer = window.setTimeout(poll, (request.intervalSec || 3) * 1000);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [auth, request, done]);

  const simulate = async () => {
    if (!request) return;
    try {
      await auth.simulateBotConfirm(request.requestId);
      const session = await auth.checkBotLogin(request.requestId);
      if (session) { setDone(true); onDoneRef.current(session); }
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Ошибка входа"); }
  };

  return <div data-testid="login-bot-view" className="terminal-form">
    <p className="terminal-muted">Подтвердите вход в Telegram. Сверьте код и устройство перед подтверждением.</p>
    {request?.userCode && <p data-testid="telegram-user-code" className="terminal-kicker">КОД: {request.userCode}</p>}
    {request && !error && <><a className="terminal-button" href={request.deepLink} target="_blank" rel="noopener noreferrer" data-testid="login-bot-open-link">[ ОТКРЫТЬ TELEGRAM &gt; ]</a><p className="terminal-muted" role="status">&gt; Ожидаем подтверждение…</p></>}
    {!request && !error && <p role="status">&gt; Создаём безопасный запрос…</p>}
    {demoMode && request && <button className="terminal-button" onClick={simulate} data-testid="login-bot-simulate">[ ПОДТВЕРДИТЬ В PREVIEW ]</button>}
    {error && <><p className="terminal-error" role="alert">{error}</p><button className="terminal-button" onClick={() => setNonce((value) => value + 1)}>[ НАЧАТЬ ЗАНОВО ]</button></>}
  </div>;
}

// Both old Telegram entry points now use the server's signed, PKCE-bound handoff.
export function TelegramWidgetLogin(props: Props) { return <BotLogin {...props} />; }
export function GoogleLogin({ onDone }: Props) {
  const { auth, demoMode } = useDemoMode();
  const [error, setError] = useState("");
  if (!demoMode) return <p className="terminal-muted">Вход Google не поддерживается сервером. Используйте Telegram или email и пароль.</p>;
  return <><button className="terminal-button" onClick={() => auth.loginWithGoogle().then(onDone).catch((cause) => setError(cause.message))}>[ GOOGLE / PREVIEW ]</button>{error && <p role="alert">{error}</p>}</>;
}
export function GoogleIcon({ className }: { className?: string }) { return <span className={className} aria-hidden="true">G</span>; }

export function TelegramHandoff({ requestId, initData, onDone }: { requestId: string; initData: string; onDone?: () => void }) {
  const [request, setRequest] = useState<TelegramHandoffRequest | null>(null);
  const [code, setCode] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    getTelegramHandoff(requestId).then((value) => { if (alive) { setRequest(value); setConfirmed(value.status === "approved"); } }).catch((cause) => { if (alive) setError(cause instanceof Error ? cause.message : "Запрос входа недоступен"); });
    return () => { alive = false; };
  }, [requestId]);
  const confirm = async () => {
    if (busy) return;
    setBusy(true); setError("");
    try { await confirmTelegramHandoff(requestId, initData, code.trim().toUpperCase(), consent); setConfirmed(true); onDone?.(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось подтвердить вход"); }
    finally { setBusy(false); }
  };
  return <div className="terminal-panel terminal-form" data-testid="telegram-handoff">
    <p className="terminal-kicker">&gt; TELEGRAM / CONFIRM ACCESS_</p>
    <h1>{confirmed ? "Вход подтверждён" : "Подтвердить вход"}</h1>
    {confirmed ? <p role="status">Вернитесь на устройство, с которого вы начали вход. Эта страница не выдаёт его сессию.</p> : <>
      <p className="terminal-muted">Подтверждайте только запрос, который вы начали сами.</p>
      {request && <><p>Устройство: {request.device_name} / {request.platform}</p>
        <label htmlFor="handoff-code">КОД С ЭКРАНА ВХОДА<input id="handoff-code" className="terminal-input" autoComplete="off" maxLength={9} placeholder="XXXX-XXXX" value={code} onChange={(event) => setCode(event.target.value.toUpperCase())} /></label>
        <label><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} /> Я начал этот вход и разрешаю доступ к моему аккаунту на указанном устройстве.</label>
        <button className="terminal-button" onClick={confirm} disabled={busy || !consent || !/^[A-F0-9]{4}-[A-F0-9]{4}$/.test(code.trim()) || !initData}>[ {busy ? "ПОДТВЕРЖДАЕМ…" : "ПОДТВЕРДИТЬ ВХОД >"} ]</button>
      </>}
      {!request && !error && <p role="status">Загружаем запрос…</p>}
      {!initData && <p className="terminal-error">Откройте запрос из официального бота в Telegram.</p>}
    </>}
    {error && <p className="terminal-error" role="alert">{error}</p>}
  </div>;
}
