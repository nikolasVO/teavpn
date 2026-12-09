import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useNavigate, useLocation } from "react-router-dom";
import { House, Layers, Smartphone, Router, ReceiptText, Settings, CircleHelp, UserRound, Menu, X } from "lucide-react";
import { ThemeToggle } from "@/components/common/ThemeToggle";
import { Logo } from "@/components/common/Logo";
import { useAuth } from "@/contexts/AuthContext";
import { accountDestination } from "@/lib/accountNavigation";
import "@/styles/dashboard.css";

export const DASHBOARD_NAV = [
  { to: "/dashboard", label: "Главная", id: "home", code: "01", icon: House, end: true },
  { to: "/dashboard/subscriptions", label: "Мои подписки", id: "subscriptions", code: "02", icon: Layers },
  { to: "/dashboard/devices", label: "Устройства", id: "devices", code: "03", icon: Smartphone },
  { to: "/dashboard/routers", label: "Мои роутеры", id: "routers", code: "04", icon: Router },
  { to: "/dashboard/payments", label: "Заказы и оплата", id: "payments", code: "05", icon: ReceiptText },
  { to: "/dashboard/settings", label: "Профиль и настройки", id: "settings", code: "06", icon: Settings },
  { to: "/dashboard/support", label: "Поддержка", id: "support", code: "07", icon: CircleHelp },
];
export function DashboardLayout() {
  const { session, signOut } = useAuth(); const navigate = useNavigate(); const location = useLocation();
  const mini = location.pathname.startsWith("/tg");
  const [open, setOpen] = useState(false); const menuButton = useRef<HTMLButtonElement>(null);
  const to = (path: string) => accountDestination(path, mini);
  useEffect(() => { setOpen(false); window.scrollTo({ top: 0, behavior: "auto" }); }, [location.pathname]);
  useEffect(() => {
    if (!open) return;
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { setOpen(false); menuButton.current?.focus(); } };
    window.addEventListener("keydown", escape); return () => window.removeEventListener("keydown", escape);
  }, [open]);
  const logout = async () => { await signOut(); navigate("/", { replace: true }); };
  const links = (prefix: string) => <nav aria-label="Разделы кабинета" className="dashboard-navigation">{DASHBOARD_NAV.map(n => <NavLink key={n.id} end={n.end} to={to(n.to)} onClick={() => setOpen(false)} data-testid={`${prefix}-nav-${n.id}`}><n.icon size={19} aria-hidden="true" /><span>{n.label}</span><span aria-hidden="true">›</span></NavLink>)}<Link to={to("/shop")} className="dashboard-shop-link">Подключить VPN <span aria-hidden="true">→</span></Link></nav>;
  const bottom = [
    { to: "/dashboard", label: "Главная", id: "home", icon: House, end: true },
    { to: "/dashboard/devices", label: "Устройства", id: "devices", icon: Smartphone, end: false },
    { to: mini ? "/tg/help" : "/dashboard/support", label: "Помощь", id: "support", icon: CircleHelp, end: false },
    { to: "/dashboard/settings", label: "Профиль", id: "settings", icon: UserRound, end: false },
  ];
  return <div className={`dashboard-terminal${mini ? " dashboard-mini" : ""}`} data-testid="dashboard-layout">
    <a className="terminal-skip" href="#dashboard-content">Перейти к кабинету</a>
    <aside className="dashboard-sidebar"><Logo to={mini ? "/tg" : "/"} /><div className="dashboard-nav-title">[ Мой VPN ]</div>{links("sidebar")}<Link to="/" className="dashboard-back-link">← На сайт</Link><div className="dashboard-user-block"><span className="terminal-kicker">{session?.isDemo ? "Демо-сессия" : "Ваш аккаунт"}</span><strong data-testid="sidebar-user-name">{session?.user.name}</strong><span>{session?.user.email || session?.user.telegramUsername || "TeaVPN"}</span><button type="button" onClick={logout} data-testid="sidebar-logout-button">Выйти из аккаунта</button></div></aside>
    <header className="dashboard-mobile-header"><Logo to={mini ? "/tg" : "/dashboard"} /><div className="dashboard-mobile-actions"><ThemeToggle testId="dashboard-mobile-theme" /><button ref={menuButton} type="button" aria-label={open ? "Закрыть меню кабинета" : "Открыть меню кабинета"} aria-expanded={open} aria-controls="dashboard-mobile-navigation" onClick={() => setOpen(!open)} data-testid="bottom-nav-more">{open ? <X size={21} /> : <Menu size={21} />}<span>Меню</span></button></div></header>
    {open && <div className="dashboard-mobile-navigation" id="dashboard-mobile-navigation">{links("drawer")}<div className="terminal-actions"><Link to="/">На сайт</Link><button type="button" onClick={logout}>Выйти</button></div></div>}
    <main className="dashboard-main" id="dashboard-content"><div className="dashboard-topline"><span>[ TeaVPN / Личный кабинет ]</span><span className={session?.isDemo ? "dashboard-preview" : "terminal-muted"}>{session?.isDemo ? "Демо" : "Ваш аккаунт"}</span><ThemeToggle testId="dashboard-theme" /></div><Outlet /></main>
    <nav className="dashboard-bottom-nav" aria-label="Быстрая навигация">{bottom.map(n => <NavLink key={n.id} end={n.end} to={to(n.to)} data-testid={`bottom-nav-${n.id}`}><n.icon size={21} aria-hidden="true" />{n.label}</NavLink>)}</nav>
  </div>;
}
