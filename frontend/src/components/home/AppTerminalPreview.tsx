import { useEffect, useState, type CSSProperties } from 'react';

type ConnectionState = 'disconnected' | 'connecting' | 'connected' | 'disconnecting';

const connectionLabels: Record<ConnectionState, string> = {
  disconnected: 'Отключено',
  connecting: 'Подключение...',
  connected: 'Подключено',
  disconnecting: 'Отключение...',
};

const ringGlyphs = ['|', '/', '-', '+', '-', '\\', '|', '/', '-', '+', '-', '\\'];

export function AppTerminalPreview() {
  const [connection, setConnection] = useState<ConnectionState>('disconnected');
  const [country, setCountry] = useState('Нидерланды');
  const [settings, setSettings] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  );
  const busy = connection === 'connecting' || connection === 'disconnecting';
  const connected = connection === 'connected' || connection === 'disconnecting';

  useEffect(() => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);

  useEffect(() => {
    if (connection !== 'connecting' && connection !== 'disconnecting') return;
    const next = connection === 'connecting' ? 'connected' : 'disconnected';
    const duration = reducedMotion ? 180 : connection === 'connecting' ? 900 : 600;
    const timer = window.setTimeout(() => setConnection(next), duration);
    return () => window.clearTimeout(timer);
  }, [connection, reducedMotion]);

  return <div
    className={`terminal-phone is-${connection}`}
    data-testid="app-preview"
    data-connection-state={connection}
    data-reduced-motion={reducedMotion}
  >
    <div className="terminal-phone-top"><span>9:41</span><span aria-hidden="true">▂▄▆  ▰</span></div>
    <div className="terminal-phone-brand">
      <span>VPN <b>TEA_</b></span>
      <button type="button" aria-label="Настройки макета" aria-pressed={settings} aria-controls="app-preview-settings" onClick={() => setSettings(value => !value)}>[ : ]</button>
    </div>
    <div className="terminal-phone-label">ИНТЕРАКТИВНЫЙ МАКЕТ</div>
    <div className="terminal-phone-status" role="status" aria-live="polite" aria-atomic="true">
      <span aria-hidden="true">&gt; </span><span>{connectionLabels[connection]}</span><i aria-hidden="true" />
    </div>
    <button
      type="button"
      className={`terminal-power is-${connection}`}
      onClick={() => setConnection(connected ? 'disconnecting' : 'connecting')}
      disabled={busy}
      aria-busy={busy}
      aria-pressed={connected}
      aria-describedby="app-preview-disclaimer"
      data-testid="app-preview-connect"
      aria-label={busy ? `${connectionLabels[connection]} в макете` : connected ? 'Отключить VPN в макете' : 'Включить VPN в макете'}
    >
      <span className="terminal-power-ring" aria-hidden="true">
        {ringGlyphs.map((glyph, index) => <i key={index} style={{ '--ring-index': index } as CSSProperties}>{glyph}</i>)}
      </span>
      <span className="terminal-power-symbol" aria-hidden="true">[ I/O ]</span>
      <small>{busy ? connectionLabels[connection] : connected ? 'ОТКЛЮЧИТЬ' : 'ПОДКЛЮЧИТЬ'}</small>
    </button>
    <p className="terminal-phone-hint" id="app-preview-disclaimer">Макет не управляет VPN вашего устройства.</p>
    <div className="terminal-phone-field">
      <label htmlFor="preview-country">ВЫБРАННАЯ СТРАНА</label>
      <select id="preview-country" value={country} onChange={event => setCountry(event.target.value)}>
        <option>Нидерланды</option><option>Германия</option>
      </select>
    </div>
    <div className="terminal-phone-metrics"><div><small>ПОДПИСКА</small><strong>MAX</strong></div><div><small>УСТРОЙСТВА</small><strong>01 / 03</strong></div></div>
    {settings && <div id="app-preview-settings" className="terminal-phone-settings" role="status">[ НАСТРОЙКИ МАКЕТА ]<br />Страна: {country}<br />Системный VPN на этом сайте не включается.</div>}
    <div className="terminal-phone-bottom"><span className="terminal-green">[ СЕТЬ ]</span><span>АККАУНТ</span><span>ПОМОЩЬ</span></div>
  </div>;
}
