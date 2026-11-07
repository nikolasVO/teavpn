import { useState } from 'react';

export function AppTerminalPreview() {
  const [connected,setConnected]=useState(false);
  const [country,setCountry]=useState('Нидерланды');
  const [settings,setSettings]=useState(false);
  return <div className="terminal-phone" data-testid="app-preview">
    <div className="terminal-phone-top"><span>9:41</span><span aria-hidden="true">▂▄▆  ▰</span></div>
    <div className="terminal-phone-brand"><span>VPN <b>TEA_</b></span><button type="button" aria-label="Настройки макета" aria-pressed={settings} onClick={()=>setSettings(!settings)}>[ : ]</button></div>
    <div className="terminal-phone-label">ИНТЕРАКТИВНЫЙ МАКЕТ</div>
    <div className="terminal-phone-status"><span>{connected?'> PREVIEW_CONNECTED_':'> READY_TO_CONNECT_'}</span><i /></div>
    <button type="button" className={`terminal-power ${connected?'is-connected':''}`} onClick={()=>setConnected(!connected)} aria-pressed={connected} data-testid="app-preview-connect" aria-label={connected?'Отключить VPN в макете':'Включить VPN в макете'}><span aria-hidden="true">[ I/O ]</span><small>{connected?'ОТКЛЮЧИТЬ':'ПОДКЛЮЧИТЬ'}</small></button>
    <p className="terminal-phone-hint">{connected?'Так выглядит подключение в приложении.':'Одно нажатие. Ваша сеть под контролем.'}</p>
    <div className="terminal-phone-field"><label htmlFor="preview-country">ВЫБРАННАЯ СТРАНА</label><select id="preview-country" value={country} onChange={e=>setCountry(e.target.value)}><option>Нидерланды</option><option>Германия</option></select></div>
    <div className="terminal-phone-metrics"><div><small>ПОДПИСКА</small><strong>MAX</strong></div><div><small>УСТРОЙСТВА</small><strong>01 / 03</strong></div></div>
    {settings&&<div className="terminal-phone-settings" role="status">[ НАСТРОЙКИ МАКЕТА ]<br />Страна: {country}<br />Системный VPN на этом сайте не включается.</div>}
    <div className="terminal-phone-bottom"><span className="terminal-green">[ СЕТЬ ]</span><span>АККАУНТ</span><span>ПОМОЩЬ</span></div>
  </div>;
}
