import { useEffect, useState } from 'react';
import { useLocation } from "react-router-dom";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { Smartphone, Laptop, Monitor, Tv, Router, ArrowDownToLine, ArrowUpRight } from 'lucide-react';
import { Seo } from '@/components/common/Seo';
import { DeviceConstellation } from '@/components/home/DeviceConstellation';
import releases from '@/config/app-releases.json';
import '@/styles/apps.css';

type Group = 'all' | 'mobile' | 'desktop' | 'home';
type Artifact = keyof typeof releases.artifacts;
type PlatformCard = {
  id: string; name: string; group: Exclude<Group, 'all'>; subtitle: string;
  status: string; mode: 'beta' | 'demo' | 'soon' | 'router';
  description: string; guide: string; guideLabel?: string; note?: string;
  downloads?: { key: Artifact; label: string; detail?: string }[];
};
const groups: { id: Group; label: string }[] = [
  { id: 'all', label: 'Все устройства' }, { id: 'mobile', label: 'Телефоны' },
  { id: 'desktop', label: 'Компьютеры' }, { id: 'home', label: 'Телевизоры' },
];
const platforms: PlatformCard[] = [
  { id: 'android', name: 'Android', group: 'mobile', subtitle: 'Смартфоны и планшеты · Android 8+',
    status: 'Подписанная бета', mode: 'beta', description: 'VPN на телефоне, вход через Telegram или email и управление вашим TeaVPN-роутером.',
    downloads: [{ key: 'android', label: 'APK · Android 8+' }], guide: '/connect/android',
    note: 'Подписанный APK с официального сайта. Установите как новое приложение и войдите в свой аккаунт. Предыдущая demo-версия останется отдельно.' },
  { id: 'ios', name: 'iPhone и iPad', group: 'mobile', subtitle: 'iOS / iPadOS',
    status: 'Приложение готовится', mode: 'soon', description: 'Наша версия для iPhone в разработке. Уже сейчас подписку можно подключить через совместимое приложение.',
    guide: '/connect/ios', guideLabel: 'ПОДКЛЮЧИТЬ НА iPHONE', note: 'TeaVPN пока не опубликован в App Store или TestFlight.' },
  { id: 'windows', name: 'Windows', group: 'desktop', subtitle: 'Компьютеры · x64',
    status: 'Демоверсия', mode: 'demo', description: 'Познакомьтесь с интерфейсом TeaVPN на компьютере. Демоверсия пока не создаёт VPN-подключение.',
    downloads: [{ key: 'windows', label: 'ZIP · Windows x64' }], guide: '/connect/windows',
    note: 'Распакуйте всю папку и откройте TEA VPN.exe. Релизной подписи пока нет.' },
  { id: 'macos', name: 'macOS', group: 'desktop', subtitle: 'MacBook, iMac, Mac mini · macOS 13+',
    status: 'Демоверсия', mode: 'demo', description: 'Наш интерфейс для Mac в двух версиях. Для действующего VPN используйте совместимый клиент из инструкции.',
    downloads: [{ key: 'macArm', label: 'Apple Silicon', detail: 'M1 и новее' }, { key: 'macIntel', label: 'Intel', detail: 'Процессор Intel' }],
    guide: '/connect/macos', note: 'Распакуйте .app и перенесите в «Программы». Демоверсия без VPN-туннеля и нотарификации Apple.' },
  { id: 'linux', name: 'Linux', group: 'desktop', subtitle: 'Настольные системы · x64',
    status: 'Демоверсия', mode: 'demo', description: 'Интерфейс TeaVPN для вашего рабочего окружения. Системный VPN в этой сборке ещё не подключён.',
    downloads: [{ key: 'linux', label: 'TAR.GZ · Linux x64' }], guide: '/help/setup-hiddify',
    note: 'Распакуйте архив и запустите tea-vpn. install-linux.sh добавит приложение в меню.' },
  { id: 'android-tv', name: 'Android TV', group: 'home', subtitle: 'Google TV, приставки и Android-проекторы',
    status: 'Демоверсия', mode: 'demo', description: 'Крупный интерфейс и управление с пульта. Для VPN на телевизоре сейчас подключитесь через TeaVPN-роутер.',
    downloads: [{ key: 'androidTv', label: 'APK · Android TV 8+' }], guide: '/connect/router', guideLabel: 'VPN ЧЕРЕЗ РОУТЕР',
    note: 'Демонстрационный APK без VPN-туннеля. Нужна возможность устанавливать APK на вашем устройстве.' },
  { id: 'apple-tv', name: 'Apple TV', group: 'home', subtitle: 'Большой экран · tvOS',
    status: 'Через роутер', mode: 'router', description: 'Подключите Apple TV к сети TeaVPN-роутера. Отдельное приложение на телевизоре для этого не требуется.',
    guide: '/connect/router', guideLabel: 'ПОДКЛЮЧИТЬ APPLE TV', note: 'Собственная версия для tvOS готовится. Установочной сборки пока нет.' },
  { id: 'smart-tv', name: 'Samsung и LG', group: 'home', subtitle: 'Tizen / webOS',
    status: 'Через роутер', mode: 'router', description: 'VPN для телевизора — через домашнюю сеть. Для LG также доступен демонстрационный интерфейс TeaVPN.',
    downloads: [{ key: 'webos', label: 'IPK · демо для LG webOS' }], guide: '/connect/router', guideLabel: 'VPN ЧЕРЕЗ РОУТЕР',
    note: 'LG: только для Developer Mode, целевая webOS 6+, без VPN-туннеля. Установочной версии для Samsung пока нет.' },
];

