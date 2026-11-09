import { RouterArt } from './TerminalArt';

/** The desktop shell is offline. Read-only rows never imply router access. */
export function RouterScreen({ language }: { language: 'ru' | 'en' }) {
  const t = (ru: string, en: string) => language === 'ru' ? ru : en;
  const rows = [
    [t('VPN на роутере', 'Router VPN'), t('Состояние недоступно', 'Status unavailable')],
    [t('Страна роутера', 'Router region'), t('Нет данных устройства', 'No device data')],
    [t('Исключения', 'Exceptions'), t('Управление не подключено', 'Management is not connected')],
    ['Wi-Fi', t('Состояние недоступно', 'Status unavailable')],
  ];
  return <div className="router-layout" data-testid="router.screen">
    <section className="router-visual"><span className="section-heading">{t('// ДОМАШНЯЯ СЕТЬ', '// HOME NETWORK')}</span><RouterArt /><span className="terminal-status">[ {t('НЕТ ПОДКЛЮЧЕНИЯ', 'NOT CONNECTED')} ]</span></section>
    <section className="router-details"><div className="notice" role="status"><div><strong>{t('Доступ к роутеру не подключён', 'Router access is not connected')}</strong><p>{t('Настольная версия работает без API аккаунта. Состояние роутера, его регион и Wi-Fi здесь пока недоступны.', 'The desktop version runs without an account API. Router status, region and Wi-Fi are unavailable here.')}</p></div></div>
      <dl className="router-fields">{rows.map(([label, value]) => <div className="router-field" key={label}><dt>{label}</dt><dd>{value}<span aria-hidden="true">—</span></dd></div>)}</dl>
    </section>
  </div>;
}
