import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link, NavLink, Outlet, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronLeft, Home, Layers, Loader2, ShoppingBag, UserRound, X } from "lucide-react";
import { VPN_BRAND } from "@/config/brand";
import { Seo } from "@/components/common/Seo";
import { DemoBadge } from "@/components/common/DemoBadge";
import { ServiceUnavailable } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import { LogoMark, Wordmark } from "@/components/common/Logo";
import { TgSplash } from "./TgSplash";
import { useAuth } from "@/contexts/AuthContext";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { isNotConnected } from "@/services";
import { telegram, useTelegramBackButton, useTelegramInit } from "@/telegram";
import { cn } from "@/lib/utils";
import { AuthFrame } from "@/components/auth/AuthFrame";
import { DashboardLayout } from "@/components/dashboard/DashboardLayout";
import { TelegramHandoff } from "@/components/auth/TelegramLogins";
import { handoffRequestId } from "@/services/auth/telegramHandoff";

const SheetRootContext = createContext<HTMLElement | null>(null);
const TgHistoryContext = createContext<() => boolean>(() => false);

// Стек экранов внутри Mini App: «Назад» возвращает к экрану-источнику, без истории — к статическому родителю
function useTgHistory(): () => boolean {
  const { pathname, search } = useLocation();
  const navType = useNavigationType();
  const stack = useRef<string[]>([]);
  useEffect(() => {
    const here = pathname + search;
    const s = stack.current;
    if (!s.length) s.push(here);
    else if (navType === "POP") {
      if (s[s.length - 2] === here) s.pop();
      else stack.current = [here];
    } else if (navType === "REPLACE") s[s.length - 1] = here;
    else if (s[s.length - 1] !== here) s.push(here);
  }, [pathname, search, navType]);
  return useCallback(() => stack.current.length > 1, []);
}

const NAV = [
  { to: "/tg", label: "Главная", icon: Home, id: "home", end: true },
  { to: "/tg/buy", label: "Тарифы", icon: ShoppingBag, id: "buy" },
  { to: "/tg/subscriptions", label: "Подписка", icon: Layers, id: "subscriptions" },
  { to: "/tg/profile", label: "Профиль", icon: UserRound, id: "profile" },
];

type AuthState = "loading" | "ok" | "unavailable" | "error";

export function TelegramMiniAppLayout() {
  const { ready, inTelegram } = useTelegramInit();
  const { auth, demoMode } = useDemoMode();
  const { session, signIn } = useAuth();
  const [authState, setAuthState] = useState<AuthState>("loading");
  const [sheetRoot, setSheetRoot] = useState<HTMLElement | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const { pathname, search } = useLocation();
  const handoffId = ready ? handoffRequestId(telegram.initData, search) : null;
  const canGoBack = useTgHistory();

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 });
  }, [pathname]);

  useEffect(() => {
    if (!ready) return;
    if (handoffId) return;
    if (session) return setAuthState("ok");
    setAuthState("loading");
    auth
      .telegramAuth(telegram.initData || (demoMode ? "demo" : ""))
      .then((s) => signIn(s))
      .catch((e: unknown) => setAuthState(isNotConnected(e) ? "unavailable" : "error"));
  }, [ready, auth, session, signIn, demoMode, handoffId]);

  if (handoffId) return <AuthFrame><TelegramHandoff requestId={handoffId} initData={telegram.initData} /></AuthFrame>;
  if (!demoMode) {
    if (authState === "ok") return <DashboardLayout />;
    return <AuthFrame><span className="terminal-kicker">TELEGRAM / ACCOUNT</span><h1>{authState === "loading" ? "Открываем ваш кабинет_" : "Войдём другим способом"}</h1>
      {authState === "loading" ? <p className="auth-progress" role="status">Проверяем вход через Telegram…</p> : <><p className="auth-subtitle">Не удалось подтвердить вход. Откройте приложение из Telegram или выберите способ входа на сайте.</p><Link to="/login" className="terminal-button">ПЕРЕЙТИ КО ВХОДУ ↗</Link></>}
    </AuthFrame>;
  }

  const framed = !inTelegram;

  return (
    <div className={cn("relative min-h-[100dvh] overflow-hidden", framed && "sm:grid sm:place-items-center sm:p-6")}>
      <div className="page-aurora hidden sm:block" aria-hidden="true" />
      {framed && (
        <div className="absolute left-6 top-6 z-10 hidden max-w-[260px] lg:block">
          <Link to="/" className="flex items-center gap-2"><LogoMark animated className="size-7" /> <Wordmark className="text-sm" /></Link>
          <p className="mt-3 text-xs leading-relaxed text-muted-foreground">{demoMode ? "PREVIEW / Демо Telegram Mini App в браузере." : "Откройте приложение из Telegram или войдите на сайте."}</p>
        </div>
      )}
      <div
        data-testid="tg-shell"
        data-framed={framed ? "true" : "false"}
        className={cn(
          "tg-app relative z-10 flex h-[100dvh] w-full flex-col overflow-hidden bg-background",
          framed && "sm:h-[min(860px,calc(100dvh-48px))] sm:w-[400px] sm:rounded-[2.75rem] sm:border-[10px] sm:border-[var(--phone-frame)] sm:shadow-[0_40px_120px_-40px_rgba(2,6,23,0.6)]",
        )}
      >
        <TgHistoryContext.Provider value={canGoBack}>
        <SheetRootContext.Provider value={sheetRoot}>
          <TgSplash ready={authState !== "loading"} />
          <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden overscroll-contain" style={{ paddingTop: "var(--tg-safe-top, env(safe-area-inset-top))" }}>
            {authState === "ok" ? (
              <Outlet />
            ) : authState === "loading" ? (
              <div data-testid="tg-auth-loading" className="grid h-full place-items-center"><Loader2 className="size-8 animate-spin text-primary" /></div>
            ) : (
              <div className="p-4 pt-10">{authState === "unavailable" ? <ServiceUnavailable /> : <ErrorState title="Не удалось войти" />}</div>
            )}
          </div>
          <nav
            data-testid="tg-bottom-nav"
            className="absolute inset-x-4 z-30 grid h-[66px] grid-cols-4 rounded-[22px] bg-card px-1.5 shadow-[0_10px_30px_-12px_rgba(0,0,0,0.35)]"
            style={{ bottom: "max(14px, var(--tg-safe-bottom, env(safe-area-inset-bottom)))" }}
          >
            {NAV.map((n) => (
              <NavLink
                key={n.id}
                to={n.to}
                end={n.end}
                data-testid={`tg-nav-${n.id}`}
                onClick={() => telegram.haptic.impact("light")}
                className={({ isActive }) => cn("group flex flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors", isActive ? "text-foreground" : "text-muted-foreground")}
              >
                {({ isActive }) => (
                  <>
                    <n.icon className={cn("size-[22px]", isActive && "text-primary")} strokeWidth={isActive ? 2.2 : 1.8} />
                    {n.label}
                  </>
                )}
              </NavLink>
            ))}
          </nav>
          <div ref={setSheetRoot} className="pointer-events-none absolute inset-0 z-50" />
        </SheetRootContext.Provider>
        </TgHistoryContext.Provider>
      </div>
    </div>
  );
}

