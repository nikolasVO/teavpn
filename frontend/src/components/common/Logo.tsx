import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { VPN_BRAND } from "@/config/brand";
import { seasonalSiteLogo, seasonFor } from "@/config/seasons";
import { cn } from "@/lib/utils";

const seasonalVars = (): CSSProperties | undefined => {
  if (!seasonalSiteLogo) return undefined;
  const s = seasonFor();
  if (s.id === "default") return undefined;
  return { "--logo-tile": s.logo[0] } as CSSProperties;
};

// Пауза анимации, когда логотип вне экрана
function useOffscreen(enabled: boolean) {
  const ref = useRef<SVGSVGElement>(null);
  const [off, setOff] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!enabled || !el || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(([e]) => setOff(!e.isIntersecting));
    io.observe(el);
    return () => io.disconnect();
  }, [enabled]);
  return { ref, off };
}

// Чашка чая (пар = волны Wi-Fi) в лаймовой плитке; variant="ink" — тёмная плитка с лаймовой чашкой
export function LogoMark({ className, animated = false, variant = "lime" }: { className?: string; animated?: boolean; variant?: "lime" | "ink" }) {
  const { ref, off } = useOffscreen(animated);
  const tile = variant === "ink" ? "var(--logo-ink)" : "var(--logo-tile)";
  const ink = variant === "ink" ? "var(--logo-tile)" : "var(--logo-ink)";
  return (
    <svg
      ref={ref}
      viewBox="0 0 32 32"
      className={cn("size-8 shrink-0", animated && "logo-animated", className)}
      style={seasonalVars()}
      data-paused={animated && off ? "true" : undefined}
      data-variant={variant}
      aria-hidden="true"
      data-testid="logo-mark"
    >
      <rect width="32" height="32" rx="9.5" fill={tile} />
      <g transform="translate(5.1 4.3) scale(0.68)">
        <g transform="translate(0 -1)">
          <g className="logo-steam" fill="none" stroke={ink} strokeWidth="2.9" strokeLinecap="round">
            <path d="M10.8 13.3a4.5 4.5 0 0 1 6.4 0" />
            <path d="M7.6 10.1a9 9 0 0 1 12.8 0" />
          </g>
          <path d="M5 17.5h18v2.5a8.5 8.5 0 0 1-8.5 8.5h-1A8.5 8.5 0 0 1 5 20z" fill={ink} />
          <path d="M23 19.3h1.4a2.9 2.9 0 0 1 0 5.8H22.4" fill="none" stroke={ink} strokeWidth="2.5" strokeLinecap="round" />
        </g>
      </g>
    </svg>
  );
}

export function Wordmark({ className }: { className?: string }) {
  return (
    <span data-testid="brand-name" className={cn("whitespace-nowrap font-sans text-[17px] font-bold tracking-tight", className)}>
      {VPN_BRAND}
    </span>
  );
}

interface LogoProps {
  className?: string;
  variant?: "full" | "icon";
  animated?: boolean;
  to?: string;
}

export function Logo({ className, variant = "full", animated = false, to = "/" }: LogoProps) {
  return (
    <Link to={to} data-testid="header-logo-link" className={cn("group flex items-center gap-2.5", className)} aria-label={`${VPN_BRAND} — на главную`}>
      <LogoMark animated={animated} />
      {variant === "full" && <Wordmark />}
    </Link>
  );
}
