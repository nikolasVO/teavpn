import { useEffect, useRef, useState } from 'react';
import { useDemoMode } from '@/contexts/DemoModeContext';
import { useTheme } from '@/contexts/ThemeContext';
import { beginGoogle, linkGoogle, loadGoogle } from '@/services/auth/google';
import type { AuthSession } from '@/types';

export function GoogleLogin({ onDone, onLinked, link = false }: { onDone?: (session: AuthSession) => void; onLinked?: () => void; link?: boolean }) {
  const { auth, demoMode } = useDemoMode();
  const { theme } = useTheme();
  const holder = useRef<HTMLDivElement>(null);
  const callbacks = useRef({ onDone, onLinked }); callbacks.current = { onDone, onLinked };
  const [error, setError] = useState(''); const [status, setStatus] = useState('Загружаем Google…'); const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (demoMode) return;
    let alive = true; let submitting = false;
    setError(''); setStatus('Загружаем Google…');
    if (holder.current) holder.current.replaceChildren();
    Promise.all([beginGoogle(link), loadGoogle()]).then(([request, google]) => {
      if (!alive || !holder.current) return;
      google.initialize({ client_id: request.client_id, nonce: request.nonce, auto_select: false, ux_mode: 'popup', callback: async response => {
        if (!alive || submitting) return;
        submitting = true; setStatus('Проверяем аккаунт…'); setError('');
        try {
          if (!(Date.parse(request.expires_at) > Date.now())) throw new Error('Время входа истекло. Начните заново.');
          const input = { request_id: request.request_id, code_verifier: request.verifier, credential: response.credential };
          if (link) { const result = await linkGoogle(input); if (result.linked !== true) throw new Error('Связь с Google не подтверждена'); if (alive) callbacks.current.onLinked?.(); }
          else { const session = await auth.loginWithGoogle(input); if (alive) callbacks.current.onDone?.(session); }
          if (alive) setStatus(link ? 'Google привязан к вашему аккаунту.' : 'Вход выполнен.');
        } catch (cause) { if (alive) { setError(cause instanceof Error ? cause.message : 'Не удалось войти'); setStatus(''); } }
      }});
      google.renderButton(holder.current, { type: 'standard', theme: theme === 'dark' ? 'filled_black' : 'outline', size: 'large', shape: 'rectangular', text: 'continue_with', locale: 'ru', width: Math.min(360, holder.current.clientWidth) });
      setStatus('Выберите аккаунт в окне Google.');
    }).catch(cause => { if (alive) { setError(cause instanceof Error ? cause.message : 'Google недоступен'); setStatus(''); } });
    return () => { alive = false; };
  }, [auth, demoMode, link, theme, attempt]);
  if (demoMode) return <button className="terminal-button" onClick={() => auth.loginWithGoogle().then(session => onDone?.(session))}>GOOGLE / ПРЕВЬЮ ↗</button>;
  return <div className="terminal-form" data-testid="login-google-view">
    <p className="terminal-muted">{link ? 'Подтвердите Google, чтобы входить в этот же аккаунт TeaVPN.' : 'Подтвердите вход через ваш аккаунт Google.'}</p>
    <div ref={holder} className="auth-google-button" />
    {status && <p role="status" className="auth-progress">{status}</p>}
    {error && <><p role="alert" className="terminal-error">{error}</p><button className="terminal-button secondary" onClick={() => setAttempt(x => x + 1)}>ПОПРОБОВАТЬ ЕЩЁ РАЗ ↗</button></>}
  </div>;
}
