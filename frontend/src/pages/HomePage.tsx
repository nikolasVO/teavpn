import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Seo } from '@/components/common/Seo';
import { RouterViewer } from '@/components/routers/RouterViewer';
import { HomeSubscriptions } from '@/components/home/HomeSubscriptions';
import { AppTerminalPreview } from '@/components/home/AppTerminalPreview';
import { HomePlatforms } from '@/components/home/HomePlatforms';
import '@/styles/home.css';

const faqs=[
  ['Что выбрать: подписку или роутер?','Подписка подходит для отдельных устройств: телефона, компьютера или планшета. Готовый роутер подключает домашнюю сеть. Условия VPN-доступа для роутера указываются отдельно в карточке устройства.'],
  ['Чем отличаются MAX и ULTRA?','MAX рассчитан на повседневные задачи со скоростью VPN до 350 Мбит/с, ULTRA — до 1000 Мбит/с. Скорость зависит от провайдера, сервера и оборудования. Доступные тарифы и периоды отображаются в каталоге.'],
  ['Нужно ли настраивать готовый роутер?','VPN и веб-панель будут установлены заранее. После получения нужно подключить питание и интернет, войти в свою сеть и привязать доступ. Индивидуальные реквизиты передаются владельцу вместе с устройством.'],
  ['Входит ли подписка в стоимость роутера?','Только если это прямо указано в условиях выбранной комплектации. Мы отдельно показываем включённый срок доступа и условия продления. Бессрочная подписка автоматически не предоставляется.'],
  ['Как продлить VPN и где найти настройки?','В личном кабинете доступны ваши профили, срок доступа, поддерживаемые действия и ссылка подключения. Доступные периоды продления и стоимость определяются текущим серверным каталогом.'],
  ['Что делать, если VPN не подключается?','Проверьте доступ к интернету и срок подписки, обновите профиль в приложении и попробуйте другую локацию. В разделе помощи есть инструкции, а Telegram-поддержка поможет разобраться.'],
];

