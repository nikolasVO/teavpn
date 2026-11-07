import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { CreditCard, Ellipsis, Home, Layers, LifeBuoy, LogOut, MonitorSmartphone, Server, Settings, type LucideIcon } from "lucide-react";
import { Logo } from "@/components/common/Logo";
import { UserAvatar } from "@/components/common/DemoLabel";
import { DemoBadge } from "@/components/common/DemoBadge";
import { ThemeToggle } from "@/components/common/ThemeToggle";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { useAuth } from "@/contexts/AuthContext";
import { cn } from "@/lib/utils";

interface NavItem { to: string; label: string; icon: LucideIcon; id: string; end?: boolean }

export const DASHBOARD_NAV: NavItem[] = [
  { to: "/dashboard", label: "Главная", icon: Home, id: "home", end: true },
  { to: "/dashboard/subscriptions", label: "Мои подписки", icon: Layers, id: "subscriptions" },
  { to: "/dashboard/devices", label: "Устройства", icon: MonitorSmartphone, id: "devices" },
  { to: "/dashboard/servers", label: "Мои серверы", icon: Server, id: "servers" },
  { to: "/dashboard/payments", label: "Платежи", icon: CreditCard, id: "payments" },
  { to: "/dashboard/support", label: "Поддержка", icon: LifeBuoy, id: "support" },
  { to: "/dashboard/settings", label: "Настройки", icon: Settings, id: "settings" },
];

const BOTTOM_IDS = ["home", "subscriptions", "devices", "support"];
const BOTTOM_LABELS: Record<string, string> = { subscriptions: "Подписки", support: "Помощь" };

function SessionBadge({ testId }: { testId: string }) {
  return (
    <span data-testid={testId} className="inline-flex items-center gap-1.5 rounded-full border border-warning/30 bg-warning/10 px-2.5 py-0.5 text-[10px] font-bold text-warning">
      <span className="size-1.5 rounded-full bg-warning" /> Демо-сессия
    </span>
  );
}

function NavList({ prefix, onNavigate }: { prefix: string; onNavigate?: () => void }) {
  return (
    <nav className="grid gap-1" aria-label="Кабинет">
      {DASHBOARD_NAV.map((n) => (
        <NavLink
          key={n.id}
          to={n.to}
          end={n.end}
          onClick={onNavigate}
          data-testid={`${prefix}-nav-${n.id}`}
          className={({ isActive }) =>
            cn(
              "group flex min-h-[48px] items-center gap-3 rounded-2xl px-3 text-[15px] font-semibold transition-colors",
              isActive ? "bg-muted text-foreground [&>svg]:text-primary" : "text-muted-foreground hover:bg-muted/50 hover:text-foreground",
            )
          }
        >
          <n.icon className="size-[18px] shrink-0" />
          {n.label}
        </NavLink>
      ))}
    </nav>
  );
}

function UserBlock({ prefix, onLogout }: { prefix: string; onLogout: () => void }) {
  const { session } = useAuth();
  if (!session) return null;
  return (
    <div className="rounded-2xl border border-border/70 bg-muted/30 p-3">
      <div className="flex items-center gap-3">
        <UserAvatar name={session.user.name} />
        <div className="min-w-0">
          <p data-testid={`${prefix}-user-name`} className="truncate text-sm font-semibold">{session.user.name}</p>
          <SessionBadge testId={`${prefix}-demo-session-badge`} />
        </div>
      </div>
      <button type="button" data-testid={`${prefix}-logout-button`} onClick={onLogout} className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl border border-border py-2 text-xs font-semibold text-muted-foreground transition-colors hover:border-destructive/40 hover:text-destructive">
        <LogOut className="size-3.5" /> Выйти
      </button>
    </div>
  );
}

export function DashboardLayout() {
  const { signOut } = useAuth();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const logout = async () => {
    setMenuOpen(false);
    navigate("/", { replace: true });
    await signOut();
  };

  return (
    <div data-testid="dashboard-layout" className="relative min-h-screen overflow-x-clip">
      <div className="page-aurora" aria-hidden="true" />
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[272px] flex-col gap-6 bg-card p-5 lg:flex">
        <div className="px-2 pt-1"><Logo /></div>
        <NavList prefix="sidebar" />
        <div className="mt-auto space-y-3">
          <div className="flex items-center justify-between px-1">
            <DemoBadge />
            <ThemeToggle testId="sidebar-theme-toggle" />
          </div>
          <UserBlock prefix="sidebar" onLogout={logout} />
        </div>
      </aside>

      <header className="sticky top-0 bg-background z-40 flex h-14 items-center justify-between gap-2 px-4 lg:hidden">
        <Logo />
        <div className="flex items-center gap-2">
          <SessionBadge testId="mobile-demo-session-badge" />
          <ThemeToggle testId="mobile-dashboard-theme-toggle" className="size-9" />
        </div>
      </header>

      <main className="relative z-10 px-4 pb-28 pt-6 sm:px-6 lg:ml-[280px] lg:px-10 lg:pb-12 lg:pt-10">
        <div className="mx-auto max-w-6xl">
          <Outlet />
        </div>
      </main>

      <nav className="fixed inset-x-4 bottom-4 z-40 grid h-[66px] grid-cols-5 items-center rounded-[22px] bg-card px-1.5 shadow-[0_10px_30px_-12px_rgba(0,0,0,0.35)] lg:hidden" aria-label="Кабинет">
        {DASHBOARD_NAV.filter((n) => BOTTOM_IDS.includes(n.id)).map((n) => (
          <NavLink
            key={n.id}
            to={n.to}
            end={n.end}
            data-testid={`bottom-nav-${n.id}`}
            className={({ isActive }) => cn("flex flex-col items-center gap-1 rounded-xl py-2 text-[11px] font-medium transition-colors [&.active>svg]:text-primary", isActive ? "text-foreground" : "text-muted-foreground")}
          >
            <n.icon className="size-5" />
            <span className="truncate">{BOTTOM_LABELS[n.id] ?? n.label}</span>
          </NavLink>
        ))}
        <button type="button" data-testid="bottom-nav-more" onClick={() => setMenuOpen(true)} className="flex flex-col items-center gap-1 rounded-xl py-2 text-[10px] font-semibold text-muted-foreground">
          <Ellipsis className="size-5" /> Ещё
        </button>
      </nav>

      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetContent data-testid="dashboard-drawer">
          <SheetTitle className="sr-only">Меню кабинета</SheetTitle>
          <SheetDescription className="sr-only">Разделы личного кабинета</SheetDescription>
          <Logo />
          <NavList prefix="drawer" onNavigate={() => setMenuOpen(false)} />
          <Link to="/" onClick={() => setMenuOpen(false)} data-testid="drawer-site-link" className="px-3 text-sm text-muted-foreground hover:text-primary">← На сайт</Link>
          <div className="mt-auto"><UserBlock prefix="drawer" onLogout={logout} /></div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
