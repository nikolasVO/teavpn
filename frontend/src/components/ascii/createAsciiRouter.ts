import * as THREE from 'three';
import { createRouterModel, disposeRouterModel, type RouterVariant } from '../routers/RouterModel';

const RAMP = ' .:-=+*#%@';
const INITIAL_YAW = -0.52;
const FOCUS_HEIGHT = 1.02;
const CAMERA_ELEVATION = Math.asin(0.32);
const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));

/** Radial bounds at each height keep every yaw in view, including the rear ports. */
function measureEnvelope(model: THREE.Group): Array<[number, number]> {
  const heights = new Map<number, number>();
  const point = new THREE.Vector3();
  model.updateMatrixWorld(true);
  model.traverse((node) => {
    if (!(node instanceof THREE.Mesh)) return;
    const positions = node.geometry.getAttribute('position');
    for (let index = 0; index < positions.count; index += 1) {
      point.fromBufferAttribute(positions, index).applyMatrix4(node.matrixWorld);
      const height = Math.round(point.y * 1000) / 1000;
      const radius = Math.hypot(point.x, point.z);
      heights.set(height, Math.max(heights.get(height) || 0, radius));
    }
  });
  return Array.from(heights.entries());
}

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
}

/** Only the 2D glyph canvas is visible; the WebGL canvas never enters the DOM. */
export function createAsciiRouter(options: Options): AsciiRouterControls {
  const { canvas, host } = options;
  const context = canvas.getContext('2d', { alpha: true });
  if (!context) throw new Error('Canvas 2D unavailable');
  const offscreen = document.createElement('canvas');
  const gl = offscreen.getContext('webgl2', { alpha: true, antialias: false, powerPreference: 'low-power' });
  if (!gl) throw new Error('WebGL unavailable');
  const renderer = new THREE.WebGLRenderer({ canvas: offscreen, context: gl, alpha: true, antialias: false, powerPreference: 'low-power' });
  renderer.setPixelRatio(1);
  renderer.setClearColor(0x000000, 0);
  renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;

  const scene = new THREE.Scene();
  scene.add(new THREE.AmbientLight(0xffffff, 0.46));
  const key = new THREE.DirectionalLight(0xffffff, 2.3);
  key.position.set(-3, 7, 6);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xffffff, 0.7);
  rim.position.set(4, 2, -5);
  scene.add(rim);
  const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 80);
  const target = new THREE.WebGLRenderTarget(1, 1, { depthBuffer: true, stencilBuffer: false });
  target.texture.minFilter = THREE.NearestFilter;
  target.texture.magFilter = THREE.NearestFilter;

  let model = createRouterModel(options.variant);
  let envelope = measureEnvelope(model);
  scene.add(model);
  let width = 1;
  let height = 1;
  let columns = 1;
  let rows = 1;
  let cellWidth = 5;
  let cellHeight = 8;
  let pixels = new Uint8Array(4);
  let yaw = INITIAL_YAW;
  let pitch = 0;
  let dragging = false;
  let pointerId: number | null = null;
  let lastX = 0;
  let lastY = 0;
  let autoRotate = options.autoRotate;
  let manualUntil = 0;
  let visible = true;
  let disposed = false;
  let lost = false;
  let dirty = true;
  let frame = 0;
  let animationId = 0;
  let lastFrame = 0;
  let previousTime = 0;
  let variant = options.variant;
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const hardware = navigator as Navigator & { deviceMemory?: number };
  const modestDevice = (hardware.hardwareConcurrency || 4) <= 4 || (hardware.deviceMemory !== undefined && hardware.deviceMemory <= 4);
  const frameInterval = 1000 / (modestDevice ? 20 : 28);

  function frameCamera() {
    // Perspective fit for all yaw angles, evaluated only on resize or manual tilt.
    // The radial support function also accounts for objects approaching the camera.
    const margin = 1.12 / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    const angle = CAMERA_ELEVATION + pitch;
    const sine = Math.sin(angle);
    const cosine = Math.cos(angle);
    let distance = 4;
    for (const [height, radius] of envelope) {
      for (const side of [-1, 1]) {
        distance = Math.max(distance,
          height * (sine + side * margin * cosine)
          - FOCUS_HEIGHT * (Math.sin(CAMERA_ELEVATION) + side * margin * Math.cos(CAMERA_ELEVATION))
          + radius * Math.abs(cosine - side * margin * sine));
      }
      distance = Math.max(distance,
        height * sine - FOCUS_HEIGHT * Math.sin(CAMERA_ELEVATION)
        + radius * Math.hypot(cosine, margin / camera.aspect));
    }
    camera.position.set(0, FOCUS_HEIGHT + distance * Math.sin(CAMERA_ELEVATION), distance * Math.cos(CAMERA_ELEVATION));
    camera.lookAt(0, FOCUS_HEIGHT, 0);
    camera.updateProjectionMatrix();
  }

  function resize() {
    const rect = host.getBoundingClientRect();
    width = Math.max(1, Math.round(rect.width));
    height = Math.max(1, Math.round(rect.height));
    const narrow = width < 480;
    const fontSize = narrow ? 7.8 : 8.1;
    cellWidth = fontSize * 0.61;
    cellHeight = fontSize * 1.13;
    columns = Math.max(20, Math.min(modestDevice ? 144 : 180, Math.floor(width / cellWidth)));
    rows = Math.max(14, Math.min(modestDevice ? 70 : 90, Math.floor(height / cellHeight)));
    cellWidth = width / columns;
    cellHeight = height / rows;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    context!.setTransform(dpr, 0, 0, dpr, 0, 0);
    context!.font = `${Math.min(cellWidth / 0.61, cellHeight / 1.07)}px "JetBrains Mono", "SFMono-Regular", Consolas, monospace`;
    context!.textAlign = 'center';
    context!.textBaseline = 'middle';
    target.setSize(columns, rows);
    renderer.setSize(columns, rows, false);
    pixels = new Uint8Array(columns * rows * 4);
    camera.aspect = width / height;
    frameCamera();
    dirty = true;
    schedule();
  }

  function draw(time: number) {
    model.rotation.set(pitch, yaw, 0);
    renderer.setRenderTarget(target);
    renderer.render(scene, camera);
    renderer.readRenderTargetPixels(target, 0, 0, columns, rows, pixels);
    renderer.setRenderTarget(null);
    context!.clearRect(0, 0, width, height);
    const scan = (time * 0.015) % rows;
    for (let row = 0; row < rows; row += 1) {
      for (let column = 0; column < columns; column += 1) {
        const offset = ((rows - row - 1) * columns + column) * 4;
        if (pixels[offset + 3] < 10) continue;
        const brightness = (pixels[offset] * 0.2126 + pixels[offset + 1] * 0.7152 + pixels[offset + 2] * 0.0722) / 255;
        const level = clamp(Math.round(Math.pow(brightness, 0.72) * 9), 1, 9);
        const highlight = !motion.matches && Math.abs(row - scan) < 1.5;
        context!.fillStyle = highlight ? '#d7ffad' : `rgba(181, 255, 114, ${0.36 + level * 0.068})`;
        context!.fillText(RAMP[level], (column + 0.5) * cellWidth, (row + 0.5) * cellHeight);
      }
    }
    frame += 1;
    canvas.dataset.frame = String(frame);
    canvas.dataset.yaw = yaw.toFixed(4);
    canvas.dataset.pitch = pitch.toFixed(4);
    host.dataset.frame = String(frame);
    host.dataset.yaw = yaw.toFixed(4);
    if (host.parentElement) {
      host.parentElement.dataset.frame = String(frame);
      host.parentElement.dataset.yaw = yaw.toFixed(4);
      host.parentElement.dataset.pitch = pitch.toFixed(4);
    }
    if (frame === 1) options.onReady();
    dirty = false;
  }

  function animate(time: number) {
    animationId = 0;
    if (disposed || lost || !visible || document.hidden) return;
    const rotating = autoRotate && !motion.matches && !dragging;
    if (dirty || (rotating && time - lastFrame >= frameInterval)) {
      const delta = previousTime ? Math.min((time - previousTime) / 1000, 0.08) : 0;
      if (rotating && time >= manualUntil) yaw += delta * 0.16;
      try {
        draw(time);
      } catch {
        lost = true;
        options.onUnavailable();
        return;
      }
      previousTime = time;
      lastFrame = time;
    }
    if (rotating || dragging || dirty) schedule();
  }

  function schedule() {
    if (!animationId && !disposed && !lost && visible && !document.hidden) {
      animationId = requestAnimationFrame(animate);
    }
  }

  function rotate(deltaYaw: number, deltaPitch = 0) {
    yaw += deltaYaw;
    const nextPitch = clamp(pitch + deltaPitch, -0.38, 0.38);
    if (nextPitch !== pitch) {
      pitch = nextPitch;
      frameCamera();
    }
    manualUntil = performance.now() + 2000;
    dirty = true;
    schedule();
  }

  function pointerDown(event: PointerEvent) {
    if (!options.interactive || (event.pointerType === 'mouse' && event.button !== 0)) return;
    dragging = true;
    pointerId = event.pointerId;
    lastX = event.clientX;
    lastY = event.clientY;
    canvas.setPointerCapture(event.pointerId);
    canvas.classList.add('is-dragging');
    schedule();
  }

  function pointerMove(event: PointerEvent) {
    if (!dragging || pointerId !== event.pointerId) return;
    rotate((event.clientX - lastX) * 0.009, (event.clientY - lastY) * 0.003);
    lastX = event.clientX;
    lastY = event.clientY;
  }

  function pointerUp(event: PointerEvent) {
    if (event.pointerId !== pointerId) return;
    dragging = false;
    pointerId = null;
    if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
    canvas.classList.remove('is-dragging');
    previousTime = 0;
    schedule();
  }

  function motionChanged() {
    previousTime = 0;
    dirty = true;
    schedule();
  }

  function visibilityChanged() {
    previousTime = 0;
    if (document.hidden && animationId) {
      cancelAnimationFrame(animationId);
      animationId = 0;
    } else schedule();
  }

  function contextLost(event: Event) {
    event.preventDefault();
    lost = true;
    if (animationId) cancelAnimationFrame(animationId);
    animationId = 0;
    options.onUnavailable();
  }

  const observer = typeof IntersectionObserver !== 'undefined' ? new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    previousTime = 0;
    if (!visible && animationId) {
      cancelAnimationFrame(animationId);
      animationId = 0;
    } else schedule();
  }, { threshold: 0.01 }) : null;
  observer?.observe(host);
  const resizeObserver = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
  resizeObserver?.observe(host);
  if (!resizeObserver) window.addEventListener('resize', resize);
  motion.addEventListener('change', motionChanged);
  document.addEventListener('visibilitychange', visibilityChanged);
  renderer.domElement.addEventListener('webglcontextlost', contextLost);
  canvas.addEventListener('pointerdown', pointerDown);
  canvas.addEventListener('pointermove', pointerMove);
  canvas.addEventListener('pointerup', pointerUp);
  canvas.addEventListener('pointercancel', pointerUp);
  canvas.addEventListener('lostpointercapture', pointerUp);
  resize();

  return {
    setVariant(nextVariant) {
      if (variant === nextVariant || disposed) return;
      variant = nextVariant;
      scene.remove(model);
      disposeRouterModel(model);
      model = createRouterModel(nextVariant);
      envelope = measureEnvelope(model);
      scene.add(model);
      dirty = true;
      previousTime = 0;
      resize();
    },
    setAutoRotate(enabled) {
      autoRotate = enabled;
      previousTime = 0;
      schedule();
    },
    rotate,
    reset() {
      yaw = INITIAL_YAW;
      pitch = 0;
      frameCamera();
      dirty = true;
      manualUntil = performance.now() + 2000;
      schedule();
    },
    dispose() {
      disposed = true;
      if (animationId) cancelAnimationFrame(animationId);
      observer?.disconnect();
      resizeObserver?.disconnect();
      window.removeEventListener('resize', resize);
      motion.removeEventListener('change', motionChanged);
      document.removeEventListener('visibilitychange', visibilityChanged);
      renderer.domElement.removeEventListener('webglcontextlost', contextLost);
      canvas.removeEventListener('pointerdown', pointerDown);
      canvas.removeEventListener('pointermove', pointerMove);
      canvas.removeEventListener('pointerup', pointerUp);
      canvas.removeEventListener('pointercancel', pointerUp);
      canvas.removeEventListener('lostpointercapture', pointerUp);
      disposeRouterModel(model);
      target.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      context!.clearRect(0, 0, width, height);
    },
  };
}
