import { useEffect, useState } from "react";
import { Loader2, Send, Sparkles } from "lucide-react";
import { ServiceUnavailable } from "@/components/common/EmptyState";
import { Button } from "@/components/ui/button";
import { TELEGRAM_BOT_LOGIN_URL, TELEGRAM_LOGIN_WIDGET_BOT } from "@/config/brand";
import { useDemoMode } from "@/contexts/DemoModeContext";
import type { AuthSession, BotAuthRequest } from "@/types";
import { useAuthAction } from "./useAuthAction";

type Props = { onDone: (s: AuthSession) => void };

export function TelegramWidgetLogin({ onDone }: Props) {
  const { auth, demoMode } = useDemoMode();
  const { loading, run, unavailable } = useAuthAction();

  return (
    <div data-testid="login-telegram-view" className="space-y-5">
      <div data-testid="telegram-widget-placeholder" data-telegram-login={TELEGRAM_LOGIN_WIDGET_BOT} className="rounded-2xl border border-dashed border-border p-5 text-center">
        <span className="inline-flex h-11 items-center gap-2 rounded-full bg-[#2AABEE] px-5 text-sm font-semibold text-white opacity-60">
          <Send className="size-4" /> Log in with Telegram
        </span>
        <p className="mt-3 text-xs text-muted-foreground">Здесь появится официальный виджет Telegram Login для @{TELEGRAM_LOGIN_WIDGET_BOT} после настройки домена в BotFather.</p>
      </div>
      {demoMode && !unavailable ? (
        <Button size="lg" className="w-full" disabled={loading} data-testid="login-telegram-demo-button" onClick={() => run(() => auth.loginWithTelegramWidget()).then((s) => s && onDone(s))}>
          {loading ? <Loader2 className="animate-spin" /> : <Sparkles />} Демо-вход
        </Button>
      ) : (
        <ServiceUnavailable />
      )}
    </div>
  );
}

export function GoogleLogin({ onDone }: Props) {
  const { auth, demoMode } = useDemoMode();
  const { loading, run, unavailable } = useAuthAction();
  return (
    <div data-testid="login-google-view" className="space-y-5">
      <p className="text-sm text-muted-foreground">Вход через аккаунт Google. Авторизацию OAuth выполняет сервер — сайт не получает ваш пароль.</p>
      {demoMode && !unavailable ? (
        <Button size="lg" className="w-full" disabled={loading} data-testid="login-google-demo-button" onClick={() => run(() => auth.loginWithGoogle()).then((s) => s && onDone(s))}>
          {loading ? <Loader2 className="animate-spin" /> : <GoogleIcon className="size-5" />} Демо-вход через Google
        </Button>
      ) : (
        <ServiceUnavailable />
      )}
    </div>
  );
}

export function GoogleIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.2-2.1 3.5-5.1 3.5-8.7Z" />
      <path fill="#34A853" d="M12 24c3.2 0 6-1.1 7.9-2.9l-3.9-3c-1 .7-2.4 1.1-4 1.1-3.1 0-5.7-2.1-6.6-4.9H1.4v3.1A12 12 0 0 0 12 24Z" />
      <path fill="#FBBC05" d="M5.4 14.3a7.2 7.2 0 0 1 0-4.6V6.6h-4a12 12 0 0 0 0 10.8l4-3.1Z" />
      <path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.4 6.6l4 3.1C6.3 6.9 8.9 4.8 12 4.8Z" />
    </svg>
  );
}

export function BotLogin({ onDone }: Props) {
  const { auth, demoMode } = useDemoMode();
  const [request, setRequest] = useState<BotAuthRequest | null>(null);
  const { loading, run, unavailable } = useAuthAction();

  useEffect(() => {
    run(() => auth.startBotLogin()).then((r) => r && setRequest(r));
  }, [auth, run]);

  useEffect(() => {
    if (!request) return;
    const t = window.setInterval(async () => {
      const s = await auth.checkBotLogin(request.requestId).catch(() => null);
      if (s) onDone(s);
    }, 2500);
    return () => window.clearInterval(t);
  }, [auth, request, onDone]);

  const simulate = () =>
    request &&
    run(async () => {
      await auth.simulateBotConfirm(request.requestId);
      return auth.checkBotLogin(request.requestId);
    }).then((s) => s && onDone(s));

  return (
    <div data-testid="login-bot-view" className="space-y-5">
      <p className="text-sm text-muted-foreground">Откройте бота и нажмите «Старт» — вход подтвердится автоматически.</p>
      <Button asChild size="lg" variant="secondary" className="w-full" data-testid="login-bot-open-link">
        <a href={request?.deepLink ?? TELEGRAM_BOT_LOGIN_URL} target="_blank" rel="noreferrer">
          <Send /> Открыть бота в Telegram
        </a>
      </Button>
      {unavailable || !demoMode ? (
        <ServiceUnavailable />
      ) : (
        <>
          <div data-testid="login-bot-waiting" className="flex items-center gap-3 rounded-2xl bg-muted/50 p-4 text-sm">
            <Loader2 className="size-4 shrink-0 animate-spin text-primary" /> Ожидаем подтверждение в Telegram…
          </div>
          <Button size="lg" className="w-full" disabled={!request || loading} data-testid="login-bot-simulate" onClick={simulate}>
            {loading ? <Loader2 className="animate-spin" /> : <Sparkles />} Симулировать подтверждение
          </Button>
        </>
      )}
    </div>
  );
}
