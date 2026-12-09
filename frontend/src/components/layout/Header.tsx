import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { Logo } from '@/components/common/Logo';
import { useAuth } from '@/contexts/AuthContext';

export const NAV_LINKS = [
  {to:'/',label:'Главная',id:'home'},
  {to:'/tariffs',label:'VPN-подписки',id:'tariffs'},
  {to:'/routers',label:'Роутеры',id:'routers'},
  {to:'/apps',label:'Приложения',id:'apps'},
  {to:'/connect',label:'Как подключить',id:'connect'},
  {to:'/help',label:'Поддержка',id:'help'},
];
export function Header() {
  const [open,setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const {session} = useAuth();
  const location = useLocation();
  useEffect(()=>setOpen(false),[location.pathname, location.search, location.hash]);
  useEffect(()=>{
    if (!open) return;
    const close=(event:KeyboardEvent)=>{
      if(event.key==='Escape') {
        event.preventDefault();
        setOpen(false);
        trigger.current?.focus();
      }
    };
    window.addEventListener('keydown',close); return()=>window.removeEventListener('keydown',close);
  },[open]);
  useEffect(()=>{
    const mobile = window.matchMedia('(max-width: 1020px)');
    const closeOnDesktop = () => { if (!mobile.matches) setOpen(false); };
    mobile.addEventListener('change', closeOnDesktop);
    return () => mobile.removeEventListener('change', closeOnDesktop);
  },[]);
  return <header className="terminal-header" data-testid="site-header">
    <div className="terminal-container terminal-header-inner">
      <Logo />
      <nav className="terminal-nav" aria-label="Основная навигация">{NAV_LINKS.map(l=><NavLink end={l.to==='/'} key={l.id} to={l.to} data-testid={`nav-${l.id}`}>{l.label}</NavLink>)}</nav>
      <div className="terminal-header-actions">
        <Link className="header-account terminal-muted" style={{fontSize:10}} data-testid={session?'header-dashboard-link':'header-login-link'} to={session?'/dashboard':'/login'} onClick={()=>setOpen(false)}>{session?'Мой VPN':'Войти'}</Link>
        <Link to="/tariffs" className="terminal-button" data-testid="header-cta-button" onClick={()=>setOpen(false)}>Подключить VPN <span aria-hidden="true">→</span></Link>
        <button ref={trigger} type="button" className="terminal-mobile-trigger" aria-label={open?'Закрыть меню':'Открыть меню'} aria-expanded={open} aria-controls="terminal-mobile-menu" data-testid="mobile-menu-button" onClick={()=>setOpen(value=>!value)}>{open?'[ × ]':'[ = ]'}</button>
      </div>
    </div>
    {open&&<nav id="terminal-mobile-menu" data-testid="mobile-menu" className="terminal-mobile-menu" aria-label="Мобильная навигация">{NAV_LINKS.map((l,i)=><Link data-testid={`mobile-nav-${l.id}`} key={l.id} to={l.to} onClick={()=>setOpen(false)}><span><span className="terminal-muted">0{i+1} / </span>{l.label}</span><span aria-hidden="true">↗</span></Link>)}<Link to={session?'/dashboard':'/login'} data-testid="mobile-login-link" onClick={()=>setOpen(false)}>Личный кабинет <span aria-hidden="true">↗</span></Link></nav>}
  </header>;
}
