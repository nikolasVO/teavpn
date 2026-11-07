import { Link } from 'react-router-dom';
import { cn } from '@/lib/utils';

export function LogoMark({ className }: { className?: string; animated?: boolean; variant?: 'lime' | 'ink' }) {
  return <span className={cn('terminal-logo-art', className)} aria-hidden="true" data-testid="logo-mark">{' ) )\n[___]ᵔ\n ---'}</span>;
}
export function Wordmark({ className }: { className?: string }) {
  return <span className={cn('terminal-wordmark', className)} data-testid="brand-name">VPN <em>TEA</em><span className="terminal-cursor">_</span></span>;
}
export function Logo({ className, variant = 'full', to = '/' }: { className?: string; variant?: 'full'|'icon'; animated?: boolean; to?: string }) {
  return <Link to={to} className={cn('terminal-logo',className)} aria-label="VPN TEA — на главную" data-testid="header-logo-link"><LogoMark />{variant === 'full' && <Wordmark />}</Link>;
}
