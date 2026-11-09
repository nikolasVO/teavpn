import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Logo } from '@/components/common/Logo';
import { ThemeToggle } from '@/components/common/ThemeToggle';
import { AsciiGlobe } from '@/components/ascii/AsciiGlobe';
import '@/styles/auth.css';

export function AuthFrame({ children }: { children: ReactNode }) {
  return <div className="auth-shell" data-testid="auth-shell">
    <a className="terminal-skip" href="#auth-content">Перейти ко входу</a>
    <header className="auth-header"><Logo /><div><Link to="/" className="auth-home">← На сайт</Link><ThemeToggle /></div></header>
    <main className="auth-stage" id="auth-content">
      <section className="auth-story" aria-label="Аккаунт TeaVPN">
        <span className="terminal-kicker">YOUR NETWORK / YOUR SPACE</span>
        <h2>Ваша сеть.<br /><span>Один аккаунт.</span></h2>
        <p>Телефон, компьютер и домашний роутер.<br />Всё, что нужно для подключения, — рядом.</p>
        <div className="auth-network" aria-hidden="true"><span className="auth-coordinate">TEA / NETWORK</span><AsciiGlobe /><span className="auth-network-node auth-network-node--a">[ PHONE ]</span><span className="auth-network-node auth-network-node--b">[ ROUTER ]</span><span className="auth-network-node auth-network-node--c">[ DESKTOP ]</span><span className="auth-coordinate auth-coordinate--end">YOUR PRIVATE SPACE_</span></div>
        <div className="auth-story-footer"><span>[ 01 ] Подписки</span><span>[ 02 ] Устройства</span><span>[ 03 ] Роутеры</span></div>
      </section>
      <section className="auth-card terminal-panel">{children}</section>
    </main>
    <footer className="auth-footer"><span>VPN TEA / На вашей стороне.</span><div><Link to="/legal/privacy">Конфиденциальность</Link><Link to="/help">Помощь ↗</Link></div></footer>
  </div>;
}
