import { useEffect, useRef, useState } from 'react';
import type { AsciiSurfaceRenderer } from '../ascii/AsciiSurfaceRenderer';
import { DeviceSketch } from './DeviceSketch';

const LOOP_MS = 18_000;

/** Decorative 3D only: no pointer listeners, focus targets or camera controls. */
export function DeviceConstellation() {
  const host = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const container = host.current!;
    const surface = canvas.current!;
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    let renderer: AsciiSurfaceRenderer | undefined;
    let animate: ((phase: number) => void) | undefined;
    let disposed = false, loading = false, failed = false, visible = false;
    let raf = 0, lastPaint = 0, elapsed = 0, frames = 0;
    const canPlay = () => visible && !document.hidden && !motion.matches && !failed;
    function paint() {
      if (!renderer || failed) return;
      const phase = elapsed / LOOP_MS * Math.PI * 2;
      animate?.(phase);
      try { renderer.draw(-.35 + Math.sin(phase) * .30, -.035); }
      catch { unavailable(); return; }
      surface.dataset.frame = String(++frames);
    }
    function tick(now: number) {
      raf = 0;
      if (disposed) return;
      if (!canPlay()) { sync(); return; }
      if (!lastPaint || now - lastPaint >= 1000 / 30) {
        if (lastPaint) elapsed = (elapsed + Math.min(now - lastPaint, 100)) % LOOP_MS;
        lastPaint = now;
        paint();
      }
      if (canPlay()) raf = requestAnimationFrame(tick);
    }
    function sync() {
      cancelAnimationFrame(raf);
      raf = 0;
      lastPaint = 0;
      surface.dataset.motion = failed ? 'fallback' : motion.matches ? 'reduced' : canPlay() ? 'playing' : 'paused';
      if (renderer && canPlay()) raf = requestAnimationFrame(tick);
    }
    function resize() {
      if (!renderer || failed || disposed) return;
      const bounds = container.getBoundingClientRect();
      if (!bounds.width || !bounds.height) return;
      renderer.resize(bounds.width, bounds.height, document.documentElement.classList.contains('dark'));
      paint();
    }
    function contextLost(event: Event) {
      event.preventDefault();
      unavailable();
    }
    function unavailable() {
      failed = true;
      sync();
      renderer?.webglCanvas.removeEventListener('webglcontextlost', contextLost);
      renderer?.dispose();
      setReady(false);
    }
    async function init() {
      if (loading || renderer || failed) return;
      loading = true;
      try {
        const [{ AsciiSurfaceRenderer }, { createDeviceModels }, { disposeRouterModel }] = await Promise.all([
          import('../ascii/AsciiSurfaceRenderer'), import('../ascii/DeviceModels'), import('../routers/RouterModel'),
        ]);
        if (disposed) return;
        const models = createDeviceModels();
        try { renderer = new AsciiSurfaceRenderer(surface, models.root); }
        catch (error) { disposeRouterModel(models.root); throw error; }
        animate = models.animate;
        renderer.webglCanvas.addEventListener('webglcontextlost', contextLost);
        resize();
        if (!failed) setReady(true);
        sync();
        document.fonts.ready.then(() => { if (!disposed) resize(); });
      } catch {
        if (!disposed) unavailable();
      }
    }
    const intersection = new IntersectionObserver(entries => {
      visible = entries[0].isIntersecting;
      if (visible) void init();
      sync();
    });
    const size = new ResizeObserver(resize);
    const theme = new MutationObserver(resize);
    intersection.observe(container);
    size.observe(container);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
    motion.addEventListener('change', sync);
    document.addEventListener('visibilitychange', sync);
    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      intersection.disconnect(); size.disconnect(); theme.disconnect();
      motion.removeEventListener('change', sync);
      document.removeEventListener('visibilitychange', sync);
      renderer?.webglCanvas.removeEventListener('webglcontextlost', contextLost);
      renderer?.dispose();
    };
  }, []);
  return <div ref={host} className="device-constellation" data-ready={ready} aria-hidden="true">
    <div className="device-scene-grid" />
    {!ready && <DeviceSketch />}
    <canvas ref={canvas} className="device-scene-canvas" />
    <span className="device-scene-mark">[ + ]</span>
  </div>;
}
