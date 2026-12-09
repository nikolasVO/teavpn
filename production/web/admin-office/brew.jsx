import React, { useEffect, useState } from 'react';
import { api, write } from './client.mjs';

const fields = [
  ['daily_tap_limit', 'Тапов в день'], ['seconds_per_tap', 'Секунд за тап'],
  ['balance_limit_seconds', 'Максимальный баланс, сек'], ['retention_days', 'Срок времени, дней'],
  ['reset_hour_msk', 'Час сброса, МСК'], ['taps_per_second', 'Тапов в секунду'],
  ['active_day_taps', 'Тапов для активного дня'], ['speed_mbps', 'Скорость, Мбит/с'],
  ['daily_traffic_bytes', 'Трафик в сутки, байт'],
];

export default function BrewConsole({ revision, refresh }) {
  const [data, setData] = useState(null), [error, setError] = useState('');
  const [settings, setSettings] = useState(null), [reason, setReason] = useState('');
  const [rules, setRules] = useState({}), [busy, setBusy] = useState(false);
  const [owner, setOwner] = useState(''), [player, setPlayer] = useState(null);
  const [action, setAction] = useState('freeze'), [seconds, setSeconds] = useState(0), [grant, setGrant] = useState('');
  const [contacts, setContacts] = useState({});
  useEffect(() => {
    let active = true;
    api('/brew').then(value => {
      if (!active) return;
      setData(value); setSettings(value.settings);
      setContacts({});
      setRules(Object.fromEntries(['tasks', 'streak_rewards', 'prizes'].map(k => [k, JSON.stringify(value.settings[k], null, 2)])));
      setError('');
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [revision]);
  async function run(operation, reload = true) {
    if (busy) return;
    setBusy(true); setError('');
    try { await operation(); if (reload) refresh(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  const change = (key, value) => setSettings(s => ({ ...s, [key]: value }));
  if (!data || !settings) return <div role="status">{error || 'Загружаем TEA BREW…'}</div>;
  return <section className="brew-console">
    {error && <div className="error" role="alert">{error}</div>}
    <div className="cards">{Object.entries(data.metrics).map(([key, value]) => <div className="card" key={key}><small>{({ daily_players: 'Игроков сегодня', weekly_players: 'Игроков за неделю', monthly_players: 'Игроков за месяц', daily_taps: 'Тапов сегодня', average_taps: 'Тапов на игрока', full_cups: 'Полных кружек', credited_seconds: 'Начислено секунд', used_seconds: 'Использовано секунд', traffic_bytes: 'Трафик, байт', completed_tasks: 'Выполнено заданий', concurrent_connections: 'Активных подключений' })[key] || key}</small><strong>{Number(value).toLocaleString('ru-RU')}</strong></div>)}</div>
    <p>{data.measurement_notes}</p>
    <h2>Настройки игры и бесплатного VPN</h2>
    <form onSubmit={event => { event.preventDefault(); run(async () => {
      const value = { ...settings, ...Object.fromEntries(Object.entries(rules).map(([key, text]) => [key, JSON.parse(text)])) };
      await write('/brew/settings', { settings: value, revision: data.revision, reason }, 'PUT');
    }); }}>
      <div className="form-grid">
        <label><input type="checkbox" checked={settings.enabled} onChange={e => change('enabled', e.target.checked)}/> Заваривание включено</label>
        <label><input type="checkbox" checked={settings.new_connections} onChange={e => change('new_connections', e.target.checked)}/> Разрешить новые бесплатные подключения</label>
        {fields.map(([key, title]) => <label key={key}>{title}<input type="number" required value={settings[key]} onChange={e => change(key, Number(e.target.value))}/></label>)}
        <label>Узлы Кыргызстана (ID через запятую)<input value={settings.node_pool.join(', ')} onChange={e => change('node_pool', e.target.value.split(',').map(s => s.trim()).filter(Boolean))}/></label>
      </div>
      <p>Отключение новых подключений сохраняет балансы и не затрагивает платный VPN. Изменения лимитов проверяются сервером.</p>
      <details><summary>Задания, календарные награды и призы</summary>{Object.entries(rules).map(([key, value]) => <label key={key}>{({ tasks: 'Ежедневные задания', streak_rewards: 'Награды за серии', prizes: 'Призовой фонд (черновик)' })[key]}<textarea rows={12} value={value} onChange={e => setRules(r => ({ ...r, [key]: e.target.value }))} spellCheck="false"/></label>)}</details>
      <h3>TEA LEAGUE — официальные правила</h3>
      <textarea aria-label="Официальные правила" rows={10} value={settings.official_rules} onChange={e => change('official_rules', e.target.value)} placeholder="Условия участия, территории, возраст, критерии рейтинга, доставка и возврат оборудования, срок востребования, спонсор TeaVPN и отсутствие участия Apple"/>
      <label><input type="checkbox" checked={settings.rules_approved} onChange={e => change('rules_approved', e.target.checked)}/> Владелец утвердил полные официальные правила и условия призов</label>
      <label><input type="checkbox" checked={settings.league_enabled} onChange={e => change('league_enabled', e.target.checked)}/> Открыть соревнование и опубликовать утверждённые правила</label>
      <label>Причина изменения<textarea required minLength={3} maxLength={1000} value={reason} onChange={e => setReason(e.target.value)}/></label>
      <button className="button" disabled={busy || reason.trim().length < 3}>Сохранить настройки</button>
    </form>
    <h2>Кыргызстанский пул</h2>
    <div className="table-wrap"><table><thead><tr><th>Узел</th><th>Страна</th><th>Состояние</th><th>Последняя связь</th></tr></thead><tbody>{data.nodes.map(n => <tr key={n._id}><td>{n._id}</td><td>{n.country}</td><td>{n.status}</td><td>{n.last_seen_at || 'Нет данных'}</td></tr>)}</tbody></table></div>
    <h2>Игроки и проверка активности</h2>
    <form className="toolbar" onSubmit={event => { event.preventDefault(); run(async () => setPlayer(await api('/brew/players/' + encodeURIComponent(owner)))); }}>
      <label>ID игрока<input value={owner} onChange={e => setOwner(e.target.value)} required/></label><button className="button" disabled={busy}>Открыть историю</button>
    </form>
    <div className="table-wrap"><table><thead><tr><th>Игрок</th><th>Баланс, сек</th><th>Риск</th><th>Участие</th></tr></thead><tbody>{data.players.map(p => <tr key={p._id}><td><button className="text-link" onClick={() => { setOwner(p._id); run(async () => setPlayer(await api('/brew/players/' + encodeURIComponent(p._id)))); }}>{p.nickname}</button></td><td>{p.balance}</td><td>{p.risk}</td><td>{p.moderation || 'eligible'}</td></tr>)}</tbody></table></div>
    {player && <><h3>{player.profile?.nickname || owner}</h3><div className="form-grid">
      <label>Действие<select value={action} onChange={e => setAction(e.target.value)}>{[['freeze', 'Заморозить участие'], ['restore', 'Восстановить'], ['disqualify', 'Дисквалифицировать'], ['credit', 'Начислить время'], ['reverse', 'Отменить неиспользованное начисление']].map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
      {action === 'credit' && <label>Секунды<input type="number" min="1" max="86400" value={seconds} onChange={e => setSeconds(Number(e.target.value))}/></label>}
      {action === 'reverse' && <label>ID начисления<input value={grant} onChange={e => setGrant(e.target.value)}/></label>}
      <button className="button" disabled={busy || reason.trim().length < 3} onClick={() => run(() => write('/brew/players/' + encodeURIComponent(owner), { action, seconds, grant_id: grant || null, reason }))}>Применить с указанной причиной</button>
    </div><details><summary>Журнал начислений и сигналов риска</summary><pre>{JSON.stringify({ ledger: player.ledger, risk_events: player.risk_events }, null, 2)}</pre></details></>}
    <h2>Сезоны</h2>
    {data.seasons.map(season => <div className="card" key={season._id}><h3>{season._id} · {season.status}</h3><p>Проверка формирует предварительный список и сигналы риска. Утверждение фиксирует победителей и создаёт заявки на выдачу.</p>
      <button className="button" disabled={busy || reason.trim().length < 3 || season.status === 'approved'} onClick={() => run(() => write('/brew/seasons/' + season._id, { action: 'review', reason }))}>Проверить результаты</button>
      <button className="button" disabled={busy || reason.trim().length < 3 || season.status !== 'review'} onClick={() => run(() => write('/brew/seasons/' + season._id, { action: 'approve', reason }))}>Утвердить результаты</button>
      <details><summary>Участники и сигналы проверки</summary><pre>{JSON.stringify({ participants: season.provisional, risks: season.risks, winners: season.winners }, null, 2)}</pre></details>
    </div>)}
    <h2>Заявки на призы</h2>
    {data.claims.length ? data.claims.map(claim => <PrizeClaim key={claim._id} claim={claim} busy={busy} reason={reason} contact={contacts[claim._id]}
      run={run} onContact={value => setContacts(previous => ({ ...previous, [claim._id]: value }))}/>) : <p>Утверждённых заявок пока нет.</p>}
  </section>;
}

const claimTransitions = {
  claimed: [['verified', 'Контакт проверен'], ['rejected', 'Отклонить заявку']],
  verified: [['shipping', 'Передано в доставку'], ['subscription_activated', 'Подписка активирована'], ['rejected', 'Отклонить заявку']],
  shipping: [['delivered', 'Доставлено']], delivered: [['returned', 'Возвращено']],
};

function PrizeClaim({ claim, busy, reason, contact, run, onContact }) {
  const [entitlement, setEntitlement] = useState(''), [tracking, setTracking] = useState('');
  const subscription = claim.prize.product === 'SUBSCRIPTION';
  const choices = (claimTransitions[claim.status] || []).filter(([status]) => (!subscription || status !== 'shipping') && (status !== 'subscription_activated' || !claim.subscription_activated_at));
  if (!subscription && ['shipping', 'delivered'].includes(claim.status) && !claim.subscription_activated_at) choices.push(['subscription_activated', 'Подписка активирована']);
  const canReassign = claim.status === 'rejected' || (claim.status === 'awaiting_claim' && Date.parse(claim.expires_at) <= Date.now());
  const disabled = busy || reason.trim().length < 3;
  return <div className="card"><strong>{claim.season} · место {claim.place}</strong><p>{claim.prize.title} · {claim.status}</p><small>{claim.owner}</small>
    {claim.expires_at && <p>Востребовать до: {new Date(claim.expires_at).toLocaleString('ru-RU')}</p>}
    {['claimed', 'verified', 'shipping', 'delivered', 'returned'].includes(claim.status) && <>
      <button className="button" disabled={busy} onClick={() => run(async () => onContact((await api('/brew/prizes/' + encodeURIComponent(claim._id) + '/contact')).contact), false)}>Показать контакт (с записью в аудит)</button>
      {contact && <p style={{ whiteSpace: 'pre-wrap' }}>{contact}</p>}
    </>}
    {claim.subscription_activated_at && <p>Подписка подтверждена: {claim.entitlement_id}</p>}
    {choices.some(([status]) => status === 'subscription_activated') && <>
      <label>ID выданной подписки<input value={entitlement} onChange={event => setEntitlement(event.target.value)} maxLength={100}/></label>
      <p>Сначала выдайте положенную подписку в разделе подписок. Здесь проверяется существующий доступ получателя.</p>
    </>}
    {choices.some(([status]) => status === 'shipping') && <label>Номер отправления<input value={tracking} onChange={event => setTracking(event.target.value)} maxLength={200}/></label>}
    {choices.map(([status, title]) => <button key={status} className="button" disabled={disabled || (status === 'subscription_activated' && !entitlement.trim())}
      onClick={() => run(() => write('/brew/prizes/' + encodeURIComponent(claim._id), { status, reason, entitlement_id: entitlement.trim() || null, tracking: tracking.trim() || null }))}>{title}</button>)}
    {canReassign && <button className="button" disabled={disabled} onClick={() => run(() => write('/brew/seasons/' + claim.season, { action: 'reassign', place: claim.place, reason }))}>Передать следующему подходящему участнику</button>}
    {(choices.length > 0 || canReassign) && <p>Для действия используется причина, указанная выше.</p>}
  </div>;
}
