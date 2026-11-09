import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { AuthFrame } from '@/components/auth/AuthFrame';
import { Seo } from '@/components/common/Seo';
import { useTheme } from '@/contexts/ThemeContext';
import { apiRequest } from '@/services/api/http';
import { loadGoogle } from '@/services/auth/google';

interface AppRequest { request_id: string; client_id: string; nonce: string; device_name: string; platform: string; expires_at: string; status: string; provider: string }

export default function AppLoginPage() {
  const { requestId = '' } = useParams(); const { theme } = useTheme();
  const [request, setRequest] = useState<AppRequest | null>(null);
  const [code, setCode] = useState(''); const [consent, setConsent] = useState(false);
  const [step, setStep] = useState<'code' | 'google' | 'done'>('code');
  const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  const [sdkReady, setSdkReady] = useState(false); const holder = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let alive = true;
    if (!/^mga_[A-Za-z0-9_-]{24}$/.test(requestId)) { setError('Откройте вход Google из приложения TeaVPN.'); return; }
    apiRequest<AppRequest>('/mobile/v1/auth/google/request/' + requestId, {}, false).then(value => {
      if (value.request_id !== requestId || value.provider !== 'google' || !/^\d+-[A-Za-z0-9_-]+\.apps\.googleusercontent\.com$/.test(value.client_id)
          || !/^[A-Za-z0-9_-]{43}$/.test(value.nonce) || !(Date.parse(value.expires_at) > Date.now())) throw new Error('Запрос недействителен. Начните вход заново в приложении.');
      if (alive) { setRequest(value); if (value.status === 'approved') setStep('done'); }
    }).catch(cause => { if (alive) setError(cause instanceof Error ? cause.message : 'Не удалось открыть запрос'); });
    return () => { alive = false; };
  }, [requestId]);
  useEffect(() => {
    if (step !== 'google' || !request) return;
    let alive = true; let submitted = false; setSdkReady(false);
    holder.current?.replaceChildren();
    loadGoogle().then(google => {
      if (!alive || !holder.current) return;
      google.initialize({ client_id: request.client_id, nonce: request.nonce, auto_select: false, ux_mode: 'popup', callback: async response => {
        if (!alive || submitted) return;
        submitted = true; setBusy(true); setError('');
        try {
          if (!(Date.parse(request.expires_at) > Date.now())) throw new Error('Время входа истекло. Начните заново в приложении.');
          const result = await apiRequest<{ confirmed: boolean }>('/mobile/v1/auth/google/confirm', {
            method: 'POST', body: JSON.stringify({ request_id: requestId, credential: response.credential, user_code: code, consent: true })
          }, false);
          if (result.confirmed !== true) throw new Error('Вход не подтверждён');
          if (alive) { setStep('done'); setBusy(false); }
        } catch (cause) { if (alive) { setError(cause instanceof Error ? cause.message : 'Не удалось подтвердить вход'); setBusy(false); } }
      }});
      google.renderButton(holder.current, { type: 'standard', theme: theme === 'dark' ? 'filled_black' : 'outline', size: 'large', shape: 'rectangular', text: 'continue_with', locale: 'ru', width: Math.min(360, holder.current.clientWidth) });
      setSdkReady(true);
    }).catch(cause => { if (alive) setError(cause instanceof Error ? cause.message : 'Google недоступен'); });
    return () => { alive = false; };
  }, [step, request, requestId, code, theme]);
  return <AuthFrame><Seo title="Вход в приложение" path="/app-login" description="Подтверждение входа в приложение TeaVPN через Google." noindex />
    <div data-testid="app-google-handoff"><span className="terminal-kicker">APP / GOOGLE SIGN IN</span>
      <h1>{step === 'done' ? 'Вход подтверждён' : 'Войти в приложение_'}</h1>
      {step === 'done' ? <div className="auth-success"><span className="auth-success-mark">[ ✓ ]</span><p>Вернитесь в приложение TeaVPN. Оно завершит вход автоматически.</p></div> : <>
        <p className="auth-subtitle">Подтвердите вход на своём устройстве через Google.</p>
        {request && <><div className="auth-device"><span>Устройство для входа</span><strong>{request.device_name}</strong><span>{request.platform}</span></div>
          {step === 'code' ? <form className="terminal-form" onSubmit={event => { event.preventDefault(); if (consent && /^[A-F0-9]{4}-[A-F0-9]{4}$/.test(code)) { setError(''); setStep('google'); } }}>
            <label htmlFor="app-login-code">Код из приложения TeaVPN<input id="app-login-code" value={code} onChange={event => setCode(event.target.value.toUpperCase().trim())} placeholder="ABCD-1234" maxLength={9} autoComplete="off" spellCheck={false} /></label>
            <label className="auth-consent"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} /><span>Это моё устройство. Разрешаю вход в мой аккаунт TeaVPN.</span></label>
            <button className="terminal-button" disabled={!consent || !/^[A-F0-9]{4}-[A-F0-9]{4}$/.test(code)}>ПРОДОЛЖИТЬ ↗</button>
          </form> : <div className="terminal-form"><div ref={holder} className="auth-google-button" />{(!sdkReady || busy) && <p className="auth-progress" role="status">{busy ? 'Подтверждаем вход…' : 'Загружаем Google…'}</p>}
            <button className="auth-back" disabled={busy} onClick={() => { setStep('code'); setError(''); }}>← Проверить код / повторить</button></div>}
        </>}
        {!request && !error && <p className="auth-progress" role="status">Открываем запрос…</p>}
      </>}
      {error && <p className="terminal-error" role="alert">{error}</p>}
      <p className="auth-help">Не получается войти? <Link to="/help">Помощь ↗</Link></p>
    </div>
  </AuthFrame>;
}