interface TgScreenProps {
  title: string;
  back?: string;
  testId: string;
  children: ReactNode;
}

export function TgScreen({ title, back, testId, children }: TgScreenProps) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const inTg = telegram.isInTelegram();
  const canGoBack = useContext(TgHistoryContext);
  const goBack = useCallback(() => {
    if (!back) return;
    if (canGoBack()) navigate(-1);
    else navigate(back, { replace: true });
  }, [back, canGoBack, navigate]);
  useTelegramBackButton(!!back && inTg, goBack);

  return (
    <div data-testid={testId} className="tg-screen">
      <Seo title={`${title} · Mini App`} path={pathname} description="Telegram Mini App" noindex />
      <header className="sticky top-0 z-20 flex h-[60px] items-center gap-2.5 bg-background px-[22px]">
        {back && !inTg && (
          <button type="button" data-testid="tg-back-button" onClick={goBack} aria-label="Назад" className="-ml-2 grid size-11 place-items-center rounded-full hover:bg-muted">
            <ChevronLeft className="size-5" />
          </button>
        )}
        {!back && <LogoMark animated className="size-[31px]" />}
        {back ? (
          <h1 data-testid="tg-screen-title" className="min-w-0 flex-1 truncate text-[17px] font-bold">{title}</h1>
        ) : (
          <span data-testid="tg-header-brand" className="min-w-0 flex-1 truncate text-[17px] font-bold">{VPN_BRAND}</span>
        )}
        <DemoBadge />
      </header>
      {!back && <h1 data-testid="tg-screen-title" className="px-[22px] pt-2 text-[28px] font-bold leading-tight tracking-tight">{title}</h1>}
      <div className="space-y-3 px-[22px] pb-8 pt-4">{children}</div>
    </div>
  );
}

interface BottomSheetProps {
  open: boolean;
  onClose: () => void;
  title: string;
  testId: string;
  children: ReactNode;
}

export function BottomSheet({ open, onClose, title, testId, children }: BottomSheetProps) {
  const root = useContext(SheetRootContext);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!root) return null;
  return createPortal(
    <AnimatePresence>
      {open && (
        <div className="pointer-events-auto absolute inset-0">
          <motion.div data-testid={`${testId}-overlay`} className="absolute inset-0 bg-black/50 backdrop-blur-[2px]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={title}
            data-testid={testId}
            initial={{ y: "100%" }}
            animate={{ y: 0 }}
            exit={{ y: "100%" }}
            transition={{ type: "spring", damping: 32, stiffness: 340 }}
            className="absolute inset-x-0 bottom-0 max-h-[90%] overflow-y-auto rounded-t-[1.75rem] border-t border-border bg-card px-5 pt-3"
            style={{ paddingBottom: "calc(20px + var(--tg-safe-bottom, env(safe-area-inset-bottom)))" }}
          >
            <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-muted-foreground/30" />
            <div className="mb-4 flex items-center justify-between gap-3">
              <p className="font-display text-base font-bold">{title}</p>
              <button type="button" data-testid={`${testId}-close`} onClick={onClose} aria-label="Закрыть" className="grid size-11 place-items-center rounded-full bg-muted/60"><X className="size-4" /></button>
            </div>
            {children}
          </motion.div>
        </div>
      )}
    </AnimatePresence>,
    root,
  );
}
