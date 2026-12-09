import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { LayoutDashboard, Users, KeyRound, Wallet, ShoppingCart, Router, Boxes, MessageSquare,
  ScrollText, Tags, Handshake, ChartColumn, Bell, Settings, ShieldCheck, Search, Plus, RefreshCw,
  LogOut, ArrowLeft, X, Download, ChevronRight, Activity, Menu } from 'lucide-react';
import { api, write, login, getToken, setToken, query, money, date, bytes, label } from './client.mjs';
import { download } from './client.mjs';
import BrewConsole from './brew.jsx';

const Context = createContext(null);
const useOffice = () => useContext(Context);
const can = (me, permission) => me?.permissions.includes('*') || me?.permissions.includes(permission);
const go = path => { location.hash = path; };
const encoded = encodeURIComponent;
const options = values => values.map(value => ({ value, label: label(value) }));
const Reason = { name: 'reason', label: 'Причина изменения', type: 'textarea', required: true, minLength: 3, maxLength: 1000 };
const CustomerField = { name: 'user_id', label: 'Клиент', type: 'customer', required: true };
const IdField = { name: 'id', label: 'ID', required: true };
const DaysField = { name: 'days', label: 'Количество дней', type: 'number', min: 1, max: 730, required: true };
const DevicesField = { name: 'devices', label: 'Количество устройств', type: 'number', min: 1, max: 10 };
const TrafficField = { name: 'traffic_limit_gb', label: 'Лимит трафика, ГБ', type: 'number', min: 1, max: 100000 };
const CurrencyField = { name: 'currency', label: 'Валюта', type: 'select', options: options(['RUB', 'USD', 'KZT', 'XTR']), required: true };
const RoleField = { name: 'role', label: 'Роль', type: 'select', options: options(['superadmin', 'support', 'sales', 'finance', 'viewer']), required: true };

function useLoad(path, poll = false) {
  const { revision } = useOffice();
  const [state, setState] = useState({ data: null, error: '', loading: !!path });
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let live = true, sequence = 0;
    if (!path) { setState({ data: null, error: '', loading: false }); return; }
    setState({ data: null, error: '', loading: true });
    async function load() {
      const current = ++sequence;
      try {
        const data = await api(path);
        if (live && sequence === current) setState({ data, error: '', loading: false });
      } catch (error) {
        if (live && sequence === current) setState(s => ({ ...s, error: error.message, loading: false }));
      }
    }
    load();
    const timer = poll ? setInterval(load, 20000) : null;
    return () => { live = false; if (timer) clearInterval(timer); };
  }, [path, revision, reload, poll]);
  return { ...state, reload: () => setReload(r => r + 1) };
}

function State({ value, children }) {
  return <span className={'badge state-' + value}>{children || label(value)}</span>;
}
function Empty({ children = 'Записей пока нет' }) { return <div className="empty">{children}</div>; }
function ErrorBox({ children }) { return children ? <div className="error" role="alert">{children}</div> : null; }
function Load({ state, children }) {
  return <><ErrorBox>{state.error}</ErrorBox>{state.loading && !state.data ? <div className="loading" role="status">Загружаем данные…</div> : state.data ? children(state.data) : null}</>;
}
function Button({ children, kind = '', ...props }) { return <button className={'button ' + kind} {...props}>{children}</button>; }
function Table({ columns, rows, empty, selection, setSelection }) {
  if (!rows?.length) return <Empty>{empty}</Empty>;
  return <div className="table-wrap"><table className={columns.length > 3 ? 'wide-table' : undefined}><thead><tr>{selection && <th><span className="sr-only">Выбрать</span></th>}{columns.map(c => <th key={c.title}>{c.title}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={row.id || row._id || row.code || index}>
      {selection && <td><input type="checkbox" aria-label={'Выбрать ' + (row.name || row.id)} checked={selection.includes(row.id)}
        onChange={e => setSelection(e.target.checked ? [...selection, row.id] : selection.filter(id => id !== row.id))}/></td>}
      {columns.map(c => <td key={c.title}>{c.render ? c.render(row) : row[c.key] ?? '—'}</td>)}</tr>)}</tbody></table></div>;
}
function Pager({ data, setOffset }) {
  if (!data || data.total <= data.limit) return null;
  return <div className="pager"><span>{data.offset + 1}–{Math.min(data.offset + data.limit, data.total)} из {data.total}</span>
    <Button disabled={!data.offset} onClick={() => setOffset(Math.max(0, data.offset - data.limit))}>Назад</Button>
    <Button disabled={data.offset + data.limit >= data.total} onClick={() => setOffset(data.offset + data.limit)}>Далее</Button></div>;
}
function Toolbar({ search, setSearch, children }) {
  return <div className="toolbar">{setSearch && <label className="search"><Search size={17}/><input aria-label="Поиск" placeholder="Поиск…" value={search} onChange={e => setSearch(e.target.value)}/></label>}{children}</div>;
}
function useFilter() {
  const [search, setSearchValue] = useState(''), [offset, setOffset] = useState(0), [status, setStatusValue] = useState('');
  const setSearch = value => { setSearchValue(value); setOffset(0); };
  const setStatus = value => { setStatusValue(value); setOffset(0); };
  const [debounced, setDebounced] = useState(search);
  useEffect(() => { const t = setTimeout(() => setDebounced(search), 250); return () => clearTimeout(t); }, [search]);
  return { search, setSearch, offset, setOffset, status, setStatus, params: { search: debounced, offset, status } };
}
function SelectFilter({ value, onChange, values, title = 'Все статусы' }) {
  return <select aria-label={title} value={value} onChange={e => onChange(e.target.value)}><option value="">{title}</option>{options(values).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}</select>;
}
function CustomerLink({ id }) { return id ? <button className="text-link mono" onClick={() => go('/customers/' + encoded(id))}>{id}</button> : 'Не привязан'; }
function Timeline({ items = [] }) {
  return items.length ? <ol className="timeline">{items.map((e, i) => <li key={e.id || e.at + ':' + i}><time>{date(e.at)}</time><div><strong>{eventLabel(e.action)}</strong>
    {e.actor_id && <small>Сотрудник: {e.actor_id}</small>}{e.details?.reason && <p>{e.details.reason}</p>}
    {(e.details?.code || e.details?.profile_id) && <small>{e.details.code || e.details.profile_id}</small>}
    {e.details?.changes && <details><summary>Изменения</summary><pre>{JSON.stringify(e.details.changes, null, 2)}</pre></details>}
    {e.details?.before && <details><summary>Состояние до изменения</summary><pre>{JSON.stringify(e.details.before, null, 2)}</pre></details>}</div></li>)}</ol> : <Empty>Событий пока нет</Empty>;
}
function eventLabel(action) {
  const names = { 'subscription.created': 'Создана подписка', 'subscription.extend': 'Подписка продлена',
    'subscription.disable': 'Доступ отключён', 'subscription.enable': 'Доступ включён', 'subscription.limits': 'Изменены лимиты',
    'subscription.rotate': 'Ссылки перевыпущены', 'subscription.link': 'Привязан клиент', 'subscription.retry': 'Повторена настройка',
    'subscription.cancel_renewal': 'Отключено автопродление', 'subscription.synchronized': 'Изменения применены на VPN-серверах',
    'subscription.links_viewed': 'Просмотрены ссылки доступа', 'profile.state_changed': 'Изменилось состояние профиля',
    'profile.created': 'Создан VPN-профиль', 'profile.ready': 'VPN готов', 'profile.provisioning': 'Ошибка настройки VPN',
    'payment.confirmed': 'Оплата подтверждена', 'order.created': 'Создан заказ', 'access.delivered': 'Доступ выдан',
    'renewal.wallet_confirmed': 'Продление оплачено с кошелька', 'renewal.failed': 'Ошибка автопродления',
    'renewal.paid': 'Автопродление оплачено', 'synchronization.failed': 'Ошибка применения изменений',
    'customer.created': 'Создан клиент', 'customer.note_added': 'Добавлена заметка', 'finance.sale': 'Зарегистрирована продажа',
    'finance.expense': 'Внесён расход', 'finance.refund': 'Зарегистрирован возврат', 'stock.updated': 'Изменено состояние склада',
    'ticket.created': 'Создано обращение', 'ticket.updated': 'Обновлено обращение', 'staff.created': 'Добавлен сотрудник',
    'staff.updated': 'Изменены права сотрудника', 'offer.saved': 'Изменено предложение', 'plan.saved': 'Сохранён тариф',
    'promo.saved': 'Сохранён промокод', 'partner.saved': 'Сохранён партнёр', 'router.command_requested': 'Отправлена команда роутеру',
    job_created: 'Создана команда', job_result: 'Получен результат команды', job_claimed: 'Устройство приняло команду', reboot_confirmed: 'Перезагрузка подтверждена' };
  return names[action] || action;
}