function PlatformDownload({ platform }: { platform: PlatformCard }) {
  const [selected, setSelected] = useState<Artifact | undefined>(platform.downloads?.[0].key);
  const release = selected ? releases.artifacts[selected] : null;
  const Icon = platform.group === 'mobile' ? Smartphone : platform.group === 'desktop' ? Laptop : Tv;
  return <article id={platform.id} className="app-platform" data-testid={'app-platform-' + platform.id}>
    <div className="app-platform-top"><Icon size={25} strokeWidth={1.2} aria-hidden="true" /><span className={'app-status app-status--' + platform.mode}>[ {platform.status} ]</span></div>
    <h3>{platform.name}</h3><p className="app-platform-subtitle">{platform.subtitle}</p>
    <p className="app-platform-description">{platform.description}</p>
    <div className="app-platform-actions">
      {release && selected && <>
        {platform.downloads && platform.downloads.length > 1
          ? <fieldset className="app-build-picker" aria-describedby="mac-build-help">
            <legend>Процессор Mac</legend>
            <div className="app-build-options">{platform.downloads.map(item => <label className="app-build-option" key={item.key}>
              <input type="radio" name="mac-processor" value={item.key} checked={selected === item.key} onChange={() => setSelected(item.key)} aria-label={item.label} />
              <span className="app-build-tile"><span className="app-build-name">{item.label}<span className="app-build-indicator" aria-hidden="true" /></span><span className="app-build-detail">{item.detail}</span></span>
            </label>)}</div>
            <p id="mac-build-help">Посмотреть: меню Apple → Об этом Mac</p>
          </fieldset>
          : <p className="app-build-format">{platform.downloads?.[0].label}</p>}
        <a className={'terminal-button ' + (platform.id === 'android' ? '' : 'terminal-button--secondary')} href={releases.baseUrl + release.file} download={release.file} data-testid={'download-' + platform.id}>
          {platform.mode === 'demo' || platform.id === 'smart-tv' ? 'СКАЧАТЬ ДЕМО' : 'СКАЧАТЬ APK'} <ArrowDownToLine size={16} aria-hidden="true" />
        </a>
        <p className="app-release-meta"><span>v{release.version}</span><span>{(release.bytes / 1048576).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} МБ</span></p>
      </>}
      <Link className={release ? 'app-guide-link' : 'terminal-button terminal-button--secondary'} to={platform.guide}>{platform.guideLabel || 'КАК ПОДКЛЮЧИТЬ VPN'} <ArrowUpRight size={15} aria-hidden="true" /></Link>
      <p className="app-platform-note">{platform.note}</p>
    </div>
  </article>;
}

