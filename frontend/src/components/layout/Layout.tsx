import { useEffect } from 'react';
import { Outlet,useLocation } from 'react-router-dom';
import { Header } from './Header';
import { Footer } from './Footer';
export function Layout() {
  const {pathname,hash}=useLocation();
  useEffect(()=>{
    if(hash){const id=window.setTimeout(()=>document.getElementById(hash.slice(1))?.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'}),80);return()=>window.clearTimeout(id);}
    window.scrollTo({top:0,behavior:'auto'});
  },[pathname,hash]);
  return <div className="terminal-shell"><a className="terminal-skip" href="#main-content">Перейти к содержимому</a><Header /><main id="main-content"><Outlet /></main><Footer /></div>;
}
