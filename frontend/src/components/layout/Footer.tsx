import { Link } from 'react-router-dom';
import { Logo } from '@/components/common/Logo';
import { SUPPORT_TELEGRAM_URL,TELEGRAM_BOT_URL } from '@/config/brand';
import { useDemoMode } from '@/contexts/DemoModeContext';

export function Footer() {
  const {demoMode} = useDemoMode();
  return <footer className="terminal-footer" data-testid="site-footer"><div className="terminal-container">
    <div className="terminal-footer-main"><div><Logo /><p>Ваша сеть. Ваши правила.<br />VPN для устройств и готовые роутеры для дома.</p><p className="terminal-kicker">CONNECTION STARTS WITH TEA_</p></div>
      <div className="terminal-footer-links"><span className="terminal-kicker">Навигация</span><Link to="/tariffs">VPN-подписки</Link><Link to="/routers">Роутеры</Link><Link to="/connect">Как подключить</Link><Link to="/dashboard">Личный кабинет</Link><Link to="/help">Поддержка</Link></div>
      <div className="terminal-footer-links"><span className="terminal-kicker">Остаёмся на связи</span><a href={SUPPORT_TELEGRAM_URL} target="_blank" rel="noreferrer">Telegram-поддержка ↗</a><a href={TELEGRAM_BOT_URL} target="_blank" rel="noreferrer">Наш Telegram-бот ↗</a><Link to="/legal/terms">Пользовательское соглашение</Link><Link to="/legal/privacy">Конфиденциальность</Link><Link to="/legal/refund">Условия возврата</Link></div>
    </div>
    <div className="terminal-footer-bottom"><span>© {new Date().getFullYear()} VPN TEA <span aria-hidden="true">//</span> ALL SYSTEMS YOURS.</span><span>{demoMode?'[ ПРЕВЬЮ / ДЕМОНСТРАЦИОННЫЕ ДАННЫЕ ]':'[ YOUR NETWORK. YOUR RULES. ]'}</span><span>ASCII TERMINAL EDITION / 01</span></div>
  </div></footer>;
}