function CustomerPicker({ value, onChange, required, id }) {
  const [text, setText] = useState('');
  const [search, setSearch] = useState('');
  useEffect(() => { const timer = setTimeout(() => setSearch(text), 250); return () => clearTimeout(timer); }, [text]);
  const state = useLoad('/customers' + query({ search, limit: 30 }));
  return <div className="customer-picker"><input aria-label="Найти клиента по имени или email" placeholder="Найти по имени или email" value={text} onChange={e => setText(e.target.value)}/>
    <select id={id} value={value || ''} required={required} onChange={e => onChange(e.target.value)}><option value="">Выберите клиента</option>
      {value && !(state.data?.items || []).some(c => c.id === value) && <option value={value}>{value}</option>}
      {(state.data?.items || []).map(c => <option key={c.id} value={c.id}>{c.name || c.email || c.id} · {c.email || c.id}</option>)}</select><ErrorBox>{state.error}</ErrorBox></div>;
}
function FormDialog({ modal, onClose, onSaved }) {
  const [values, setValues] = useState(() => ({ ...(modal.initial || {}) }));
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const lock = useRef(false), dialog = useRef(null);
  useEffect(() => { dialog.current.showModal(); }, []);
  const set = (name, value) => setValues(v => ({ ...v, [name]: value }));
  const fields = [...modal.fields, ...(!modal.fields.some(f => f.name === 'reason') && !modal.noReason ? [Reason] : [])];
  async function submit(e) {
    e.preventDefault(); if (lock.current) return; lock.current = true; setBusy(true); setError('');
    try {
      const data = {};
      for (const field of fields) {
        const value = values[field.name];
        if (value === '' || value == null) { if (field.type === 'checkbox') data[field.name] = false; continue; }
        data[field.name] = field.type === 'number' ? Number(value) : field.type === 'money'
          ? Math.round(Number(value) * (values.currency === 'XTR' ? 1 : 100)) : value;
      }
      await modal.submit(data); onSaved();
    } catch (e) { setError(e.message); }
    finally { lock.current = false; setBusy(false); }
  }
  return <dialog ref={dialog} className="dialog" onCancel={e => { e.preventDefault(); if (!busy) onClose(); }}>
    <form onSubmit={submit}><div className="dialog-head"><h2>{modal.title}</h2><button type="button" className="icon-button" aria-label="Закрыть" disabled={busy} onClick={onClose}><X/></button></div>
      {modal.note && <p className="muted">{modal.note}</p>}<ErrorBox>{error}</ErrorBox>
      <fieldset disabled={busy} className="form-fields">{fields.map(field => {
        const id = 'field-' + field.name;
        const props = { id, name: field.name, required: field.required, min: field.min, max: field.max,
          minLength: field.minLength, maxLength: field.maxLength, placeholder: field.placeholder,
          value: values[field.name] ?? '', onChange: e => set(field.name, e.target.value) };
        return <div className={'field ' + (field.type === 'checkbox' ? 'checkbox-field' : '')} key={field.name}>
          <label htmlFor={id}>{field.label}{field.required && field.type !== 'checkbox' ? ' *' : ''}</label>
          {field.type === 'customer' ? <CustomerPicker id={id} required={field.required} value={values[field.name]} onChange={value => set(field.name, value)}/>
            : field.type === 'textarea' ? <textarea {...props} rows={3}/>
              : field.type === 'select' ? <select {...props}>{!field.required && <option value="">Не выбрано</option>}{field.options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
                : field.type === 'checkbox' ? <input type="checkbox" id={id} checked={!!values[field.name]} onChange={e => set(field.name, e.target.checked)}/>
                  : <input {...props} type={field.type === 'money' ? 'number' : field.type || 'text'} step={field.type === 'money' ? values.currency === 'XTR' ? '1' : '0.01' : field.type === 'number' ? '1' : undefined}
                    autoComplete={field.type === 'password' ? 'new-password' : 'off'}/>}
          {field.help && <small className="muted">{field.help}</small>}</div>;
      })}</fieldset><div className="dialog-actions"><Button type="button" disabled={busy} onClick={onClose}>Отмена</Button><Button kind="primary" disabled={busy} type="submit">{busy ? 'Сохраняем…' : modal.submitLabel || 'Сохранить'}</Button></div>
    </form></dialog>;
}

function Overview() {
  const state = useLoad('/overview', true);
  return <Load state={state}>{data => <>
    <div className="welcome"><span className="eyebrow">TEAVPN / OPERATIONS</span><h2>Сервис под контролем.</h2><p>Клиенты, деньги и устройства — в одном кабинете.</p><small>Обновлено {date(data.generated_at)} · МСК</small></div>
    <div className="stats"><Metric title="Клиентов" value={data.customers} onClick={() => go('/customers')}/>
      {data.subscriptions && <Metric title="Активных подписок" value={data.subscriptions.active || 0} note={'Платных: ' + data.paid_subscriptions} onClick={() => go('/subscriptions')}/>}
      {data.expiring != null && <Metric title="Заканчиваются за 7 дней" value={data.expiring} onClick={() => go('/subscriptions')}/>}
      {data.routers && <Metric title="Роутеры на связи" value={data.routers.online + ' / ' + data.routers.total} note={'Не на связи: ' + data.routers.offline} onClick={() => go('/routers')}/>}
      <Metric title="Открытых обращений" value={data.open_tickets} onClick={() => go('/tickets')}/>
      {data.payment_problems != null && <Metric title="Проблемных платежей" value={data.payment_problems} onClick={() => go('/orders')}/>}</div>
    {data.finance && <section className="panel"><div className="section-head"><h2>Деньги за текущий месяц</h2><button className="text-link" onClick={() => go('/finance')}>Все операции <ChevronRight size={15}/></button></div>
      <FinanceSummary data={data.finance}/><DailyChart data={data.finance.daily}/></section>}
    <div className="hint">Подписка считается готовой после подтверждения VPN-серверов. Данные роутеров показывают последнее полученное состояние.</div>
  </>}</Load>;
}
function Metric({ title, value, note, onClick }) {
  return <button className="metric" onClick={onClick}><span>{title}</span><strong>{value ?? '—'}</strong>{note && <small>{note}</small>}</button>;
}
function FinanceSummary({ data }) {
  return data.currencies?.length ? <div className="finance-summary">{data.currencies.map(c => <div className="currency-block" key={c.currency}><span className="eyebrow">{c.currency}</span>
    <div><span>Поступления</span><strong>{money(c.cash_in_minor, c.currency)}</strong></div>
    <div><span>Продажи</span><strong>{money(c.sales_minor, c.currency)}</strong></div>
    <div><span>Возвраты</span><strong>{money(c.refund_minor, c.currency)}</strong></div>
    <div><span>Расходы</span><strong>{money(c.expense_minor, c.currency)}</strong></div>
    <div className="result"><span>Продажи − возвраты − расходы</span><strong>{money(c.sales_result_minor, c.currency)}</strong></div>
    <small>Первые покупки: {money(c.first_sales_minor, c.currency)} · Продления: {money(c.renewal_sales_minor, c.currency)}</small>
    <small>Средняя продажа: {money(c.average_sale_minor, c.currency)}</small>
  </div>)}</div> : <Empty>За выбранный период подтверждённых операций нет</Empty>;
}
function DailyChart({ data = [] }) {
  const currencies = [...new Set(data.map(r => r.currency))];
  return currencies.map(currency => {
    const days = data.filter(r => r.currency === currency).slice(-31), maximum = Math.max(1, ...days.map(d => d.cash_in_minor));
    return <div className="chart" key={currency} aria-label={'Поступления по дням в ' + currency}><span className="eyebrow">Поступления по дням · {currency}</span><div className="bars">{days.map(d => <div className="bar-column" key={d.date} title={d.date + ': ' + money(d.cash_in_minor, currency)}><div className="bar" style={{ height: Math.max(2, d.cash_in_minor / maximum * 100) + '%' }}/><small>{d.date.slice(8)}</small></div>)}</div></div>;
  });
}

function openGrant(open, user_id = '') {
  open('Создать подписку', [CustomerField, { name: 'name', label: 'Название доступа', required: true, maxLength: 100 }, DaysField, DevicesField,
    TrafficField, { name: 'basis', label: 'Основание', type: 'select', options: options(['test', 'gift', 'compensation', 'external_payment']), required: true },
    { name: 'payment_id', label: 'ID внешней оплаты', help: 'Для основания «Внешняя оплата» укажите ID ручной продажи из раздела финансов.' },
    { name: 'plan_id', label: 'ID тарифа (необязательно)', help: 'Если выбран тариф, его срок и лимиты заменят значения формы.' }],
    data => write('/subscriptions', data).then(result => go('/subscriptions/' + encoded(result.id))),
    { user_id, name: 'VPN TeaVPN', days: 30, devices: 1, basis: 'test' },
    'Тесты, подарки и компенсации не создают доход. Оплаченный доступ связывается с ранее зарегистрированной оплатой.');
}
function Customers() {
  const { me, open } = useOffice(), f = useFilter(), state = useLoad('/customers' + query(f.params));
  return <><Toolbar search={f.search} setSearch={f.setSearch}>{can(me, 'customers.write') && <Button kind="primary" onClick={() => open('Новый клиент', [
    { name: 'name', label: 'Имя', required: true }, { name: 'email', label: 'Email', type: 'email', required: true },
    { name: 'password', label: 'Начальный пароль', type: 'password', required: true, minLength: 12, maxLength: 72 }],
    data => write('/customers', data).then(r => go('/customers/' + encoded(r.id))))}><Plus size={16}/> Новый клиент</Button>}</Toolbar>
    <Load state={state}>{data => <><Table rows={data.items} columns={[
      { title: 'Клиент', render: c => <button className="text-link" onClick={() => go('/customers/' + encoded(c.id))}><strong>{c.name || c.email || c.id}</strong></button> },
      { title: 'Email', key: 'email' }, { title: 'Telegram', render: c => c.username || c.telegram_id || '—' },
      { title: 'Статус', render: c => <State value={c.status || 'active'}/> }, { title: 'Создан', render: c => date(c.created_at) },
    ]}/><Pager data={data} setOffset={f.setOffset}/></>}</Load></>;
}
function CustomerDetail({ id }) {
  const { me, open } = useOffice(), state = useLoad('/customers/' + encoded(id), true);
  const partners = useLoad(can(me, 'partners.write') ? '/partners' : null);
  return <Load state={state}>{data => <>
    <Back to="/customers" text="Клиенты"/><div className="detail-heading"><div><h2>{data.customer.name || data.customer.email || id}</h2><p>{data.customer.email} · Telegram: {data.customer.telegram_id || '—'}</p><code>{id}</code></div><State value={data.customer.status || 'active'}/></div>
    <div className="actions">{(can(me, 'subscriptions.write') || can(me, 'subscriptions.create')) && <Button kind="primary" onClick={() => openGrant(open, id)}><Plus size={16}/> Выдать подписку</Button>}
      {can(me, 'customers.write') && <Button onClick={() => open('Заметка о клиенте', [{ name: 'text', label: 'Внутренняя заметка', type: 'textarea', required: true }], data => write('/customers/' + encoded(id) + '/notes', data))}>Добавить заметку</Button>}
      {can(me, 'tickets.write') && <Button onClick={() => openTicket(open, id)}>Новое обращение</Button>}
      {can(me, 'partners.write') && <Button onClick={() => open('Привязать партнёра', [{ name: 'partner_id', label: 'Партнёр', type: 'select', options: (partners.data?.items || []).map(p => ({ value: p.id, label: p.name })) }],
        data => write('/customers/' + encoded(id) + '/partner', { ...data, partner_id: data.partner_id || null }), { partner_id: data.customer.partner_id || '' })}>Партнёр</Button>}</div>
    {data.subscriptions && <section className="panel"><h3>Подписки</h3><SubscriptionTable data={data.subscriptions}/></section>}
    {data.devices && <section className="panel"><h3>Роутеры клиента</h3><Table rows={data.devices} columns={[
      { title: 'Устройство', render: d => d.fleet_router_id ? <button className="text-link" onClick={() => go('/routers/' + encoded(d.fleet_router_id))}>{d.name || d.model || d.id}</button> : d.name || d.id },
      { title: 'Прошивка', key: 'firmware_version' }, { title: 'Последний контакт', render: d => date(d.last_seen_at) }, { title: 'Статус', render: d => <State value={d.status}/> },
    ]}/></section>}
    {data.app_devices && <section className="panel"><h3>Приложения и сеансы</h3><Table rows={data.app_devices} columns={[
      { title: 'Устройство', render: d => d.name || d.platform || d.id }, { title: 'Платформа', key: 'platform' },
      { title: 'Статус', render: d => <State value={d.status}/> }, { title: 'Последний контакт', render: d => date(d.last_seen_at) },
    ]}/></section>}
    {data.finance && <section className="panel"><h3>Финансы клиента за последний год</h3><FinanceSummary data={data.finance}/></section>}
    <section className="panel"><h3>Заметки</h3>{data.notes.items.length ? data.notes.items.map(n => <article className="note" key={n.id}><small>{date(n.created_at)} · {n.created_by}</small><p>{n.text}</p></article>) : <Empty>Заметок пока нет</Empty>}</section>
    <section className="panel"><h3>Обращения</h3><TicketTable rows={data.tickets.items}/></section>
    {data.events && <section className="panel"><h3>История клиента</h3><Timeline items={data.events.items}/></section>}
  </>}</Load>;
}
function Back({ to, text }) { return <button className="text-link back" onClick={() => go(to)}><ArrowLeft size={15}/>{text}</button>; }
function SubscriptionTable({ data, selection, setSelection }) {
  return <Table rows={data.items} selection={selection} setSelection={setSelection} columns={[
    { title: 'Подписка', render: s => <button className="text-link" onClick={() => go('/subscriptions/' + encoded(s.id))}><strong>{s.name}</strong></button> },
    { title: 'Клиент', render: s => <CustomerLink id={s.user_id}/> }, { title: 'Статус', render: s => <State value={s.status}/> },
    { title: 'Оплата / основание', render: s => <><State value={s.payment_status}/><small>{label(s.basis)}</small></> },
    { title: 'Устройства', key: 'devices' }, { title: 'Действует до', render: s => date(s.expires_at) },
    { title: 'Трафик', render: s => s.quota_scope === 'account' ? bytes(s.group_used_bytes) + ' / ' + bytes(s.group_limit_bytes) : bytes(s.traffic_used_bytes) },
  ]}/>;
}
function Subscriptions() {
  const { me, open } = useOffice(), f = useFilter(), state = useLoad('/subscriptions' + query(f.params), true);
  const [selected, setSelected] = useState([]);
  function bulkAction(action) {
    const fields = action === 'extend' ? [DaysField] : action === 'limits' ? [DevicesField, TrafficField] : [];
    open('Массовое действие: ' + selected.length + ' подписок', fields,
      data => write('/subscriptions/bulk', { subscription_ids: selected, reason: data.reason, change: { ...data, action } }).then(() => setSelected([])),
      action === 'extend' ? { days: 7 } : {}, 'Операция применяется ко всем выбранным подпискам. При ошибке изменения не сохраняются.');
  }
  return <><Toolbar search={f.search} setSearch={f.setSearch}><SelectFilter value={f.status} onChange={f.setStatus} values={['active', 'provisioning', 'expired', 'disabled', 'quota_exceeded', 'refunded']}/>
    {(can(me, 'subscriptions.write') || can(me, 'subscriptions.create')) && <Button kind="primary" onClick={() => openGrant(open)}><Plus size={16}/> Создать подписку</Button>}</Toolbar>
    {selected.length > 0 && <div className="bulk-toolbar"><span>Выбрано: {selected.length}</span><Button onClick={() => bulkAction('extend')}>Продлить</Button><Button onClick={() => bulkAction('disable')}>Отключить</Button><Button onClick={() => bulkAction('limits')}>Лимиты</Button><Button onClick={() => bulkAction('retry')}>Повторить настройку</Button><Button onClick={() => setSelected([])}>Снять выбор</Button></div>}
    <Load state={state}>{data => <><SubscriptionTable data={data} selection={can(me, 'subscriptions.write') ? selected : null} setSelection={setSelected}/><Pager data={data} setOffset={f.setOffset}/></>}</Load></>;
}
function SubscriptionDetail({ id }) {
  const { me, open, show } = useOffice(), state = useLoad('/subscriptions/' + encoded(id), true), timeline = useLoad('/subscriptions/' + encoded(id) + '/events', true);
  const jobs = useLoad(can(me, 'subscriptions.write') ? '/jobs' + query({ subscription_id: id }) : null, true);
  function action(kind, fields = [], initial = {}) {
    open({ extend: 'Продлить подписку', disable: 'Отключить доступ', enable: 'Включить доступ', limits: 'Изменить лимиты',
      rotate: 'Перевыпустить ссылки', retry: 'Повторить настройку', link: 'Привязать клиента', cancel_renewal: 'Отключить автопродление' }[kind], fields,
      data => write('/subscriptions/' + encoded(id) + '/change', { ...data, action: kind }), initial,
      kind === 'rotate' ? 'Прежние ссылки подписки перестанут работать. Уже импортированные VPN-ключи сохраняются; для их отзыва отключите доступ.' : 'Изменение сохранится в истории и будет передано VPN-серверам.');
  }
  return <Load state={state}>{data => <><Back to="/subscriptions" text="Подписки"/><div className="detail-heading"><div><h2>{data.name}</h2><CustomerLink id={data.user_id}/></div><State value={data.status}/></div>
    <div className="stats"><Metric title="Действует до" value={date(data.expires_at)}/><Metric title="Устройств" value={data.devices}/><Metric title="Основание" value={label(data.basis)}/>
      <Metric title={data.quota_scope === 'account' ? 'Трафик аккаунта' : 'Трафик устройств'} value={bytes(data.quota_scope === 'account' ? data.group_used_bytes : data.traffic_used_bytes)}/></div>
    <div className="actions">{can(me, 'subscriptions.write') && <><Button kind="primary" onClick={() => action('extend', [DaysField], { days: 30 })}>Продлить</Button>
      <Button onClick={() => action('disable')}>Отключить</Button><Button onClick={() => action('enable')}>Включить</Button>
      <Button onClick={() => action('limits', [DevicesField, TrafficField], { devices: data.devices, traffic_limit_gb: data.traffic_limit_gb })}>Лимиты</Button>
      <Button onClick={() => action('retry')}>Повторить настройку</Button><Button onClick={() => action('rotate')}>Сменить ссылки</Button>
      {!data.user_id && <Button onClick={() => action('link', [CustomerField])}>Привязать клиента</Button>}
      <Button onClick={() => action('cancel_renewal')}>Отключить автопродление</Button></>}
      <Button onClick={() => open('Ссылки доступа', [], async input => { const links = await write('/subscriptions/' + encoded(id) + '/links', input); show('Ссылки доступа', <div>{links.items.length ? links.items.map(l => <div className="link-box" key={l.id}><strong>{l.name}</strong><input aria-label={'Ссылка ' + l.name} readOnly value={l.url} onFocus={e => e.target.select()}/><Button onClick={() => navigator.clipboard.writeText(l.url)}>Скопировать</Button></div>) : <Empty>Активных ссылок пока нет. Дождитесь настройки доступа.</Empty>}</div>); }, { reason: 'Передача ссылки клиенту' })}>Показать ссылки</Button></div>
    {data.pending_jobs.length > 0 && <div className="hint">Изменения ожидают подтверждения VPN-серверов. Страница обновляется автоматически.</div>}
    {jobs.data?.items.length > 0 && <section className="panel"><h3>Применение изменений</h3><Table rows={jobs.data.items} columns={[
      { title: 'Статус', render: j => <State value={j.status}/> }, { title: 'Попыток', key: 'attempts' },
      { title: 'Следующая попытка', render: j => j.status === 'done' ? '—' : date(j.next_at) }, { title: 'Ошибка', key: 'last_error' },
    ]}/></section>}
    <section className="panel"><h3>Устройства подписки</h3><Table rows={data.profiles} columns={[
      { title: 'Профиль', key: 'name' }, { title: 'Статус', render: c => <State value={c.status}/> }, { title: 'Готовность VPN', render: c => label(c.provisioning_state) },
      { title: 'Использовано', render: c => bytes(c.traffic_used_bytes) }, { title: 'До', render: c => date(c.expires_at) },
      { title: 'Ошибка настройки', key: 'provisioning_error' },
    ]}/></section>
    <section className="panel"><h3>Автопродление</h3>{Object.keys(data.recurring || {}).length ? <p>{label(data.recurring.status)} · Следующее списание: {date(data.recurring.next_charge_at)}{data.recurring.cancel_requested ? ' · Запрошено отключение' : ''}</p> : <p className="muted">Банковское автопродление не подключено. Его включает клиент с собственным согласием.</p>}</section>
    <section className="panel"><h3>История подписки</h3><Load state={timeline}>{history => <><p className="muted">{history.history_note}</p><Timeline items={history.items}/></>}</Load></section>
  </>}</Load>;
}

function moneyDialog(open, kind = 'expense', initial = {}) {
  open({ sale: 'Внешняя продажа', expense: 'Новый расход', refund: 'Возврат внешней оплаты' }[kind], [
    { name: 'amount_minor', label: 'Сумма (для XTR — число Stars)', type: 'money', required: true, min: 0.01 }, CurrencyField,
    { name: 'category', label: 'Категория', type: 'select', required: true, options: options(kind === 'expense' ? ['server', 'procurement', 'shipping', 'commission', 'partner', 'other'] : ['subscription', 'router', 'other']) },
    ...(kind !== 'expense' ? [CustomerField] : [{ ...CustomerField, required: false }]),
    { name: 'reference', label: 'Уникальный номер операции / квитанции', required: true },
    { name: 'occurred_at', label: 'Дата операции с часовым поясом', required: true, help: 'Например: 2026-11-25T12:00:00+03:00' },
    ...(kind === 'refund' ? [{ name: 'original_id', label: 'ID исходной ручной продажи', required: true }] : []),
    ...(kind === 'sale' ? [{ name: 'renewal', label: 'Оплата продления существующего доступа', type: 'checkbox' }] : []),
    { name: 'order_id', label: 'ID заказа (необязательно)' }, { name: 'partner_id', label: 'ID партнёра (для расходов)' },
  ], data => write('/finance', { ...data, kind }), { currency: 'RUB', category: kind === 'expense' ? 'server' : 'subscription', occurred_at: new Date().toISOString(), ...initial },
  kind === 'refund' ? 'Регистрирует уже выполненный возврат ручной оплаты. Полный возврат отключает связанный доступ. Возвраты провайдера поступают после подтверждения его API.' : kind === 'sale' ? 'Внесите фактически полученную оплату вне сайта. Затем её ID можно использовать при выдаче подписки.' : 'Расход уменьшает результат только в указанной валюте.');
}
function Finance() {
  const { me, open, toast } = useOffice(), [offset, setOffset] = useState(0), [filters, setFilters] = useState({});
  const state = useLoad('/finance' + query({ ...filters, offset }));
  const set = (key, value) => { setFilters(f => ({ ...f, [key]: value })); setOffset(0); };
  return <><div className="toolbar"><label>С<input type="date" aria-label="Начало периода" value={filters.start || ''} onChange={e => set('start', e.target.value)}/></label><label>По<input type="date" aria-label="Конец периода" value={filters.end || ''} onChange={e => set('end', e.target.value)}/></label>
    <SelectFilter title="Все операции" value={filters.kind || ''} onChange={v => set('kind', v)} values={['sale', 'expense', 'refund', 'topup']}/>
    <SelectFilter title="Все валюты" value={filters.currency || ''} onChange={v => set('currency', v)} values={['RUB', 'USD', 'KZT', 'XTR']}/>
    <SelectFilter title="Все категории" value={filters.category || ''} onChange={v => set('category', v)} values={['subscription', 'router', 'combined', 'server', 'procurement', 'shipping', 'commission', 'partner', 'other']}/>
    <Button onClick={() => download('/finance/export.csv' + query(filters)).catch(e => toast(e.message, true))}><Download size={16}/>CSV</Button></div>
    {can(me, 'finance.write') && <div className="actions"><Button kind="primary" onClick={() => moneyDialog(open, 'sale')}><Plus size={16}/> Внешняя продажа</Button><Button onClick={() => moneyDialog(open)}>Внести расход</Button><Button onClick={() => moneyDialog(open, 'refund')}>Зарегистрировать возврат</Button></div>}
    <Load state={state}>{data => <><FinanceSummary data={data}/><div className="hint">Период: {data.start} — {data.end} · МСК. {data.notes.join(' ')} Учитываются только внесённые расходы.</div>
      {data.warnings.length > 0 && <details className="warning"><summary>Нужна сверка: {data.warnings.length} записей</summary>{data.warnings.map((w, i) => <p key={i}>{w.order_id} · {w.code}</p>)}</details>}
      <div className="hint">Бесплатных выдач за период: {data.free_grants.total}. Скидки по сохранённым заказам: {data.discounts.length ? data.discounts.map(d => money(d.amount_minor, d.currency)).join(' · ') : 'нет'}.</div>
      <DailyChart data={data.daily}/><Table rows={data.items} columns={[
        { title: 'Дата', render: r => date(r.occurred_at) }, { title: 'Операция', render: r => <><State value={r.kind}/><small>{label(r.category)}</small></> },
        { title: 'Сумма', render: r => <strong>{money(r.amount_minor, r.currency)}</strong> }, { title: 'Клиент', render: r => <CustomerLink id={r.user_id}/> },
        { title: 'Источник', key: 'source' }, { title: 'Заказ / основание', render: r => <><span>{r.order_id || r.reference || '—'}</span><small className="mono">{r.id}</small></> },
        { title: 'Действия', render: r => can(me, 'finance.write') && r.source === 'manual' && r.kind === 'sale' ? <Button onClick={() => moneyDialog(open, 'refund', { original_id: r.id.replace('manual:', ''), user_id: r.user_id, currency: r.currency, category: r.category })}>Возврат</Button> : '—' },
      ]}/><Pager data={data} setOffset={setOffset}/></>}</Load></>;
}
function Orders() {
  const { me, open } = useOffice(), f = useFilter(), state = useLoad('/orders' + query({ status: f.status, offset: f.offset }), true);
  return <><Toolbar><SelectFilter value={f.status} onChange={f.setStatus} values={['pending', 'awaiting_payment', 'paid', 'delivered', 'fulfilled', 'refunded']}/></Toolbar><Load state={state}>{data => <><Table rows={data.items} columns={[
    { title: 'Заказ', render: o => <><code>{o.id}</code><small>{o.source}</small></> }, { title: 'Клиент', render: o => <CustomerLink id={o.user_id}/> },
    { title: 'Статус', render: o => <><State value={o.status}/><small>{o.payment_state || ''}</small></> },
    { title: 'Стоимость заказа', render: o => money(o.quote?.amount_minor ?? Math.round((o.amount || 0) * 100), o.quote?.currency || o.currency || 'RUB') },
    { title: 'Оплата', render: o => <>{o.payment_method || '—'}<small>{date(o.paid_at)}</small></> },
    { title: 'Выдача', render: o => label(o.fulfillment_status) },
    { title: 'Действия', render: o => can(me, 'finance.write') && o.payment_provider === 'xhub' ? <Button onClick={() => open('Проверить платёж у провайдера', [], data => write('/orders/' + encoded(o.id) + '/refresh', { ...data, scope: o.source }))}>Проверить оплату</Button> : '—' },
  ]}/><Pager data={data} setOffset={f.setOffset}/></>}</Load></>;
}

function Routers() {
  const { me, open } = useOffice(), f = useFilter(), state = useLoad('/routers' + query({ search: f.params.search, offset: f.offset }), true);
  const [selected, setSelected] = useState([]);
  function inventory(bulk = false) {
    open(bulk ? 'Добавить партию роутеров' : 'Добавить роутер', bulk ? [{ name: 'rows', label: 'Строки: инвентарный номер; серийный номер; MAC; модель', type: 'textarea', required: true }]
      : [{ name: 'asset_tag', label: 'Инвентарный номер', required: true }, { name: 'serial', label: 'Серийный номер' },
        { name: 'mac', label: 'MAC-адрес' }, { name: 'model', label: 'Модель', required: true }], data => {
          const { reason, rows, ...single } = data;
          const routers = bulk ? rows.split('\n').filter(l => l.trim()).map(line => { const [asset_tag, serial, mac, model] = line.split(';').map(s => s.trim()); return { asset_tag, ...(serial ? { serial } : {}), ...(mac ? { mac } : {}), model: model || 'Xiaomi AX3000T RD23' }; }) : [single];
          return write('/routers', { reason, routers });
        }, bulk ? {} : { model: 'Xiaomi AX3000T RD23' });
  }
  return <><Toolbar search={f.search} setSearch={f.setSearch}>{can(me, 'routers.write') && <><Button kind="primary" onClick={() => inventory()}><Plus size={16}/> Добавить роутер</Button><Button onClick={() => inventory(true)}>Добавить партию</Button></>}</Toolbar>
    {selected.length > 0 && <div className="bulk-toolbar"><span>Выбрано: {selected.length}</span><Button onClick={() => routerCommand(open, selected, me)}>Команда выбранным</Button><Button onClick={() => setSelected([])}>Снять выбор</Button></div>}
    <Load state={state}>{data => <><Table rows={data.routers} selection={can(me, 'routers.write') ? selected : null} setSelection={setSelected} columns={[
      { title: 'Роутер', render: r => <button className="text-link" onClick={() => go('/routers/' + encoded(r.id))}><strong>{r.asset_tag}</strong><small>{r.model}</small></button> },
      { title: 'Связь', render: r => <State value={r.online ? 'active' : 'unknown'}>{r.online ? 'На связи' : 'Нет связи'}</State> },
      { title: 'VPN', render: r => r.telemetry?.vpn ? r.telemetry.vpn.connected ? 'Подключён' : r.telemetry.vpn.enabled ? 'Включён' : 'Выключен' : 'Нет данных' },
      { title: 'Прошивка', render: r => r.telemetry?.firmware_version || r.firmware_version || '—' },
      { title: 'Клиент', render: r => r.owners?.length ? r.owners.map(o => <CustomerLink key={o.id} id={o.user_id}/>) : 'Не привязан' },
      { title: 'Последний контакт', render: r => date(r.last_seen_at) },
    ]}/><Pager data={{ ...data, items: data.routers }} setOffset={f.setOffset}/></>}</Load><p className="muted">Привязка владельца подтверждается устройством. Запись клиента на складе не выдаёт VPN-доступ.</p></>;
}
function routerCommand(open, ids, me) {
  open(ids.length > 1 ? 'Команда партии роутеров' : 'Команда роутеру', [
    { name: 'action', label: 'Команда', type: 'select', required: true, options: [
      { value: 'diagnostics', label: 'Диагностика' }, ...(can(me, 'routers.write') ? [
        { value: 'refresh', label: 'Обновить состояние' }, { value: 'reboot', label: 'Перезагрузить' },
        { value: 'vpn_enable', label: 'Включить VPN' }, { value: 'vpn_disable', label: 'Выключить VPN' },
        { value: 'set_country', label: 'Изменить страну' }, { value: 'bypass_add', label: 'Добавить доменное исключение' },
        { value: 'bypass_remove', label: 'Удалить доменное исключение' }, { value: 'lan_vpn_enable', label: 'Включить VPN для LAN' },
        { value: 'lan_vpn_disable', label: 'Выключить VPN для LAN' }] : []) ] },
    { name: 'country', label: 'Страна (для смены страны)', type: 'select', options: options(['DE', 'PL', 'GB', 'FI', 'SG', 'KG']) },
    { name: 'domain', label: 'Домен (для исключения)' },
  ], data => { const key = crypto.randomUUID(); return write('/router-commands', { reason: data.reason, job: {
    router_ids: ids, action: data.action, parameters: data.action === 'set_country' ? { country: data.country } : data.action.startsWith('bypass_') ? { domain: data.domain } : {},
    idempotency_key: key } }); }, { action: 'diagnostics' }, 'Команда попадёт в очередь. Успех показывается после ответа устройства.');
}
function RouterDetail({ id }) {
  const { me, open } = useOffice(), state = useLoad('/routers/' + encoded(id), true);
  return <Load state={state}>{data => <><Back to="/routers" text="Роутеры"/><div className="detail-heading"><div><h2>{data.router.asset_tag || data.router.name}</h2><p>{data.router.model} · {data.router.serial || data.router.mac}</p></div><State value={data.router.online ? 'active' : 'unknown'}>{data.router.online ? 'На связи' : 'Нет связи'}</State></div>
    <div className="actions">{(can(me, 'routers.write') || can(me, 'routers.diagnostics')) && <Button kind="primary" onClick={() => routerCommand(open, [id], me)}>Отправить команду</Button>}<a className="button" href={'/admin/routers/?router=' + encoded(id)}>Подготовка и привязка</a></div>
    <div className="stats"><Metric title="Последний контакт" value={date(data.router.last_seen_at)}/><Metric title="Прошивка" value={data.router.telemetry?.firmware_version || data.router.firmware_version || '—'}/>
      <Metric title="Работает без перезагрузки" value={data.router.telemetry?.uptime_seconds != null ? Math.floor(data.router.telemetry.uptime_seconds / 3600) + ' ч' : '—'}/>
      <Metric title="VPN / страна" value={data.router.telemetry?.vpn ? (data.router.telemetry.vpn.connected ? 'Подключён' : 'Не подключён') + ' · ' + (data.router.telemetry.vpn.country || '—') : '—'}/></div>
    <section className="panel"><h3>Владелец и подписка</h3>{data.owners.length ? data.owners.map(o => <p key={o.id}><CustomerLink id={o.user_id}/> · Профиль {o.xray_client_id} · {label(o.status)}</p>) : <Empty>Устройство ещё не привязано</Empty>}</section>
    <section className="panel"><h3>Очередь и результаты команд</h3><Table rows={data.jobs} columns={[
      { title: 'Команда', key: 'action' }, { title: 'Статус', render: j => <State value={j.status}/> }, { title: 'Создана', render: j => date(j.created_at) },
      { title: 'Результат', render: j => j.result?.error_code || j.error_code || (j.result ? JSON.stringify(j.result) : '—') },
    ]}/></section><section className="panel"><h3>История роутера</h3><Timeline items={data.audit}/></section>
  </>}</Load>;
}

function Stock() {
  const { me, open } = useOffice(), f = useFilter(), state = useLoad('/stock' + query({ state: f.status, offset: f.offset }));
  function edit(row = {}) {
    open('Состояние роутера на складе', [
      { name: 'router_id', label: 'ID роутера в реестре', required: true },
      { name: 'state', label: 'Состояние', type: 'select', required: true, options: options(['purchased', 'prepared', 'sold', 'delivered', 'returned', 'repair', 'retired']) },
      { ...CustomerField, required: false }, { name: 'order_id', label: 'ID заказа роутера' },
      ...(can(me, 'finance.write') ? [{ name: 'purchase_cost_minor', label: 'Себестоимость', type: 'money', min: 0 }, CurrencyField] : []),
    ], data => write('/stock', data), { router_id: row.router_id, state: row.state || 'purchased', user_id: row.user_id || '', order_id: row.order_id || '',
      currency: row.currency || 'RUB', ...(row.purchase_cost_minor != null ? { purchase_cost_minor: row.purchase_cost_minor / 100 } : {}) },
      'Первое состояние — «Закуплен». Внесённая себестоимость автоматически создаёт один расход закупки. Для продажи и выдачи нужен клиент.');
  }
  return <><Toolbar><SelectFilter value={f.status} onChange={f.setStatus} values={['purchased', 'prepared', 'sold', 'delivered', 'returned', 'repair', 'retired']}/>
    {can(me, 'stock.write') && <Button kind="primary" onClick={() => edit()}><Plus size={16}/> Принять на склад</Button>}</Toolbar>
    <Load state={state}>{data => <><Table rows={data.items} columns={[
      { title: 'Роутер', render: r => <button className="text-link mono" onClick={() => go('/routers/' + encoded(r.router_id))}>{r.router_id}</button> },
      { title: 'Состояние', render: r => <State value={r.state}/> }, { title: 'Клиент', render: r => <CustomerLink id={r.user_id}/> },
      { title: 'Заказ', key: 'order_id' }, ...(can(me, 'finance.read') ? [{ title: 'Себестоимость', render: r => r.purchase_cost_minor == null ? '—' : money(r.purchase_cost_minor, r.currency) }] : []),
      { title: 'Изменён', render: r => date(r.updated_at) }, { title: 'Действия', render: r => can(me, 'stock.write') ? <Button onClick={() => edit(r)}>Изменить</Button> : '—' },
    ]}/><Pager data={data} setOffset={f.setOffset}/></>}</Load></>;
}

function openTicket(open, user_id = '') {
  open('Новое обращение', [CustomerField, { name: 'subject', label: 'Тема', required: true, minLength: 3 },
    { name: 'message', label: 'Описание', type: 'textarea', required: true }, { name: 'priority', label: 'Приоритет', type: 'select', options: options(['low', 'normal', 'high', 'urgent']), required: true },
    { name: 'router_id', label: 'ID связанного роутера' }, { name: 'subscription_id', label: 'ID связанной подписки' },
  ], data => write('/tickets', data), { user_id, priority: 'normal' });
}
function TicketTable({ rows, edit }) {
  return <Table rows={rows} columns={[
    { title: 'Обращение', render: t => edit ? <button className="text-link" onClick={() => edit(t)}>{t.subject}</button> : t.subject },
    { title: 'Клиент', render: t => <CustomerLink id={t.user_id}/> }, { title: 'Статус', render: t => <State value={t.status}/> },
    { title: 'Приоритет', render: t => <State value={t.priority}/> }, { title: 'Ответственный', key: 'assignee_id' },
    { title: 'Обновлено', render: t => date(t.updated_at || t.created_at) },
  ]}/>;
}
function Tickets() {
  const { me, open, show } = useOffice(), f = useFilter(), state = useLoad('/tickets' + query({ status: f.status, offset: f.offset }), true);
  function edit(ticket) {
    show(ticket.subject, <><p><CustomerLink id={ticket.user_id}/> · {label(ticket.priority)}</p><Timeline items={(ticket.messages || []).map(m => ({ at: m.at, actor_id: m.actor_id, action: m.text }))}/>
      {can(me, 'tickets.write') && <Button kind="primary" onClick={() => open('Обновить обращение', [
        { name: 'status', label: 'Статус', type: 'select', options: options(['open', 'in_progress', 'waiting', 'resolved']) },
        { name: 'priority', label: 'Приоритет', type: 'select', options: options(['low', 'normal', 'high', 'urgent']) },
        { name: 'assignee_id', label: 'ID ответственного сотрудника' }, { name: 'message', label: 'Добавить сообщение', type: 'textarea' },
      ], data => write('/tickets/' + encoded(ticket.id), data, 'PATCH'), { status: ticket.status, priority: ticket.priority, assignee_id: ticket.assignee_id || '' })}>Изменить / ответить</Button>}</>);
  }
  return <><Toolbar><SelectFilter value={f.status} onChange={f.setStatus} values={['open', 'in_progress', 'waiting', 'resolved']}/>
    {can(me, 'tickets.write') && <Button kind="primary" onClick={() => openTicket(open)}><Plus size={16}/> Создать обращение</Button>}</Toolbar>
    <Load state={state}>{data => <><TicketTable rows={data.items} edit={edit}/><Pager data={data} setOffset={f.setOffset}/></>}</Load><p className="muted">Это внутренний журнал поддержки. Сообщения обращения сохраняются в кабинете.</p></>;
}

function Catalog() {
  const { me, open } = useOffice(), state = useLoad('/catalog');
  function plan(row = {}) {
    open('Тариф для выдачи и классических заказов', [{ ...IdField, help: 'Латиница, цифры, дефис и подчёркивание' },
      { name: 'name', label: 'Название', required: true }, { name: 'price_minor', label: 'Цена', type: 'money', required: true, min: 0 },
      { ...CurrencyField, options: options(['RUB', 'USD', 'KZT']) }, { ...DaysField, name: 'duration_days' },
      { ...DevicesField, name: 'devices_included', required: true }, TrafficField,
      { name: 'active', label: 'Доступен для новых выдач и покупок', type: 'checkbox' },
    ], data => write('/catalog/plans', data), { id: row.id, name: row.name, price_minor: row.price ?? 0, currency: row.currency || 'RUB',
      duration_days: row.duration_days || 30, devices_included: row.devices_included || 1, traffic_limit_gb: row.traffic_limit_gb, active: row.active ?? true },
    'Изменение тарифа применяется к новым заказам. Сроки и условия уже купленных подписок сохраняются.');
  }
  function promo(row = {}) {
    open('Промокод классического заказа', [
      { name: 'code', label: 'Код (заглавные латинские буквы)', required: true },
      { name: 'discount_percent', label: 'Скидка, %', type: 'number', min: 1, max: 100, required: true },
      { name: 'max_uses', label: 'Лимит применений (0 — без лимита)', type: 'number', min: 0, required: true },
      { name: 'active', label: 'Активен', type: 'checkbox' },
    ], data => write('/catalog/promos', data), { code: row.code, discount_percent: row.discount_percent || 10, max_uses: row.max_uses || 0, active: row.active ?? true },
    'Промокоды применяются через API классических заказов. Публичная форма commerce использует цены предложений.');
  }
  return <Load state={state}>{data => <>
    <section className="panel"><div className="section-head"><h2>Публичные предложения</h2></div><p className="muted">Цены в рублях. Новые заказы получают актуальную цену; созданные заказы сохраняют свою котировку.</p>
      <Table rows={offerRows(data)} columns={[
        { title: 'Предложение', key: 'code' }, { title: 'Цена', render: o => money(o.price_minor) }, { title: 'Статус', render: o => <State value={o.active ? 'active' : 'disabled'}/> },
        { title: 'Действия', render: o => can(me, 'catalog.write') && <Button onClick={() => open('Изменить предложение', [
          { name: 'code', label: 'Код предложения', required: true }, { name: 'price_minor', label: 'Цена, ₽', type: 'money', required: true, min: 0.01 },
          { name: 'active', label: 'Доступно для новых заказов', type: 'checkbox' },
        ], data => write('/catalog/offers', data), { code: o.code, price_minor: o.price_minor / 100, active: o.active })}>Изменить</Button> },
      ]}/></section>
    <section className="panel"><div className="section-head"><h2>Тарифы</h2>{can(me, 'catalog.write') && <Button onClick={() => plan()}><Plus size={16}/> Новый тариф</Button>}</div><Table rows={data.plans} columns={[
      { title: 'Название', render: p => <>{p.name}<small>{p.id}</small></> }, { title: 'Цена', render: p => money(Math.round(p.price * 100), p.currency) },
      { title: 'Срок', render: p => p.duration_days + ' дней' }, { title: 'Устройств', key: 'devices_included' },
      { title: 'Статус', render: p => <State value={p.active ? 'active' : 'disabled'}/> }, { title: 'Действия', render: p => can(me, 'catalog.write') && <Button onClick={() => plan(p)}>Изменить</Button> },
    ]}/></section><section className="panel"><div className="section-head"><h2>Промокоды</h2>{can(me, 'catalog.write') && <Button onClick={() => promo()}><Plus size={16}/> Промокод</Button>}</div><Table rows={data.promos} columns={[
      { title: 'Код', key: 'code' }, { title: 'Скидка', render: p => p.discount_percent + '%' }, { title: 'Применения', render: p => (p.uses || 0) + ' / ' + (p.max_uses || '∞') },
      { title: 'Статус', render: p => <State value={p.active ? 'active' : 'disabled'}/> }, { title: 'Действия', render: p => can(me, 'catalog.write') && <Button onClick={() => promo(p)}>Изменить</Button> },
    ]}/></section>
  </>}</Load>;
}
function offerRows(data) {
  const rows = data.public_catalog.vpn.plans.map(p => ({ code: 'vpn_' + p.months + 'm', price_minor: p.price * 100, active: true }));
  for (const router of data.public_catalog.routers) {
    rows.push({ code: 'router_' + router.model + '_1m', price_minor: router.renewal_monthly_price * 100, active: true });
    for (const p of router.plans) rows.push({ code: 'router_' + router.model + '_' + p.months + 'm', price_minor: p.price * 100, active: true });
  }
  rows.push({ code: 'extra_device_month', price_minor: data.public_catalog.vpn.extra_device_monthly_price * 100, active: true },
    { code: 'extra_100gb', price_minor: data.public_catalog.vpn.extra_100gb_price * 100, active: true });
  const map = new Map(rows.map(r => [r.code, r]));
  for (const override of data.offers) map.set(override.code, override);
  return [...map.values()];
}
function Partners() {
  const { me, open } = useOffice(), state = useLoad('/partners');
  function edit(p = {}) {
    open('Партнёр', [{ name: 'name', label: 'Название / имя', required: true }, { name: 'code', label: 'Код партнёра', required: true },
      { name: 'commission_percent', label: 'Комиссия, %', type: 'number', min: 0, max: 100, required: true }, { name: 'active', label: 'Активен', type: 'checkbox' },
    ], data => write('/partners', data), { name: p.name, code: p.code, commission_percent: p.commission_percent || 0, active: p.active ?? true },
    'Клиент связывается с партнёром в своей карточке. Выплаты регистрируются как расходы с категорией «Партнёр».');
  }
  return <><Toolbar>{can(me, 'partners.write') && <Button kind="primary" onClick={() => edit()}><Plus size={16}/> Добавить партнёра</Button>}</Toolbar><Load state={state}>{data => <Table rows={data.items} columns={[
    { title: 'Партнёр', render: p => <>{p.name}<small className="mono">{p.id}</small></> }, { title: 'Код', key: 'code' }, { title: 'Клиентов', key: 'customers' },
    { title: 'Комиссия', render: p => p.commission_percent + '%' }, { title: 'Статус', render: p => <State value={p.active ? 'active' : 'disabled'}/> },
    { title: 'Действия', render: p => can(me, 'partners.write') && <Button onClick={() => edit(p)}>Изменить</Button> },
  ]}/>}</Load></>;
}
function Reports() {
  const [period, setPeriod] = useState({}), state = useLoad('/reports' + query(period));
  return <><div className="toolbar"><label>С<input type="date" aria-label="Начало отчёта" value={period.start || ''} onChange={e => setPeriod(p => ({ ...p, start: e.target.value }))}/></label>
    <label>По<input type="date" aria-label="Конец отчёта" value={period.end || ''} onChange={e => setPeriod(p => ({ ...p, end: e.target.value }))}/></label></div>
    <Load state={state}>{data => <><div className="stats"><Metric title="Платящих клиентов за период" value={data.paying_customers}/><Metric title="Новых клиентов" value={data.new_customers}/>
      <Metric title="Первых покупок" value={data.first_purchases}/><Metric title="Продлений" value={data.renewals}/><Metric title="Доля продлений в продажах" value={data.renewal_share_percent + '%'}/>
      <Metric title="Истекших платных подписок" value={data.expired_paid_subscriptions}/><Metric title="Пришли по рекомендации" value={data.referred_customers}/>
      <Metric title="Отток платящих клиентов" value={data.observed_churn ? data.observed_churn.percent + '%' : '—'} note={data.observed_churn ? data.observed_churn.start + ' — ' + data.observed_churn.end : 'Нужно минимум два дневных наблюдения'}/></div>
      <FinanceSummary data={data}/><section className="panel"><h3>Партнёрские продажи</h3><Table rows={data.partners} columns={[
        { title: 'Партнёр', key: 'name' }, { title: 'Продажи', render: p => money(p.sales_minor, p.currency) },
        { title: 'Оценка комиссии', render: p => money(p.estimated_commission_minor, p.currency) },
      ]}/></section><section className="panel"><h3>Рефералы</h3><Table rows={data.referrals} columns={[
        { title: 'Пригласил', render: r => <CustomerLink id={r.referrer_id}/> }, { title: 'Клиент', render: r => <CustomerLink id={r.referred_id || r.user_id}/> },
        { title: 'Создан', render: r => date(r.created_at) },
      ]}/></section>{data.notes.map(note => <p className="muted" key={note}>{note}</p>)}</>}</Load></>;
}
function Events() {
  const f = useFilter(), state = useLoad('/events' + query({ entity_id: f.params.search, offset: f.offset }), true);
  return <><Toolbar search={f.search} setSearch={f.setSearch}/><p className="muted">Поиск по точному ID клиента, подписки или роутера. Старые события доступны в пределах сохранённой истории.</p>
    <Load state={state}>{data => <><Timeline items={data.items}/><Pager data={data} setOffset={f.setOffset}/></>}</Load></>;
}
function Notifications() {
  const { me, toast, refresh } = useOffice(), [offset, setOffset] = useState(0), state = useLoad('/notifications' + query({ offset }), true);
  return <Load state={state}>{data => <><p className="muted">Непрочитанных: {data.unread}. Автоматические проверки выполняются серверным фоновым процессом.</p>
    {data.items.length ? <div className="notifications">{data.items.map(n => <article className={'notification ' + (n.read_by.includes(me.id) ? 'read' : '')} key={n.id}>
      <Bell size={18}/><div><strong>{n.title}</strong><small>{date(n.created_at)}</small>{n.user_id && <CustomerLink id={n.user_id}/>}
        <small>Telegram администратору: {n.delivery_status} · Клиенту: {n.customer_delivery}</small>{n.last_error && <small>{n.last_error}</small>}</div>
      {!n.read_by.includes(me.id) && <Button onClick={() => write('/notifications/' + encoded(n.id) + '/read', { reason: 'Прочитано администратором' }).then(refresh).catch(e => toast(e.message, true))}>Прочитано</Button>}</article>)}</div> : <Empty>Новых уведомлений нет</Empty>}
    <Pager data={data} setOffset={setOffset}/></>}</Load>;
}
function Staff() {
  const { me, open } = useOffice(), state = useLoad('/staff');
  function edit(row) {
    open('Изменить сотрудника', [RoleField, { name: 'status', label: 'Статус', type: 'select', options: options(['active', 'disabled']), required: true },
      { name: 'password', label: 'Новый пароль (если нужно)', type: 'password', minLength: 12, maxLength: 72 },
    ], data => write('/staff/' + encoded(row.id), data, 'PATCH'), { role: row.role, status: row.status || 'active' }, 'Все существующие сессии сотрудника будут отозваны.');
  }
  return <><Toolbar><Button kind="primary" onClick={() => open('Новый сотрудник', [
    { name: 'username', label: 'Логин', required: true, minLength: 3 }, RoleField,
    { name: 'password', label: 'Пароль', type: 'password', required: true, minLength: 12, maxLength: 72 },
  ], data => write('/staff', data), { role: 'support' })}><Plus size={16}/> Добавить сотрудника</Button></Toolbar>
    <div className="hint">Владелец — полный доступ. Поддержка — клиенты, подписки, склад и диагностика. Продажи — собственные клиенты и выдачи. Финансы — операции и отчёты. Наблюдатель — просмотр без финансов.</div>
    <Load state={state}>{data => <Table rows={data.items} columns={[
      { title: 'Сотрудник', render: a => <>{a.username}{a.id === me.id ? ' · вы' : ''}<small className="mono">{a.id}</small></> },
      { title: 'Роль', render: a => label(a.role) }, { title: 'Статус', render: a => <State value={a.status || 'active'}/> },
      { title: 'Действия', render: a => <Button onClick={() => edit(a)}>Права / пароль</Button> },
    ]}/>}</Load></>;
}
function SettingsView() {
  const { open } = useOffice(), state = useLoad('/notification-settings');
  return <Load state={state}>{data => <section className="panel"><h2>Уведомления</h2><dl className="settings-list"><dt>Проверки и уведомления</dt><dd>{data.enabled ? 'Включены' : 'Выключены'}</dd>
    <dt>Предупреждать об окончании за</dt><dd>{data.expiry_days} дней</dd><dt>Роутер без связи дольше</dt><dd>{data.offline_minutes} минут</dd>
    <dt>Telegram администратора</dt><dd>{data.telegram_admin_id || 'Не настроен'}</dd><dt>Сообщения клиентам</dt><dd>{data.customer_notifications ? 'Включены' : 'Выключены'}</dd></dl>
    <Button kind="primary" onClick={() => open('Настройки уведомлений', [
      { name: 'enabled', label: 'Включить уведомления', type: 'checkbox' }, { name: 'expiry_days', label: 'Дней до окончания', type: 'number', min: 1, max: 30, required: true },
      { name: 'offline_minutes', label: 'Минут без связи', type: 'number', min: 5, max: 10080, required: true },
      { name: 'telegram_admin_id', label: 'Telegram chat ID администратора', help: 'Бот должен иметь доступ к этому чату.' },
      { name: 'customer_notifications', label: 'Отправлять клиентам сообщения об окончании и сбоях продления', type: 'checkbox' },
    ], input => write('/notification-settings', { ...input, telegram_admin_id: input.telegram_admin_id || null }), data,
    'Без Telegram chat ID уведомления остаются внутри кабинета. Сообщения клиентам отправляются только после включения этой настройки.')}>Изменить настройки</Button>
  </section>}</Load>;
}
function Updates() {
  const { me, open } = useOffice(), state = useLoad('/ota', true);
  const [selection, setSelection] = useState('');
  return <Load state={state}>{data => <><div className="hint">Доступны подписанные обновления TeaVPN runtime для совместимых роутеров. Полная прошивка OpenWrt выполняется через станцию подготовки.</div>
    {can(me, 'routers.ota') && <div className="actions"><Button onClick={() => open('Зарегистрировать подписанный выпуск', [{ name: 'release_id', label: 'ID выпуска на сервере', required: true }], input => write('/ota/releases', { reason: input.reason, release: { release_id: input.release_id } }))}>Добавить выпуск</Button>
      <Button kind="primary" onClick={() => open('Массовое обновление runtime', [
        { name: 'release_id', label: 'Выпуск', type: 'select', required: true, options: data.releases.releases.map(r => ({ value: r.release_id || r.id, label: r.release_id || r.id })) },
        { name: 'router_ids', label: 'ID роутеров, по одному на строку', type: 'textarea', required: true },
        { name: 'channel', label: 'Канал', type: 'select', required: true, options: options(['pilot', 'stable']) },
        { name: 'pause_after_failures', label: 'Приостановить после ошибок', type: 'number', min: 1, max: 100, required: true },
      ], input => write('/ota/campaigns', { reason: input.reason, campaign: { release_id: input.release_id,
        router_ids: input.router_ids.split('\n').map(s => s.trim()).filter(Boolean), channel: input.channel,
        pause_after_failures: input.pause_after_failures, idempotency_key: crypto.randomUUID() } }), { channel: 'pilot', pause_after_failures: 1 })}>Создать кампанию</Button></div>}
    <section className="panel"><h3>Выпуски</h3><Table rows={data.releases.releases} columns={[
      { title: 'Выпуск', render: r => r.release_id || r.id }, { title: 'Версия', key: 'version' }, { title: 'Номер', key: 'sequence' },
    ]}/></section><section className="panel"><h3>Кампании обновления</h3><Table rows={data.campaigns.campaigns} columns={[
      { title: 'Кампания', key: 'id' }, { title: 'Выпуск', key: 'release_id' }, { title: 'Канал', render: c => label(c.channel) },
      { title: 'Статус', render: c => <State value={c.status}/> }, { title: 'Результаты', render: c => JSON.stringify(c.counts || c.stats || c.targets || {}) },
      { title: 'Действия', render: c => can(me, 'routers.ota') && c.status !== 'paused' ? <Button onClick={() => open('Приостановить обновление', [], input => write('/ota/campaigns/' + encoded(c.id) + '/pause', input))}>Приостановить</Button> : '—' },
    ]}/></section>
  </>}</Load>;
}

const NAV = [
  ['/brew', 'TEA BREW', Activity, 'brew.read'],
  ['/overview', 'Обзор', LayoutDashboard, 'overview'], ['/customers', 'Клиенты', Users, 'customers.read'],
  ['/subscriptions', 'Подписки', KeyRound, 'subscriptions.read'], ['/finance', 'Финансы', Wallet, 'finance.read'],
  ['/orders', 'Заказы и оплаты', ShoppingCart, 'finance.read'], ['/routers', 'Роутеры', Router, 'routers.read'],
  ['/stock', 'Склад', Boxes, 'routers.read'], ['/tickets', 'Поддержка', MessageSquare, 'tickets.read'],
  ['/events', 'Журнал событий', ScrollText, 'events.read'], ['/catalog', 'Тарифы и промокоды', Tags, 'catalog.read'],
  ['/partners', 'Партнёры', Handshake, 'partners.read'], ['/reports', 'Отчёты', ChartColumn, 'reports.read'],
  ['/updates', 'Обновления роутеров', Activity, 'routers.read'], ['/notifications', 'Уведомления', Bell, 'notifications.read'],
  ['/staff', 'Сотрудники', ShieldCheck, 'staff.read'], ['/settings', 'Настройки', Settings, 'settings.write'],
];
function InfoDialog({ value, close }) {
  const dialog = useRef(null);
  useEffect(() => { dialog.current.showModal(); }, []);
  return <dialog ref={dialog} className="dialog" onCancel={e => { e.preventDefault(); close(); }}><div className="dialog-head"><h2>{value.title}</h2><button className="icon-button" aria-label="Закрыть" onClick={close}><X/></button></div>{value.content}</dialog>;
}
function Login({ authenticated }) {
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), lock = useRef(false);
  async function submit(e) {
    e.preventDefault(); if (lock.current) return; lock.current = true; setBusy(true); setError('');
    const form = new FormData(e.currentTarget);
    try { await login(form.get('username'), form.get('password')); await authenticated(); }
    catch (e) { setToken(null); setError(e.message); } finally { lock.current = false; setBusy(false); }
  }
  return <main className="login"><div className="login-art" aria-hidden="true"><div className="tea-mark">[ tea ]</div><span>PRIVATE NETWORK<br/>OPERATIONS CONSOLE</span><pre>{'┌────────────────────┐\n│  ●  SECURE ACCESS  │\n└────────────────────┘'}</pre></div>
    <form onSubmit={submit} className="login-form"><span className="eyebrow">TEAVPN / УПРАВЛЕНИЕ</span><h1>Вход в кабинет</h1><p className="muted">Используйте учётную запись администратора TeaVPN.</p><ErrorBox>{error}</ErrorBox>
      <label htmlFor="username">Логин</label><input id="username" name="username" autoComplete="username" required disabled={busy}/>
      <label htmlFor="password">Пароль</label><input id="password" name="password" type="password" autoComplete="current-password" required disabled={busy}/>
      <Button kind="primary" disabled={busy} type="submit">{busy ? 'Проверяем доступ…' : 'Войти'}</Button><a className="text-link" href="/">На сайт TeaVPN</a>
    </form></main>;
}
function App() {
  const [me, setMe] = useState(null), [loading, setLoading] = useState(!!getToken()), [authError, setAuthError] = useState('');
  const [route, setRoute] = useState(location.hash.slice(1) || '/overview'), [revision, setRevision] = useState(0);
  const [modal, setModal] = useState(null), [info, setInfo] = useState(null), [notice, setNotice] = useState(null), [mobile, setMobile] = useState(false);
  async function authenticate() { const value = await api('/me'); setMe(value); setAuthError(''); }
  const refresh = () => setRevision(r => r + 1);
  function toast(message, error = false) { setNotice({ message, error }); }
  const open = (title, fields, submit, initial = {}, note = '') => { setInfo(null); setModal({ title, fields, submit, initial, note, id: crypto.randomUUID() }); };
  const show = (title, content) => { setInfo({ title, content, id: crypto.randomUUID() }); };
  function logout() { setToken(null); setMe(null); setModal(null); setInfo(null); }
  useEffect(() => {
    const hash = () => { setRoute(location.hash.slice(1) || '/overview'); setMobile(false); };
    window.addEventListener('hashchange', hash); window.addEventListener('office-logout', logout);
    if (getToken()) authenticate().catch(e => { if (getToken()) setAuthError(e.message); }).finally(() => setLoading(false));
    return () => { window.removeEventListener('hashchange', hash); window.removeEventListener('office-logout', logout); };
  }, []);
  useEffect(() => { if (notice) { const timer = setTimeout(() => setNotice(null), 7000); return () => clearTimeout(timer); } }, [notice]);
  if (loading) return <div className="loading" role="status">Проверяем доступ…</div>;
  if (!me) return <>{authError && <div className="error">{authError}<Button onClick={() => { logout(); setAuthError(''); }}>Войти заново</Button></div>}<Login authenticated={authenticate}/></>;
  const [section, encodedId] = route.replace(/^\//, '').split('/');
  let id; try { id = encodedId ? decodeURIComponent(encodedId) : ''; } catch { id = ''; }
  const active = NAV.find(([path]) => path === '/' + section), title = active?.[1] || 'Страница не найдена';
  const screens = { overview: <Overview/>, customers: id ? <CustomerDetail id={id}/> : <Customers/>,
    subscriptions: id ? <SubscriptionDetail id={id}/> : <Subscriptions/>, finance: <Finance/>, orders: <Orders/>,
    routers: id ? <RouterDetail id={id}/> : <Routers/>, stock: <Stock/>, tickets: <Tickets/>, events: <Events/>,
    catalog: <Catalog/>, partners: <Partners/>, reports: <Reports/>, notifications: <Notifications/>, staff: <Staff/>, settings: <SettingsView/>, updates: <Updates/>, brew: <BrewConsole revision={revision} refresh={refresh}/> };
  return <Context.Provider value={{ me, revision, refresh, open, show, toast }}><div className="office">
    <aside className={'sidebar ' + (mobile ? 'mobile-open' : '')}><a className="brand" href="#/overview"><span className="brand-logo">[ t ]</span><div><strong>TeaVPN</strong><small>Кабинет управления</small></div></a>
      <nav aria-label="Разделы кабинета">{NAV.filter(([, , , permission]) => can(me, permission)).map(([path, text, Icon]) => <a href={'#' + path} key={path} className={path === '/' + section ? 'active' : ''} aria-current={path === '/' + section ? 'page' : undefined}><Icon size={17}/>{text}</a>)}</nav>
      <div className="sidebar-bottom">{me.role === 'superadmin' && <a className="text-link" href="/admin/infrastructure/">VPN-инфраструктура <ChevronRight size={14}/></a>}<a className="text-link" href="/">Сайт TeaVPN <ChevronRight size={14}/></a><span className="server-status"><i/> OFFICE / МСК</span></div></aside>
    <div className="workspace"><header className="topbar"><button className="icon-button mobile-menu" aria-label="Меню" onClick={() => setMobile(v => !v)}><Menu/></button><div className="breadcrumb">TeaVPN <span>/</span> <strong>{title}</strong></div><div className="account"><span>{me.username}<small>{label(me.role)}</small></span><button className="icon-button" aria-label="Обновить данные" onClick={refresh}><RefreshCw size={17}/></button><button className="icon-button" aria-label="Выйти" onClick={logout}><LogOut size={17}/></button></div></header>
      <main className="content" key={route}><div className="page-title"><span className="eyebrow">УПРАВЛЕНИЕ СЕРВИСОМ</span><h1>{title}</h1></div>{active && can(me, active[3]) ? screens[section] : <Empty>У вас нет доступа к этому разделу.</Empty>}</main>
      <footer>TeaVPN · Данные сервиса · Время по Москве</footer></div></div>
    {modal && <FormDialog key={modal.id} modal={modal} onClose={() => setModal(null)} onSaved={() => { setModal(null); refresh(); toast('Изменения сохранены'); }}/>}
    {info && <InfoDialog key={info.id} value={info} close={() => setInfo(null)}/>}
    {notice && <div className={'toast ' + (notice.error ? 'error' : '')} role="status">{notice.message}<button aria-label="Закрыть уведомление" onClick={() => setNotice(null)}><X size={16}/></button></div>}
  </Context.Provider>;
}
createRoot(document.getElementById('root')).render(<App/>);
