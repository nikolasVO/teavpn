import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { Seo } from '@/components/common/Seo';
import { AuthFrame } from '@/components/auth/AuthFrame';
import { BotLogin } from '@/components/auth/TelegramLogins';
import { GoogleLogin } from '@/components/auth/GoogleLogin';
import { EmailLogin } from '@/components/auth/EmailLogin';
import { useAuth } from '@/contexts/AuthContext';
import { useDemoMode } from '@/contexts/DemoModeContext';
import { authProviders } from '@/services/auth/google';
import type { AuthSession } from '@/types';

export default function LoginPage() {
  const [view, setView] = useState<'choose' | 'bot' | 'email' | 'google'>('choose');
  const [googleEnabled, setGoogleEnabled] = useState(false);
  const [providersLoading, setProvidersLoading] = useState(true);
  const heading = useRef<HTMLHeadingElement>(null);
  const [params] = useSearchParams(); const navigate = useNavigate();
  const { session, signIn } = useAuth(); const { demoMode } = useDemoMode();
  const requested = params.get('redirect') || '';
  const redirect = requested.startsWith('/') && !requested.startsWith('//') && !requested.includes('\\') && !/^\/login(?:[/?#]|$)/.test(requested) ? requested : '/dashboard';
  const done = useCallback((next: AuthSession) => { signIn(next); navigate(redirect, { replace: true }); }, [signIn, navigate, redirect]);
  useEffect(() => { let alive = true; authProviders().then(value => { if (alive) setGoogleEnabled(value.google.enabled); }).catch(() => undefined).finally(() => { if (alive) setProvidersLoading(false); }); return () => { alive = false; }; }, []);
  useEffect(() => { if (view !== 'choose') heading.current?.focus(); }, [view]);
  if (session) return <Navigate to={redirect} replace />;
  return <AuthFrame><Seo title="Вход в аккаунт" path="/login" description="Ваш аккаунт TeaVPN: подписки, устройства и домашняя сеть." noindex />
    <div data-testid="login-page">
      <div className="auth-card-top"><span className="terminal-kicker">{view === 'choose' ? 'ACCOUNT / SIGN IN' : `SIGN IN / ${view === 'bot' ? 'TELEGRAM' : view.toUpperCase()}`}</span><span className="auth-step">{view === 'choose' ? '01' : '02'} / 02</span></div>
      <h1 ref={heading} tabIndex={-1}>{view === 'choose' ? 'С возвращением' : view === 'bot' ? 'Один шаг в Telegram' : view === 'google' ? 'Войти через Google' : 'Войти по email'}<span className="terminal-cursor" aria-hidden="true">_</span></h1>
      <p className="auth-subtitle">{view === 'choose' ? 'Войдите, чтобы управлять своей сетью.' : view === 'email' ? 'Используйте email и пароль вашего аккаунта.' : 'Ваши подписки и устройства останутся на месте.'}</p>
      {demoMode && <p className="terminal-notice" data-testid="login-demo-notice">ПРЕВЬЮ / Демо-сессия без доступа к VPN.</p>}
      {view === 'choose' && <div className="auth-methods">
        <button className="auth-provider auth-provider--primary" onClick={() => setView('bot')} data-testid="login-method-bot"><span className="auth-provider-symbol" aria-hidden="true">↗</span><span>Продолжить с Telegram<small>Подтвердите вход в нашем боте</small></span><span aria-hidden="true">→</span></button>
        <button className="auth-provider" onClick={() => setView('google')} disabled={!demoMode && !googleEnabled} data-testid="login-method-google"><span className="auth-provider-symbol" aria-hidden="true">G</span><span>Продолжить с Google<small>{!demoMode && !googleEnabled ? providersLoading ? 'Проверяем доступность…' : 'Скоро появится' : 'Выберите свой Google-аккаунт'}</small></span><span aria-hidden="true">→</span></button>
        <div className="auth-divider"><span>или</span></div>
        <button className="auth-provider auth-provider--email" onClick={() => setView('email')} data-testid="login-method-email"><span className="auth-provider-symbol" aria-hidden="true">@</span><span>Войти по email</span><span aria-hidden="true">→</span></button>
      </div>}
      {view === 'bot' && <BotLogin onDone={done} />}
      {view === 'email' && <EmailLogin onDone={done} />}
      {view === 'google' && <GoogleLogin onDone={done} />}
      {view !== 'choose' && <button className="auth-back" onClick={() => { setView('choose'); requestAnimationFrame(() => heading.current?.focus()); }} data-testid="login-back-button">← Другой способ входа</button>}
      <p className="auth-help">Не получается войти? <Link to="/help">Поможем ↗</Link></p>
    </div>
  </AuthFrame>;
}
