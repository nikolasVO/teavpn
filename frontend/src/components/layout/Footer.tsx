import { Link } from 'react-router-dom';
import { Logo } from '@/components/common/Logo';
import { SUPPORT_TELEGRAM_URL,TELEGRAM_BOT_URL } from '@/config/brand';
import { useDemoMode } from '@/contexts/DemoModeContext';
import company from '@/config/company.json';
import '@/styles/company.css';

export function Footer() {
  const {demoMode} = useDemoMode();
  return <footer className="terminal-footer" data-testid="site-footer"><div className="terminal-container">
    <div className="terminal-footer-main"><div><Logo /><p>Ваша сеть. Ваши правила.<br />VPN для устройств и готовые роутеры для дома.</p></div>
      <div className="terminal-footer-links"><span className="terminal-kicker">Навигация</span><Link to="/tariffs">VPN-подписки</Link><Link to="/routers">Роутеры</Link><Link to="/apps">Приложения</Link><Link to="/connect">Как подключить</Link><Link to="/dashboard">Личный кабинет</Link><Link to="/help">Поддержка</Link></div>
      <div className="terminal-footer-links"><span className="terminal-kicker">Остаёмся на связи</span><a href={SUPPORT_TELEGRAM_URL} target="_blank" rel="noreferrer">Telegram-поддержка ↗</a><a href={TELEGRAM_BOT_URL} target="_blank" rel="noreferrer">Наш Telegram-бот ↗</a><Link to="/legal/terms">Публичная оферта</Link><Link to="/legal/terms#referrals">Реферальная программа</Link><Link to="/legal/privacy">Конфиденциальность</Link><Link to="/legal/refund">Условия возврата</Link></div>
    </div>
    <section className="terminal-seller" aria-label="Сведения о продавце">
      <p>Услуги VPN TEA предоставляет <strong>{company.name}</strong> · БИН {company.bin}</p>
      <address>{company.address}</address>
      <div className="terminal-seller-contacts"><a href={`mailto:${company.email}`}>{company.email}</a><a href={`tel:${company.phoneHref}`}>{company.phone}</a><Link to="/legal/company">Реквизиты и контакты ↗</Link></div>
    </section>
    <div className="terminal-footer-bottom"><span>© {new Date().getFullYear()} VPN TEA</span><span>{demoMode?'[ ПРЕВЬЮ / ДЕМОНСТРАЦИОННЫЕ ДАННЫЕ ]':'[ YOUR NETWORK. YOUR RULES. ]'}</span></div>
  </div></footer>;
}
