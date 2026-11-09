import { Link } from 'react-router-dom';
import { DeviceConstellation } from './DeviceConstellation';
import '@/styles/apps.css';

const platforms = [['android', 'Android'], ['ios', 'iPhone / iPad'], ['windows', 'Windows'], ['macos', 'macOS'], ['linux', 'Linux'], ['android-tv', 'Телевизоры']];

export function HomePlatforms() {
  return <section className="terminal-container home-section home-platforms" aria-labelledby="platforms-heading">
    <div className="home-platforms-main">
      <div><span className="terminal-kicker">02 / МУЛЬТИПЛАТФОРМА</span>
        <h2 id="platforms-heading">Один VPN.<br /><span>Почти любое<br />устройство.</span></h2>
        <p>В кармане, на рабочем столе и на большом экране. Подключайте отдельные устройства или всю домашнюю сеть через TeaVPN-роутер.</p>
        <Link to="/apps" className="terminal-button" data-testid="home-apps-cta">ВЫБРАТЬ ПРИЛОЖЕНИЕ <span aria-hidden="true">↗</span></Link>
      </div>
      <div className="home-platforms-art"><span className="terminal-kicker">[ ВАША СЕТЬ БЕЗ ГРАНИЦ ]</span><DeviceConstellation /></div>
    </div>
    <div className="home-platforms-list" aria-label="Платформы">{platforms.map(([id, label]) =>
      <Link key={id} to={'/apps#' + id}><span>{label}</span><span aria-hidden="true">↗</span></Link>
    )}</div>
    <p className="home-platforms-note">Приложения TeaVPN, совместимые клиенты и подключение через роутер. Способ установки зависит от устройства.</p>
  </section>;
}
