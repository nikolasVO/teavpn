import { useCallback, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { ArrowLeft, Bot, ChevronRight, FlaskConical, Mail, Send, type LucideIcon } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { LogoMark } from "@/components/common/Logo";
import { BotLogin, GoogleIcon, GoogleLogin, TelegramWidgetLogin } from "@/components/auth/TelegramLogins";
import { EmailLogin } from "@/components/auth/EmailLogin";
import { VPN_BRAND } from "@/config/brand";
import { useAuth } from "@/contexts/AuthContext";
import { useDemoMode } from "@/contexts/DemoModeContext";
import type { AuthSession } from "@/types";

type View = "choose" | "telegram" | "bot" | "google" | "email";

type Method = { id: Exclude<View, "choose">; label: string; hint: string; icon: LucideIcon | typeof GoogleIcon; tile: string };
// Порядок как в Figma: Telegram, Google, затем «или через email»
const METHODS: Method[] = [
  { id: "telegram", label: "Продолжить с Telegram", hint: "Официальный виджет Telegram", icon: Send, tile: "bg-[#229ed9] text-white" },
  { id: "bot", label: "Через Telegram-бота", hint: "Подтверждение в чате с ботом", icon: Bot, tile: "bg-[#229ed9]/15 text-[#229ed9]" },
  { id: "google", label: "Продолжить с Google", hint: "Аккаунт Google", icon: GoogleIcon, tile: "bg-white" },
  { id: "email", label: "Войти по email", hint: "Одноразовый код на почту", icon: Mail, tile: "bg-muted text-primary" },
];

function MethodButton({ m, onClick }: { m: Method; onClick: () => void }) {
  return (
    <button type="button" data-testid={`login-method-${m.id}`} onClick={onClick} className="row-item group min-h-[60px] hover:bg-muted/60">
      <span className={`grid size-9 shrink-0 place-items-center rounded-[10px] ${m.tile}`}><m.icon className="size-[18px]" /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-[15px] font-semibold">{m.label}</span>
        <span className="block text-xs text-muted-foreground">{m.hint}</span>
      </span>
      <ChevronRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
    </button>
  );
}

export default function LoginPage() {
  const [view, setView] = useState<View>("choose");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { session, signIn } = useAuth();
  const { demoMode } = useDemoMode();
  const redirect = params.get("redirect")?.startsWith("/") ? (params.get("redirect") as string) : "/dashboard";

  const done = useCallback(
    (s: AuthSession) => {
      signIn(s);
      toast.success(`Вы вошли как ${s.user.name} (демо-сессия)`);
      navigate(redirect, { replace: true });
    },
    [signIn, navigate, redirect],
  );

  if (session) return <Navigate to={redirect} replace />;
  const current = METHODS.find((m) => m.id === view);

  return (
    <>
      <Seo title="Вход" path="/login" description="Вход в личный кабинет." noindex />
      <section className="grid min-h-[86vh] place-items-center px-4 pb-10 pt-28 sm:pt-32">
        <div data-testid="login-page" className="w-full max-w-md rounded-[24px] bg-background p-6 sm:bg-card/40 sm:p-9">
          <div className="flex items-center justify-between">
            <LogoMark animated className="size-11" />
            {demoMode && <span data-testid="login-demo-notice" className="inline-flex items-center gap-1.5 rounded-full bg-warning/10 px-3 py-1 text-[11px] font-bold text-warning">
              <FlaskConical className="size-3.5" /> Демо
            </span>}
          </div>
          <h1 className="mt-6 text-[28px] font-bold leading-tight tracking-tight">{current ? current.label : "Вход в аккаунт"}</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            {current ? current.hint : demoMode ? `Войдите в ${VPN_BRAND}. Сейчас вход демонстрационный: создаётся локальная «Демо-сессия» без реальной авторизации.` : `Войдите в ${VPN_BRAND}, чтобы управлять подписками и устройствами.`}
          </p>

          <div className="mt-7">
            {view === "choose" && (
              <div className="grid gap-3">
                {METHODS.slice(0, 3).map((m) => <MethodButton key={m.id} m={m} onClick={() => setView(m.id)} />)}
                <div data-testid="login-divider" className="my-1 flex items-center gap-3 text-xs text-muted-foreground"><span className="h-px flex-1 bg-border" />или через email<span className="h-px flex-1 bg-border" /></div>
                <MethodButton m={METHODS[3]} onClick={() => setView("email")} />
              </div>
            )}
            {view === "telegram" && <TelegramWidgetLogin onDone={done} />}
            {view === "bot" && <BotLogin onDone={done} />}
            {view === "google" && <GoogleLogin onDone={done} />}
            {view === "email" && <EmailLogin onDone={done} />}
          </div>

          {view !== "choose" && (
            <button type="button" data-testid="login-back-button" onClick={() => setView("choose")} className="mt-6 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary">
              <ArrowLeft className="size-4" /> Другие способы входа
            </button>
          )}
        </div>
      </section>
    </>
  );
}