export default function HomePage() {
  const [model,setModel]=useState<'max'|'ultra'>('ultra');
  useEffect(() => {
    if (!('IntersectionObserver' in window) || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const sections = document.querySelectorAll<HTMLElement>('.home-section');
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          (entry.target as HTMLElement).dataset.reveal = 'visible';
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: .04 });
    sections.forEach(section => { section.dataset.reveal = 'pending'; observer.observe(section); });
    return () => { observer.disconnect(); sections.forEach(section => delete section.dataset.reveal); };
  }, []);
  return <>
    <Seo path="/" title="Ваша сеть. Ваши правила." description="TeaVPN для телефона, компьютера, телевизора и всей домашней сети. Приложения, VPN-подписки MAX и ULTRA и готовые роутеры." />
    <section className="terminal-hero terminal-container" aria-labelledby="hero-heading">
      <div className="terminal-hero-grid">
        <div className="terminal-hero-copy"><p className="terminal-kicker terminal-hero-eyebrow">YOUR NETWORK. YOUR RULES.</p><h1 id="hero-heading">Интернет <br />под вашим<br /><span>контролем.</span></h1><p className="terminal-hero-description">VPN для телефона, компьютера и ТВ.<br />Готовые роутеры для всего дома.</p><div className="terminal-hero-actions"><Link to="/tariffs" className="terminal-button" data-testid="hero-vpn-cta">ПОДКЛЮЧИТЬ VPN <span>↗</span></Link><Link to="/routers" className="terminal-button terminal-button--secondary" data-testid="hero-router-cta">ВЫБРАТЬ РОУТЕР <span>↗</span></Link></div><p className="terminal-hero-footnote"><span>[ + ]</span> Меньше настроек. Больше возможностей.</p></div>
        <div className="terminal-hero-model"><RouterViewer variant={model} className="terminal-hero-viewer" /><div className="terminal-model-switch" role="group" aria-label="Модель роутера"><button type="button" aria-pressed={model==='max'} data-testid="hero-model-max" onClick={()=>setModel('max')}>[ ROUTER MAX ]</button><button type="button" aria-pressed={model==='ultra'} data-testid="hero-model-ultra" onClick={()=>setModel('ultra')}>[ ROUTER ULTRA ]</button></div><div className="terminal-model-bottom"><Link to={`/routers/${model}`}>Об устройстве ↗</Link></div></div>
      </div>

    </section>
    <section className="terminal-container home-section" aria-labelledby="directions-heading"><div className="terminal-section-head"><div><span className="terminal-kicker">01 / ВЫБЕРИТЕ ФОРМАТ</span><h2 id="directions-heading">Свобода подключения.<br />В двух исполнениях.</h2></div><p>На личном устройстве или сразу во всей домашней сети. Начните с того, что подходит вам.</p></div><div className="terminal-directions"><Link to="/tariffs" className="terminal-direction" data-testid="direction-subscriptions"><div className="terminal-direction-top"><span>01 / ДЛЯ УСТРОЙСТВ</span><span>[ VPN ]</span></div><pre aria-hidden="true">{String.raw`  .--------------------.
  |  >_                |
  |  :: VPN TEA ::     |
  |  ................  |
  '----------+---------'
          ___|___
         /_______\
`}</pre><h3>VPN-подписки<span>↗</span></h3><p>Один доступ — на смартфоне, компьютере<br className="desktop-break" /> и других поддерживаемых устройствах.</p><div className="terminal-direction-link">ВЫБРАТЬ ПОДПИСКУ <span>---&gt;</span></div></Link><Link to="/routers" className="terminal-direction" data-testid="direction-routers"><div className="terminal-direction-top"><span>02 / ДЛЯ ДОМА</span><span>[ WIFI ]</span></div><pre aria-hidden="true">{String.raw`   |:|              |:|
   |:|              |:|
   |:|______________|:|
   /::::::::::::::::/|
  /::::::::::::::::/ |
  |  TEA_   o o o  | /
  '----------------'/`}</pre><h3>Готовые роутеры<span>↗</span></h3><p>VPN уже установлен. Подключите интернет<br className="desktop-break" /> и управляйте домашней сетью.</p><div className="terminal-direction-link">ВЫБРАТЬ РОУТЕР <span>---&gt;</span></div></Link></div></section>
    <HomePlatforms />
    <section className="terminal-container home-section" aria-labelledby="speed-heading"><div className="terminal-section-head"><div><span className="terminal-kicker">03 / ВАШ ТЕМП</span><h2 id="speed-heading">MAX или ULTRA.<br />В вашем темпе.</h2></div><Link to="/tariffs" className="terminal-text-link">К ПОДПИСКАМ <span>↗</span></Link></div><HomeSubscriptions /></section>
    <section className="terminal-container home-section terminal-app-section" aria-labelledby="app-heading"><div className="terminal-app-copy"><span className="terminal-kicker">04 / ВСЁ ПОД КОНТРОЛЕМ</span><h2 id="app-heading">Ваша сеть.<br />В одном касании.</h2><p>Состояние подключения, выбор страны и управление устройствами — в понятном интерфейсе.</p><Link to="/apps" className="terminal-button terminal-button--secondary">ПРИЛОЖЕНИЯ TEAVPN <span>↗</span></Link><p className="terminal-small-note">Интерактивный макет приложения.<br />Он не меняет VPN-подключение вашего устройства.</p></div><div className="terminal-app-demo"><span className="terminal-app-annotation">[ ПОПРОБУЙТЕ МАКЕТ ]</span><AppTerminalPreview /><span className="terminal-app-cross" aria-hidden="true">+</span></div></section>
    <section className="terminal-container home-section" aria-labelledby="steps-heading"><div className="terminal-section-head"><div><span className="terminal-kicker">05 / НИЧЕГО СЛОЖНОГО</span><h2 id="steps-heading">Три шага до своей сети.</h2></div><p>Настройка, с которой не придётся<br />разбираться в одиночку.</p></div><ol className="terminal-steps">{[['01','Выберите своё','Подписка для личных устройств или готовый роутер для домашней сети.'],['02','Получите доступ','Персональный VPN-профиль или устройство с установленным VPN.'],['03','Подключайтесь','Следуйте инструкции. Если понадобится помощь — мы на связи.']].map(s=><li key={s[0]}><span className="terminal-step-index">[ {s[0]} ]</span><h3>{s[1]}</h3><p>{s[2]}</p></li>)}</ol></section>
    <section className="terminal-container home-section" id="faq" aria-labelledby="faq-heading"><div className="terminal-section-head"><div><span className="terminal-kicker">06 / ВОПРОСЫ И ОТВЕТЫ</span><h2 id="faq-heading">Разберёмся.</h2></div><Link to="/help" className="terminal-text-link">БАЗА ЗНАНИЙ <span>↗</span></Link></div><div className="terminal-faq">{faqs.map(([q,a],i)=><details key={q} data-testid={`home-faq-${i}`}><summary><span><span className="terminal-muted">0{i+1} / </span>{q}</span></summary><p>{a}</p></details>)}</div></section>
    <section className="terminal-container terminal-final-cta"><h2>Ваша сеть.<br /><span>Ваши правила.</span></h2><div className="terminal-actions"><Link to="/tariffs" className="terminal-button">ПОДКЛЮЧИТЬ VPN <span>↗</span></Link><Link to="/routers" className="terminal-button terminal-button--secondary">ВЫБРАТЬ РОУТЕР <span>↗</span></Link></div><pre aria-hidden="true">{'    )  )\n   (  (\n  .------.\n  |      |===.\n  | TEA_ |   |\n  |      |===\n  \'------\'\n  ----------'}</pre></section>
  </>;
}
