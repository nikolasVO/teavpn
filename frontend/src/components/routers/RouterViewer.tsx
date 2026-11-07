import { useEffect, useId, useRef, useState } from 'react';
import type { AsciiRouterControls } from '../ascii/createAsciiRouter';
import type { RouterVariant } from './RouterModel';
import '../ascii/ascii-router.css';

interface RouterViewerProps {
  variant: RouterVariant;
  className?: string;
  interactive?: boolean;
  autoRotate?: boolean;
}

const FALLBACK_MAX = String.raw`
       |:|                              |:|
       |#|                              |#|
       |#|                              |#|
       |#|                              |#|
       |#|                              |#|
       |#|                              |#|
       |#|                              |#|
       |#|                              |#|
       |#|______________________________|#|
       /::::::: : : : : : : : : :::::::::/|
      /::::::: : : : : : : : : :::::::::/ |
     /::::::::::::::::::::::::::::::::/  |
    /********************************/  /
    |%%%%%%@%%%%%%%%%%%%%%%%% . . . %| /
    |################################|/
      ==                          ==
`;

const FALLBACK_ULTRA = String.raw`
    |:|       |:|                  |:|       |:|
    |#|       |#|                  |#|       |#|
    |#|       |#|                  |#|       |#|
    |#|       |#|                  |#|       |#|
    |#|       |#|                  |#|       |#|
    |#|       |#|                  |#|       |#|
    |#|       |#|                  |#|       |#|
    |#|       |#|                  |#|       |#|
    |#|_______|#|__________________|#|_______|#|
    /:::::::::: : : : : : : : : :::::::::::::/|
   /:::::::::: : : : : : : : : :::::::::::::/ |
  /****************************************/ /
  |%%%%%%%%%%%%%%%%%%%%%%%%%%%%%% . . . %%%|/
    ==                                  ==
`;

export function RouterViewer({ variant, className = '', interactive = true, autoRotate = true }: RouterViewerProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const controlsRef = useRef<AsciiRouterControls | null>(null);
  const [ready, setReady] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [paused, setPaused] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const latest = useRef({ variant, autoRotate });
  latest.current = { variant, autoRotate: autoRotate && !paused };
  const instructionsId = useId();

  useEffect(() => {
    const query = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(query.matches);
    update();
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);

  useEffect(() => {
    const host = hostRef.current;
    const canvas = canvasRef.current;
    if (!host || !canvas) return;
    let cancelled = false;
    let started = false;
    setReady(false);
    setUnavailable(false);
    setSwitching(false);
    const showFallback = () => {
      if (!cancelled) { setReady(false); setSwitching(false); setUnavailable(true); }
    };
    const start = () => {
      if (started || cancelled) return;
      started = true;
      import('../ascii/createAsciiRouter').then(({ createAsciiRouter }) => {
        if (cancelled) return;
        try {
          controlsRef.current = createAsciiRouter({
            host,
            canvas,
            variant: latest.current.variant,
            autoRotate: latest.current.autoRotate,
            interactive,
            onReady: () => { if (!cancelled) setReady(true); },
            onTransition: (active) => { if (!cancelled) setSwitching(active); },
            onUnavailable: showFallback,
          });
        } catch {
          showFallback();
        }
      }).catch(showFallback);
    };
    const observer = typeof IntersectionObserver !== 'undefined'
      ? new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { start(); observer?.disconnect(); } }, { rootMargin: '180px' })
      : null;
    if (observer) observer.observe(host);
    else start();
    return () => {
      cancelled = true;
      observer?.disconnect();
      controlsRef.current?.dispose();
      controlsRef.current = null;
    };
  }, [interactive]);

  useEffect(() => { controlsRef.current?.setVariant(variant); }, [variant]);
  useEffect(() => { controlsRef.current?.setAutoRotate(autoRotate && !paused); }, [autoRotate, paused]);

  return (
    <div className={`ascii-router ${className}`} data-testid="ascii-router" data-renderer={ready ? 'webgl-ascii' : 'fallback'} data-variant={variant} data-interactive={interactive} data-switching={switching}>
      <div className="ascii-router__viewport" ref={hostRef}>
        <div className="ascii-router__registration" aria-hidden="true"><span>+</span><span>+</span><span>+</span><span>+</span></div>
        <canvas
          ref={canvasRef}
          className={`ascii-router__canvas ${ready ? 'is-ready' : ''}`}
          role="img"
          aria-hidden={!ready}
          aria-label={`Интерактивная трёхмерная ASCII-модель TeaVPN Router ${variant.toUpperCase()}`}
          aria-describedby={interactive ? instructionsId : undefined}
          tabIndex={interactive && ready ? 0 : -1}
          onKeyDown={(event) => {
            if (!interactive) return;
            const rotations: Record<string, [number, number]> = { ArrowLeft: [-0.16, 0], ArrowRight: [0.16, 0], ArrowUp: [0, -0.08], ArrowDown: [0, 0.08] };
            if (rotations[event.key]) {
              event.preventDefault();
              controlsRef.current?.rotate(...rotations[event.key]);
            } else if (event.key === 'Home' || event.key.toLowerCase() === 'r') {
              event.preventDefault();
              controlsRef.current?.reset();
            }
          }}
        />
        {!ready && <pre className="ascii-router__fallback" role="img" aria-label={`ASCII-модель TeaVPN Router ${variant.toUpperCase()}`}>{variant === 'ultra' ? FALLBACK_ULTRA : FALLBACK_MAX}</pre>}
        <div className="ascii-router__telemetry" aria-hidden="true"><span>ROUTER {variant.toUpperCase()}</span><span>{switching ? 'СМЕНА МОДЕЛИ_' : ready ? 'ASCII / LIVE' : unavailable ? 'ASCII / STATIC' : 'ЗАГРУЗКА_'}</span></div>
        <span className="sr-only" role="status">{switching ? `Смена модели на ${variant.toUpperCase()}` : unavailable ? 'Статичная модель: WebGL недоступен.' : ''}</span>
      </div>
      {interactive && <div className="ascii-router__toolbar">
        <span id={instructionsId} className="ascii-router__hint"><span>DRAG TO ROTATE</span><span className="ascii-router__motion-status">{!ready ? ' / СТАТИКА' : paused || reducedMotion || !autoRotate ? ' / ВРУЧНУЮ' : ' / АВТО'}</span><span className="sr-only">. Вращайте мышью, пальцем или клавишами со стрелками. Home — сброс.</span></span>
        <div className="ascii-router__actions">
          <button type="button" aria-label="Повернуть роутер влево" disabled={!ready} onClick={() => controlsRef.current?.rotate(-0.3)}>←</button>
          <button type="button" aria-label="Повернуть роутер вправо" disabled={!ready} onClick={() => controlsRef.current?.rotate(0.3)}>→</button>
          <button type="button" aria-label="Сбросить положение роутера" disabled={!ready} onClick={() => controlsRef.current?.reset()}>R</button>
          {autoRotate && <button type="button" aria-label={reducedMotion ? 'Автовращение отключено: уменьшение движения' : paused ? 'Включить вращение' : 'Остановить вращение'} aria-pressed={paused || reducedMotion} disabled={!ready || reducedMotion} onClick={() => setPaused((value) => !value)}>{paused || reducedMotion ? '▶' : 'Ⅱ'}</button>}
        </div>
      </div>}
    </div>
  );
}