export default function AppsPage() {
  const [group, setGroup] = useState<Group>('all');
  const location = useLocation();
  useEffect(() => {
    if (location.hash) setGroup('all');
  }, [location.hash]);
  useEffect(() => {
    if (group !== 'all' || !location.hash) return;
    const target = platforms.find(p => '#' + p.id === location.hash);
    if (!target) return;
    const frame = requestAnimationFrame(() => document.getElementById(target.id)?.scrollIntoView({ block: 'start' }));
    return () => cancelAnimationFrame(frame);
  }, [group, location.hash]);
  const visible = platforms.filter(p => group === 'all' || p.group === group);
  return <>
    <Seo path="/apps" title="Приложения для ваших устройств" description="Скачайте приложения TeaVPN для Android, Windows, macOS, Linux и Android TV. Актуальные сборки, статусы версий и подключение iPhone, телевизоров и роутеров." />
    <div className="terminal-container apps-page">
      <section className="apps-hero" aria-labelledby="apps-title">
        <div><p className="terminal-kicker">VPN TEA / ПРИЛОЖЕНИЯ</p><h1 id="apps-title">Ваше устройство.<br /><span>Ваш TeaVPN.</span></h1>
          <p className="apps-intro">От телефона до домашней сети.<br />Выберите свою платформу — мы покажем доступную версию и способ подключения.</p>
          <a href="#catalog" className="terminal-button">ВЫБРАТЬ УСТРОЙСТВО <ArrowDownToLine size={16} aria-hidden="true" /></a>
        </div><div className="apps-hero-art"><DeviceConstellation /><span>PHONE · DESKTOP · TV · ROUTER</span></div>
      </section>
      <section id="catalog" className="apps-catalog" aria-labelledby="catalog-title">
        <div className="apps-catalog-heading"><div><span className="terminal-kicker">01 / ВЫБЕРИТЕ ПЛАТФОРМУ</span><h2 id="catalog-title">Своё — для каждого.</h2></div><p>Актуальные сборки и инструкции.<br />Статус каждой версии — прямо в карточке.</p></div>
        <div className="apps-filters" role="group" aria-label="Тип устройства">{groups.map(item =>
          <button key={item.id} type="button" aria-pressed={group === item.id} onClick={() => setGroup(item.id)} data-testid={'apps-filter-' + item.id}>{item.label}<span>{item.id === 'all' ? platforms.length : platforms.filter(p => p.group === item.id).length}</span></button>
        )}</div>
        <p className="sr-only" role="status" aria-live="polite">Показано платформ: {visible.length}</p>
        <div className="apps-grid">{visible.map(platform => <PlatformDownload key={platform.id} platform={platform} />)}</div>
        <div className="apps-release-footer"><span>Каталог обновлён {releases.updated.split('-').reverse().join('.')}</span><div><a href={releases.baseUrl + 'README.txt'} target="_blank" rel="noreferrer">О версиях ↗</a><a href={releases.baseUrl + 'SHA256SUMS'} target="_blank" rel="noreferrer">Контрольные суммы ↗</a></div></div>
      </section>
      <section className="apps-router-callout" aria-labelledby="apps-router-title">
        <div className="apps-router-symbol" aria-hidden="true"><Router size={50} strokeWidth={1} /><span>[ WHOLE HOME ]</span></div>
        <div><span className="terminal-kicker">02 / ГОТОВЫЙ РОУТЕР С VPN</span><h2 id="apps-router-title">Подключите целую сеть.</h2><p>TeaVPN-роутер приезжает к вам уже перепрошитым. Подключите его к интернету — и пользуйтесь VPN на телевизоре, игровой консоли и других устройствах через Wi-Fi или кабель.</p></div>
        <Link to="/routers" className="terminal-button terminal-button--secondary">ВЫБРАТЬ РОУТЕР <ArrowUpRight size={16} aria-hidden="true" /></Link>
      </section>
      <section className="apps-help" aria-labelledby="apps-help-title"><Monitor size={21} strokeWidth={1.3} aria-hidden="true" /><div><h2 id="apps-help-title">Уже есть подписка?</h2><p>Аккаунт и доступ сохраняются. Выберите инструкцию для нового устройства.</p></div><Link to="/connect" className="app-guide-link">К ПОДКЛЮЧЕНИЮ <ArrowUpRight size={16} aria-hidden="true" /></Link></section>
    </div>
  </>;
}
