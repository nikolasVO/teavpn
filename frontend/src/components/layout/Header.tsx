import { useEffect, useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { Menu } from "lucide-react";
import { Logo } from "@/components/common/Logo";
import { DemoBadge, DemoModeSwitch } from "@/components/common/DemoBadge";
import { ThemeToggle } from "@/components/common/ThemeToggle";
import { Button } from "@/components/ui/button";
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { useAuth } from "@/contexts/AuthContext";
import { cn } from "@/lib/utils";

export const NAV_LINKS = [
  { to: "/tariffs", label: "Тарифы", id: "tariffs" },
  { to: "/vip", label: "VIP-серверы", id: "vip" },
  { to: "/connect", label: "Подключение", id: "connect" },
  { to: "/help", label: "База знаний", id: "help" },
  { to: "/#faq", label: "FAQ", id: "faq" },
];

function MobileMenu() {
  return (
    <Sheet>
      <SheetTrigger asChild>
        <button
          type="button"
          data-testid="mobile-menu-button"
          aria-label="Открыть меню"
          className="grid size-10 place-items-center rounded-full border border-border transition-colors hover:border-primary/50 lg:hidden"
        >
          <Menu className="size-5" />
        </button>
      </SheetTrigger>
      <SheetContent data-testid="mobile-menu">
        <SheetTitle className="sr-only">Меню</SheetTitle>
        <SheetDescription className="sr-only">Навигация по сайту</SheetDescription>
        <Logo />
        <nav className="mt-4 flex flex-col">
          {NAV_LINKS.map((l) => (
            <SheetClose asChild key={l.id}>
              <Link
                to={l.to}
                data-testid={`mobile-nav-${l.id}`}
                className="border-b border-border/60 py-4 font-display text-lg font-semibold transition-colors hover:text-primary"
              >
                {l.label}
              </Link>
            </SheetClose>
          ))}
        </nav>
        <div className="glass space-y-4 rounded-2xl p-4">
          <DemoModeSwitch testId="mobile-demo-switch" />
          <div className="flex items-center justify-between text-sm font-medium">
            <span>Тема оформления</span>
            <ThemeToggle testId="mobile-theme-toggle" />
          </div>
        </div>
        <div className="mt-auto grid gap-3">
          <AccountLink mobile />
          <SheetClose asChild>
            <Button asChild data-testid="mobile-cta-button">
              <Link to="/tariffs">Подключить VPN</Link>
            </Button>
          </SheetClose>
        </div>
      </SheetContent>
    </Sheet>
  );
}

function AccountLink({ mobile }: { mobile?: boolean }) {
  const { session } = useAuth();
  const to = session ? "/dashboard" : "/login";
  const label = session ? "Кабинет" : "Войти";
  if (mobile)
    return (
      <SheetClose asChild>
        <Button asChild variant="secondary" data-testid="mobile-login-link">
          <Link to={to}>{label}</Link>
        </Button>
      </SheetClose>
    );
  return (
    <Button asChild variant="ghost" size="sm" className="hidden md:inline-flex" data-testid={session ? "header-dashboard-link" : "header-login-link"}>
      <Link to={to}>{label}</Link>
    </Button>
  );
}

export function Header() {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header data-testid="site-header" className="fixed inset-x-0 top-0 z-50 px-3 pt-3 sm:px-5">
      <div
        className={cn(
          "mx-auto flex h-14 max-w-7xl items-center justify-between gap-3 rounded-2xl px-3 transition-[background-color,box-shadow,border-color] duration-300 sm:h-16 sm:px-5",
          scrolled ? "glass-strong" : "border border-transparent",
        )}
      >
        <Logo animated />
        <nav className="hidden items-center gap-1 lg:flex" aria-label="Основная навигация">
          {NAV_LINKS.map((l) => (
            <NavLink
              key={l.id}
              to={l.to}
              data-testid={`nav-${l.id}`}
              className={({ isActive }) =>
                cn(
                  "rounded-full px-4 py-2 text-sm font-medium transition-colors hover:text-primary",
                  isActive && l.id !== "faq" ? "bg-muted/70 text-foreground" : "text-muted-foreground",
                )
              }
            >
              {l.label}
            </NavLink>
          ))}
        </nav>
        <div className="flex items-center gap-2">
          <DemoBadge />
          <ThemeToggle className="hidden sm:grid" />
          <AccountLink />
          <Button asChild size="sm" className="hidden sm:inline-flex" data-testid="header-cta-button">
            <Link to="/tariffs">Подключить</Link>
          </Button>
          <MobileMenu />
        </div>
      </div>
    </header>
  );
}
