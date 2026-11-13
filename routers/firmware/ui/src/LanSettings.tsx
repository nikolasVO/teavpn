import { useEffect, useState } from 'react';
import { api, type LanState } from './api';

export default function LanSettings({ disabled }: { disabled: boolean }) {
  const [state, setState] = useState<LanState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  useEffect(() => {
    let live = true;
    api.lan().then(value => live && setState(value)).catch(() => live && setError('Не удалось получить режим LAN. Обновите состояние.'));
    return () => { live = false; };
  }, []);
  async function change(vpn: boolean) {
    if (busy || disabled) return;
    setBusy(true); setError(''); setMessage('');
    try {
      const observed = await api.updateLan(vpn);
      setState(observed);
      if (observed.networks.lan_vpn !== vpn) throw new Error('Режим LAN не подтверждён. Обновите состояние.');
      setMessage('Режим LAN сохранён. Переподключите проводные устройства.');
    } catch (error) { setState(null); setError(error instanceof Error ? error.message : 'Результат неизвестен. Обновите состояние.'); }
    finally { setBusy(false); }
  }
  return <section className="card">
    <div className="card-heading"><h2>Проводные LAN-порты</h2></div>
    <p>Выберите подключение всех проводных устройств. Сети tea_5 и tea_2.4 продолжат работать без VPN.</p>
    <label className="settings-form">Маршрут LAN<select aria-label="Маршрут LAN" disabled={disabled || busy || state?.networks.lan_vpn == null}
      value={state?.networks.lan_vpn == null ? '' : state.networks.lan_vpn ? 'vpn' : 'direct'} onChange={event => void change(event.target.value === 'vpn')}>
      <option value="" disabled>Нет данных</option><option value="direct">Напрямую, без VPN</option><option value="vpn">Через VPN</option>
    </select></label>
    <p className="helper">После переключения переподключите проводные устройства для получения нового IP. В режиме VPN доступ зависит от VPN роутера и подписки.</p>
    {state?.networks.lan_vpn == null && <p className="helper">Для переключения нужны три настроенные сети и поддерживаемая конфигурация LAN-портов.</p>}
    {error && <p role="alert" className="field-error">{error}</p>}
    {message && <p role="status">{message}</p>}
    <button className="button outline" disabled={busy || disabled} onClick={async () => {
      setBusy(true); try { setState(await api.lan()); setError(''); } catch { setError('Не удалось получить режим LAN'); } finally { setBusy(false); }
    }}>Обновить режим LAN</button>
  </section>;
}
