import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError, type RouterUpdates, type UpdatePolicy } from './api';
import './updates.css';

type Action = <T>(action: () => Promise<T>, success: (value: T) => void, message?: string) => Promise<boolean>;
interface Props { disabled: boolean; action: Action; onError: (cause: unknown) => void }
const stateLabels = { idle: 'Ожидаем новую версию', downloading: 'Скачивается обновление', verified: 'Пакет проверен', installing: 'Устанавливается обновление', awaiting_health: 'Проверяем работу после установки', healthy: 'Обновление установлено', rolled_back: 'Возвращена предыдущая версия', failed: 'Обновление не установлено', deferred: 'Обновление отложено' };
const initial: UpdatePolicy = { mode: 'automatic', channel: 'stable', window_start: 3, window_end: 5 };
const hour = (value: number) => `${String(value).padStart(2, '0')}:00`;

export default function UpdateSettings({ disabled, action, onError }: Props) {
  const [data, setData] = useState<RouterUpdates | null>(null), [draft, setDraft] = useState<UpdatePolicy>(initial);
  const [loading, setLoading] = useState(true), [saving, setSaving] = useState(false), [installing, setInstalling] = useState(false), [error, setError] = useState(''), [unsupported, setUnsupported] = useState(false);
  const [installNotice, setInstallNotice] = useState(''), [acceptedRelease, setAcceptedRelease] = useState('');
  const alive = useRef(true), reading = useRef(false), dirty = useRef(false), generation = useRef(0);
  const handlers = useRef({ action, onError, disabled, saving }); handlers.current = { action, onError, disabled, saving: saving || installing };
  const load = useCallback(async () => {
    if (reading.current || handlers.current.saving) return;
    reading.current = true; const current = generation.current;
    try {
      const result = await api.updates();
      if (!alive.current || current !== generation.current) return;
      setData(result); setError(''); setUnsupported(false);
      if (!dirty.current) setDraft(result.policy);
    } catch (cause) {
      if (!alive.current || current !== generation.current) return;
      setUnsupported(cause instanceof ApiError && cause.status === 404);
      setError(cause instanceof ApiError && cause.status === 404 ? 'Для управления обновлениями нужна первая установка модуля TeaVPN. Остальные настройки доступны.' : cause instanceof Error ? cause.message : 'Не удалось получить состояние обновлений.');
      if (cause instanceof ApiError && cause.status === 401) handlers.current.onError(cause);
    } finally { reading.current = false; if (alive.current) setLoading(false); }
  }, []);
  useEffect(() => {
    alive.current = true; void load();
    const timer = window.setInterval(() => { if (document.visibilityState === 'visible' && !handlers.current.disabled) void load(); }, 30_000);
    return () => { alive.current = false; generation.current++; clearInterval(timer); };
  }, [load]);
  function edit(patch: Partial<UpdatePolicy>) { dirty.current = true; setDraft(current => ({ ...current, ...patch })); }
  async function submit(event: FormEvent) {
    event.preventDefault(); if (!data || disabled || saving || installing) return;
    generation.current++; setSaving(true); setError('');
    try {
      await handlers.current.action(async () => {
        try { return await api.updateUpdates(draft); }
        catch (cause) { if (alive.current) setError(cause instanceof Error ? cause.message : 'Не удалось сохранить настройки обновлений.'); throw cause; }
      }, result => {
        if (!alive.current) return;
        dirty.current = false; setData(result); setDraft(result.policy);
      }, 'Настройки обновлений сохранены.');
    } finally { if (alive.current) setSaving(false); }
  }
  async function install() {
    if (!data?.offer || disabled || saving || installing || !data.enrolled || !data.updaterAvailable || data.offer.channel !== data.policy.channel) return;
    const release = data.offer.release_id;
    generation.current++; setInstalling(true); setError(''); setInstallNotice('');
    try {
      await handlers.current.action(async () => {
        try { return await api.installUpdate(release); }
        catch (cause) { if (alive.current) setError(cause instanceof Error ? cause.message : 'Не удалось запустить обновление.'); throw cause; }
      }, result => {
        if (!alive.current) return;
        if (result.scheduled) {
          setAcceptedRelease(release);
          setInstallNotice('Установка запущена. Соединение может ненадолго прерваться. Результат появится после проверки роутера.');
        } else {
          const messages: Record<string, string> = { already_running: 'Установка уже выполняется. Повторный запуск не нужен.', already_installed: 'Этот пакет уже установлен.', quarantined: 'Эта версия была отклонена после ошибки. Дождитесь нового пакета.', retry_scheduled: 'Повторная попытка уже запланирована. Состояние обновится автоматически.' };
          setInstallNotice(messages[result.reason || ''] || 'Установка сейчас не запущена. Проверьте доступный пакет и настройки обновлений.');
        }
      });
    } finally { if (alive.current) setInstalling(false); }
  }
  const blocked = disabled || saving || installing || !data || unsupported;
  return <section className="card update-settings" aria-labelledby="updates-title">
    <div className="card-heading"><h2 id="updates-title">Обновления TeaVPN</h2><span className="tiny-label">OTA</span></div>
    <p>Новые версии приложения приходят с сервера TeaVPN. Настройки Wi-Fi, подключение провайдера и подписка сохраняются.</p>
    {loading && <p className="helper" role="status">Получаем состояние обновлений…</p>}
    {error && <p className={unsupported ? 'helper' : 'field-error'} role={unsupported ? 'status' : 'alert'}>{error}</p>}
    {installNotice && <p className="helper" role="status">{installNotice}</p>}
    {!data && !loading && <button type="button" className="text-button" disabled={disabled || saving} onClick={() => void load()}>Проверить доступность обновлений</button>}
    {data && <>
      <dl><div><dt>Состояние</dt><dd>{!data.updaterAvailable ? 'Нужна первая установка модуля обновлений' : !data.enrolled ? 'Удалённое управление не подключено' : stateLabels[data.status.state || 'idle']}</dd></div>
        {data.status.release_id && <div><dt>Пакет</dt><dd>{data.status.release_id}</dd></div>}
        {data.status.error_code && <div><dt>Код состояния</dt><dd>{data.status.error_code}</dd></div>}
        {data.offer && <div><dt>Доступен пакет</dt><dd>{data.offer.release_id} · {data.offer.channel === 'pilot' ? 'Пилотный' : 'Стабильный'}</dd></div>}
      </dl>
      {data.offer && draft.mode !== 'automatic' && <p className="helper" role="status">Доступно обновление TeaVPN. Автоматическая установка выключена выбранным режимом.</p>}
      {data.offer && data.offer.channel === data.policy.channel && <div className="settings-form"><button type="button" className="button" disabled={blocked || !data.enrolled || !data.updaterAvailable || acceptedRelease === data.offer.release_id} onClick={() => void install()}>{installing ? 'Запускаем установку…' : acceptedRelease === data.offer.release_id ? 'Установка запущена' : 'Установить сейчас'}</button><p className="helper">Установка выбранного пакета начнётся сразу, независимо от режима и часов автообновления.</p></div>}
      <form className="settings-form" onSubmit={submit}>
        <label>Режим обновлений<select aria-label="Режим обновлений" value={draft.mode} disabled={blocked} onChange={event => edit({ mode: event.target.value as UpdatePolicy['mode'] })}><option value="automatic">Устанавливать автоматически</option><option value="notify">Только уведомлять</option><option value="manual">Вручную</option></select></label>
        <label>Канал обновлений<select aria-label="Канал обновлений" value={draft.channel} disabled={blocked} onChange={event => edit({ channel: event.target.value as UpdatePolicy['channel'] })}><option value="stable">Стабильный</option><option value="pilot">Пилотный</option></select></label>
        <label>Начало окна установки<select aria-label="Начало окна установки" value={draft.window_start} disabled={blocked} onChange={event => edit({ window_start: Number(event.target.value) })}>{Array.from({ length: 24 }, (_, value) => <option key={value} value={value}>{hour(value)}</option>)}</select></label>
        <label>Конец окна установки<select aria-label="Конец окна установки" value={draft.window_end} disabled={blocked} onChange={event => edit({ window_end: Number(event.target.value) })}>{Array.from({ length: 24 }, (_, value) => <option key={value} value={value}>{hour(value)}</option>)}</select></label>
        <p className="helper">Время указано по часам роутера. {draft.window_start === draft.window_end ? 'Одинаковые часы разрешают установку в любое время.' : `Автоустановка разрешена с ${hour(draft.window_start)} до ${hour(draft.window_end)}.`} {draft.mode !== 'automatic' && 'Автоматическая установка выключена.'} Во время применения пакета соединение может ненадолго прерваться.</p>
        <button className="button" disabled={blocked}>{saving ? 'Сохраняем…' : 'Сохранить обновления'}</button>
      </form>
    </>}
  </section>;
}
