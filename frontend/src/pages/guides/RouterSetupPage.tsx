import { AccountLink as Link } from "@/lib/accountNavigation";
import { Seo } from '@/components/common/Seo';
import { SUPPORT_TELEGRAM_URL } from '@/config/brand';
import '@/styles/guides.css';
const steps=[
  ['Подключите питание','Подключите комплектный блок питания и дождитесь загрузки роутера.'],
  ['Подключите интернет','Соедините входящий интернет-кабель с интернет-портом роутера. Если провайдер использует специальные параметры подключения, они понадобятся в веб-панели.'],
  ['Подключитесь к своей сети','Выберите Wi-Fi нового роутера. Имя сети и пароль смотрите в индивидуальной карточке, полученной вместе с устройством.'],
  ['Откройте веб-панель','Адрес локальной панели указан в вашей карточке устройства. Откройте его, оставаясь подключённым к сети роутера.'],
  ['Войдите в панель','Используйте индивидуальные данные доступа. Если роутер ещё не связан с вашим аккаунтом, выполните привязку по инструкции в панели.'],
  ['Проверьте доступ','Убедитесь, что интернет работает и в аккаунте есть действующий VPN-доступ. Подписка и срок её действия зависят от условий комплектации.'],
  ['Включите VPN','Выберите доступную страну и включите VPN. Ориентируйтесь на подтверждённое состояние в панели, а не только на положение переключателя.'],
];
export default function RouterSetupPage(){return <div className="terminal-page"><Seo path="/connect/router" title="Первое включение роутера" description="Подключение готового TeaVPN Router: питание, интернет, Wi-Fi, локальная панель и активация VPN-доступа."/><Link to="/connect" className="terminal-link">← Все инструкции</Link><span className="terminal-kicker guide-overline">ROUTER_FIRST_START_</span><h1 className="terminal-title">Подключить.<br /><span className="terminal-green">Войти. Готово.</span></h1><p className="terminal-muted guide-lead">Инструкция для роутера с установленным TeaVPN. Ваши адреса, пароли и имя Wi-Fi передаются индивидуально.</p><ol className="guide-long-steps">{steps.map(([title,text],i)=><li key={title}><span>0{i+1}</span><div><h2>{title}</h2><p>{text}</p></div><span aria-hidden="true">[ + ]</span></li>)}</ol><div className="terminal-notice">Нет карточки или данные не подходят? Обратитесь в поддержку и назовите номер устройства. Пароль панели, SSH-ключи и токены в чат отправлять не нужно.</div><div className="terminal-actions guide-overline"><Link to="/dashboard/routers" className="terminal-button">МОИ РОУТЕРЫ ↗</Link><a href={SUPPORT_TELEGRAM_URL} className="terminal-button terminal-button--secondary" target="_blank" rel="noreferrer">ПОЛУЧИТЬ ПОМОЩЬ ↗</a></div></div>;}
