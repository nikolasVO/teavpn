import type { RouterVariant } from '../routers/RouterModel';
import { AsciiSurfaceRenderer } from './AsciiSurfaceRenderer';
import { RouterMotion } from './routerMotion';

export interface AsciiRouterControls {
  setVariant: (variant: RouterVariant) => void;
  setAutoRotate: (enabled: boolean) => void;
  rotate: (deltaYaw: number, deltaPitch?: number) => void;
  reset: () => void;
  dispose: () => void;
}
interface Options {
  host: HTMLElement;
  canvas: HTMLCanvasElement;
  variant: RouterVariant;
  autoRotate: boolean;
  interactive: boolean;
  onReady: () => void;
  onUnavailable: () => void;
  onTransition?: (switching: boolean) => void;
}

/** Lifecycle and input only. Geometry, ASCII rasterisation and motion are isolated. */
export function createAsciiRouter(options: Options): AsciiRouterControls {
  const { host, canvas } = options;
  const surface = new AsciiSurfaceRenderer(canvas, options.variant);
  const motion = new RouterMotion();
  const media = window.matchMedia('(prefers-reduced-motion: reduce)');
  motion.autoRotate = options.autoRotate;
  motion.reducedMotion = media.matches;
  let visible = true, disposed = false, lost = false, dirty = true;
  let animationId = 0, lastFrame = 0, frame = 0;
  let pointer: number | null = null, lastX = 0, lastY = 0, pointerTime = 0;
  let currentVariant = options.variant, pendingVariant = options.variant;
  let transitionStart: number | null = null;
  let swapped = false;
  let resizePending = true;

  function schedule() {
    if (!animationId && !disposed && !lost && visible && !document.hidden) animationId = requestAnimationFrame(animate);
  }
  function resize() {
    if (disposed || lost) return;
    // Orientation, theme and font events can coincide. Rebuild the grid once
    // before the next visible frame, never while the model is off screen.
    resizePending = true;
    dirty = true;
    schedule();
  }
  function swap() {
    surface.setVariant(pendingVariant);
    currentVariant = pendingVariant;
    canvas.dataset.geometry = currentVariant;
    swapped = true;
  }
  function animate(time: number) {
    animationId = 0;
    if (disposed || lost || !visible || document.hidden) return;
    const delta = lastFrame ? Math.min((time - lastFrame) / 1000, .05) : 1 / 60;
    const switching = transitionStart !== null;
    if (dirty || switching || motion.moving) {
      try {
        if (resizePending) {
          const rect = host.getBoundingClientRect();
          if (rect.width <= 0 || rect.height <= 0) return;
          surface.resize(rect.width, rect.height, document.documentElement.classList.contains('dark'));
          resizePending = false;
        }
        motion.step(delta, time / 1000);
        let opacity = 1;
        if (transitionStart !== null) {
          const progress = Math.min((time - transitionStart) / 500, 1);
          if (progress >= .5 && !swapped) swap();
          opacity = Math.abs(progress * 2 - 1);
          if (progress === 1) { transitionStart = null; options.onTransition?.(false); }
        }
        surface.draw(motion.yaw, motion.pitch, opacity);
      }
      catch { unavailable(); return; }
      frame++;
      for (const element of [canvas, host, host.parentElement]) {
        if (!element) continue;
        element.dataset.frame = String(frame);
        element.dataset.yaw = motion.yaw.toFixed(4);
        element.dataset.pitch = motion.pitch.toFixed(4);
      }
      if (frame === 1) options.onReady();
      dirty = false;
    }
    lastFrame = time;
    if (transitionStart !== null || motion.moving || dirty) schedule();
  }
  function rotate(yaw: number, pitch = 0) {
    motion.nudge(yaw, pitch, performance.now() / 1000);
    dirty = true;
    schedule();
  }
  function down(event: PointerEvent) {
    if (!options.interactive || (event.pointerType === 'mouse' && event.button !== 0) || pointer !== null) return;
    pointer = event.pointerId;
    lastX = event.clientX; lastY = event.clientY; pointerTime = event.timeStamp;
    motion.begin();
    canvas.setPointerCapture(pointer);
    canvas.classList.add('is-dragging');
  }
  function move(event: PointerEvent) {
    if (pointer !== event.pointerId) return;
    const sensitivity = 5.5 / Math.max(host.clientWidth, 300);
    motion.drag((event.clientX - lastX) * sensitivity, (event.clientY - lastY) * sensitivity * .4, (event.timeStamp - pointerTime) / 1000);
    lastX = event.clientX; lastY = event.clientY; pointerTime = event.timeStamp;
    dirty = true;
    schedule();
  }
  function up(event: PointerEvent) {
    if (pointer !== event.pointerId) return;
    pointer = null;
    motion.release(performance.now() / 1000, event.type !== 'pointerup' || event.timeStamp - pointerTime > 100);
    if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
    canvas.classList.remove('is-dragging');
    lastFrame = 0;
    schedule();
  }
  function motionChanged() {
    motion.reducedMotion = media.matches;
    motion.stop();
    if (media.matches && transitionStart !== null) {
      swap(); transitionStart = null; options.onTransition?.(false);
    }
    dirty = true; lastFrame = 0; schedule();
  }
  function visibilityChanged() {
    lastFrame = 0;
    if (document.hidden) {
      if (pointer !== null) {
        const captured = pointer;
        pointer = null;
        motion.release(performance.now() / 1000, true);
        if (canvas.hasPointerCapture(captured)) canvas.releasePointerCapture(captured);
        canvas.classList.remove('is-dragging');
      }
      cancelAnimationFrame(animationId); animationId = 0;
    }
    else schedule();
  }
  function unavailable(event?: Event) {
    event?.preventDefault();
    if (disposed || lost) return;
    lost = true;
    transitionStart = null;
    cancelAnimationFrame(animationId); animationId = 0;
    surface.dispose();
    options.onTransition?.(false);
    options.onUnavailable();
  }
  const observer = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    lastFrame = 0;
    if (!visible) { cancelAnimationFrame(animationId); animationId = 0; }
    else schedule();
  }, { threshold: .01 });
  observer?.observe(host);
  const resizer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(resize);
  resizer?.observe(host);
  if (!resizer) window.addEventListener('resize', resize);
  const theme = new MutationObserver(resize);
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
  media.addEventListener('change', motionChanged);
  // A late webfont must refresh a paused/reduced-motion model too.
  void document.fonts?.ready.then(resize);
  document.addEventListener('visibilitychange', visibilityChanged);
  surface.webglCanvas.addEventListener('webglcontextlost', unavailable);
  canvas.addEventListener('pointerdown', down);
  canvas.addEventListener('pointermove', move);
  canvas.addEventListener('pointerup', up);
  canvas.addEventListener('pointercancel', up);
  canvas.addEventListener('lostpointercapture', up);
  canvas.dataset.geometry = currentVariant;
  resize();
  return {
    setVariant(next) {
      if (disposed || lost || pendingVariant === next) return;
      pendingVariant = next;
      if (media.matches) { swap(); dirty = true; }
      else { transitionStart = performance.now(); swapped = false; options.onTransition?.(true); }
      schedule();
    },
    setAutoRotate(enabled) {
      motion.autoRotate = enabled;
      if (!enabled) motion.stop();
      lastFrame = 0; schedule();
    },
    rotate,
    reset() { motion.reset(performance.now() / 1000); dirty = true; schedule(); },
    dispose() {
      disposed = true;
      cancelAnimationFrame(animationId);
      observer?.disconnect(); resizer?.disconnect(); theme.disconnect();
      window.removeEventListener('resize', resize);
      media.removeEventListener('change', motionChanged);
      document.removeEventListener('visibilitychange', visibilityChanged);
      surface.webglCanvas.removeEventListener('webglcontextlost', unavailable);
      canvas.removeEventListener('pointerdown', down);
      canvas.removeEventListener('pointermove', move);
      canvas.removeEventListener('pointerup', up);
      canvas.removeEventListener('pointercancel', up);
      canvas.removeEventListener('lostpointercapture', up);
      surface.dispose();
    },
  };
}
