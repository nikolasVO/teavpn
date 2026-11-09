import { useEffect, useRef, useState } from 'react';
import { Link,NavLink,Outlet,useNavigate,useLocation } from 'react-router-dom';
import { ThemeToggle } from '@/components/common/ThemeToggle';
import { Logo } from '@/components/common/Logo';
import { useAuth } from '@/contexts/AuthContext';
import '@/styles/dashboard.css';
export const DASHBOARD_NAV=[
  {to:'/dashboard',label:'Обзор',id:'home',code:'01',end:true},
  {to:'/dashboard/subscriptions',label:'Моя подписка',id:'subscriptions',code:'02'},
  {to:'/dashboard/devices',label:'Устройства',id:'devices',code:'03'},
  {to:'/dashboard/routers',label:'Мои роутеры',id:'routers',code:'04'},
  {to:'/dashboard/payments',label:'Заказы и оплата',id:'payments',code:'05'},
  {to:'/dashboard/settings',label:'Настройки',id:'settings',code:'06'},
  {to:'/dashboard/support',label:'Поддержка',id:'support',code:'07'},
];
export function DashboardLayout(){
  const {session,signOut}=useAuth();const navigate=useNavigate();const[open,setOpen]=useState(false);const location=useLocation();const menuButton=useRef<HTMLButtonElement>(null);
  useEffect(()=>{setOpen(false);window.scrollTo({top:0,behavior:'auto'});},[location.pathname]);
  useEffect(()=>{if(!open)return;const escape=(event:KeyboardEvent)=>{if(event.key==='Escape'){setOpen(false);menuButton.current?.focus();}};window.addEventListener('keydown',escape);return()=>window.removeEventListener('keydown',escape);},[open]);
  const logout=async()=>{await signOut();navigate('/',{replace:true});};
  const links=(prefix:string)=><nav aria-label="Разделы кабинета" className="dashboard-navigation">{DASHBOARD_NAV.map(n=><NavLink key={n.id} end={n.end} to={n.to} onClick={()=>setOpen(false)} data-testid={`${prefix}-nav-${n.id}`}><span>{n.code}</span><span>{n.label}</span><span aria-hidden="true">↗</span></NavLink>)}</nav>;
  return <div className="dashboard-terminal" data-testid="dashboard-layout"><a className="terminal-skip" href="#dashboard-content">Перейти к кабинету</a><aside className="dashboard-sidebar"><Logo/><div className="dashboard-nav-title">&gt; ACCOUNT_TERMINAL_</div>{links('sidebar')}<Link to="/" className="dashboard-back-link">← НА САЙТ</Link><div className="dashboard-user-block"><span className="terminal-kicker">{session?.isDemo?'ДЕМО-СЕССИЯ':'СЕССИЯ АККАУНТА'}</span><strong data-testid="sidebar-user-name">{session?.user.name}</strong><span>{session?.user.email||session?.user.telegramUsername||'TEAVPN ACCOUNT'}</span><button type="button" onClick={logout} data-testid="sidebar-logout-button">[ ВЫЙТИ ]</button></div></aside><header className="dashboard-mobile-header"><Logo/><div className="dashboard-mobile-actions"><ThemeToggle testId="dashboard-mobile-theme"/><button ref={menuButton} type="button" aria-label={open?'Закрыть меню кабинета':'Открыть меню кабинета'} aria-expanded={open} aria-controls="dashboard-mobile-navigation" onClick={()=>setOpen(!open)} data-testid="bottom-nav-more">{open?'[ × ]':'[ = ]'}</button></div></header>{open&&<div className="dashboard-mobile-navigation" id="dashboard-mobile-navigation">{links('drawer')}<div className="terminal-actions"><Link to="/">← НА САЙТ</Link><button type="button" onClick={logout}>ВЫЙТИ</button></div></div>}<main className="dashboard-main" id="dashboard-content"><div className="dashboard-topline"><span>VPN TEA / ЛИЧНЫЙ КАБИНЕТ</span><span className={session?.isDemo?'dashboard-preview':'terminal-green'}>{session?.isDemo?'[ ПРЕВЬЮ / ДЕМОДАННЫЕ ]':'[ АККАУНТ ]'}</span><ThemeToggle testId="dashboard-theme"/></div><Outlet/></main><nav className="dashboard-bottom-nav" aria-label="Быстрая навигация">{DASHBOARD_NAV.filter(n=>['home','subscriptions','routers','support'].includes(n.id)).map(n=><NavLink key={n.id} end={n.end} to={n.to} data-testid={`bottom-nav-${n.id}`}><span>[ {n.code} ]</span>{n.label==='Моя подписка'?'Подписка':n.label==='Мои роутеры'?'Роутеры':n.label}</NavLink>)}</nav></div>;
}
