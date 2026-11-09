import { apiRequest } from '../api/http';
import { ApiError } from '../errors';
import { pkceChallenge } from './ApiAuthProvider';
import type { GoogleCredential } from '@/types';

export interface AuthProviders { telegram: { enabled: boolean }; google: { enabled: boolean } }
export const authProviders = () => apiRequest<AuthProviders>('/auth/providers', {}, false);
export async function beginGoogle(link = false) {
  const verifier = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32)))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const result = await apiRequest<{ request_id: string; client_id: string; nonce: string; expires_at: string }>(
    link ? '/auth/google/link/start' : '/auth/google/start',
    { method: 'POST', body: JSON.stringify({ code_challenge: await pkceChallenge(verifier) }) }, link);
  if (!/^gga_[A-Za-z0-9_-]{24}$/.test(result.request_id) || !/^\d+-[A-Za-z0-9_-]+\.apps\.googleusercontent\.com$/.test(result.client_id)
      || !/^[A-Za-z0-9_-]{43}$/.test(result.nonce) || !(Date.parse(result.expires_at) > Date.now())) throw new ApiError('Не удалось подготовить вход Google', 502);
  return { ...result, verifier };
}
export const linkGoogle = (input: GoogleCredential) => apiRequest<{ linked: boolean }>('/auth/google/link/complete', { method: 'POST', body: JSON.stringify(input) });

interface GoogleSDK {
  initialize(config: { client_id: string; nonce: string; auto_select: boolean; ux_mode: string; callback: (response: { credential: string }) => void }): void;
  renderButton(element: HTMLElement, options: { type: string; theme: string; size: string; shape: string; text: string; locale: string; width: number }): void;
  cancel(): void;
}
let loading: Promise<GoogleSDK> | null = null;
export function loadGoogle(): Promise<GoogleSDK> {
  const sdk = () => (window as unknown as { google?: { accounts?: { id?: GoogleSDK } } }).google?.accounts?.id;
  if (sdk()) return Promise.resolve(sdk()!);
  if (!loading) loading = new Promise<GoogleSDK>((resolve, reject) => {
    const script = document.createElement('script');
    const timeout = window.setTimeout(() => { script.remove(); reject(new Error('Google не отвечает. Попробуйте ещё раз или выберите Telegram.')); }, 15000);
    script.src = 'https://accounts.google.com/gsi/client'; script.async = true; script.defer = true;
    script.onload = () => { window.clearTimeout(timeout); sdk() ? resolve(sdk()!) : reject(new Error('Не удалось загрузить Google')); };
    script.onerror = () => { window.clearTimeout(timeout); script.remove(); reject(new Error('Google недоступен. Проверьте подключение или выберите Telegram.')); };
    document.head.appendChild(script);
  }).catch(error => { loading = null; throw error; });
  return loading;
}
