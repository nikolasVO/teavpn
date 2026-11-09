import * as THREE from 'three';
import { createRouterModel, disposeRouterModel, type RouterVariant } from '../routers/RouterModel';

const RAMP = ' .:-=+*#%@';
const LEVELS = 40;
const ELEVATION = .25;
const MAX_CANVAS_PIXELS = 2_000_000;
const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));

/** Every visible mark is a glyph. The real mesh is rendered off-DOM at 2× the
 * character grid, with perspective, lighting, backface culling and a depth buffer.
 * A glyph atlas avoids thousands of text layout operations per animation frame. */
export class AsciiSurfaceRenderer {
  readonly webglCanvas = document.createElement('canvas');
  private readonly renderer: THREE.WebGLRenderer;
  private readonly context: CanvasRenderingContext2D;
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(34, 1, .1, 100);
  private readonly target = new THREE.WebGLRenderTarget(1, 1, { depthBuffer: true, stencilBuffer: false });
  private readonly atlas = document.createElement('canvas');
  private model: THREE.Group;
  private envelope: Array<[number, number]> = [];
  private width = 1;
  private height = 1;
  private columns = 1;
  private rows = 1;
  private cellWidth = 1;
  private cellHeight = 1;
  private tileWidth = 1;
  private tileHeight = 1;
  private columnPositions: number[] = [];
  private rowPositions: number[] = [];
  private pixels = new Uint8Array(4);
  private quality = 1;
  private averageCost = 0;
  private sampleCount = 0;
  private lastPitch = Infinity;
  private dark = true;
  private dead = false;
  constructor(private canvas: HTMLCanvasElement, variant: RouterVariant | THREE.Group) {
    const context = canvas.getContext('2d', { alpha: true });
    const gl = this.webglCanvas.getContext('webgl2', { alpha: true, antialias: false, powerPreference: 'low-power' });
    if (!context || !gl) throw new Error('ASCII rendering unavailable');
    this.context = context;
    this.renderer = new THREE.WebGLRenderer({ canvas: this.webglCanvas, context: gl, alpha: true, antialias: false });
    this.renderer.setPixelRatio(1);
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    this.renderer.toneMapping = THREE.NoToneMapping;
    this.scene.add(new THREE.AmbientLight(0xffffff, .16));
    const key = new THREE.DirectionalLight(0xffffff, 1.35);
    key.position.set(-4, 6, 5);
    this.scene.add(key);
    const fill = new THREE.DirectionalLight(0xffffff, .21);
    fill.position.set(5, 1, 3);
    this.scene.add(fill);
    const rim = new THREE.DirectionalLight(0xffffff, .58);
    rim.position.set(2, 4, -5);
    this.scene.add(rim);
    this.target.texture.minFilter = THREE.NearestFilter;
    this.target.texture.magFilter = THREE.NearestFilter;
    this.model = typeof variant === 'string' ? createRouterModel(variant) : variant;
    this.scene.add(this.model);
    this.measure();
  }
  private measure() {
    const point = new THREE.Vector3();
    const heights = new Map<number, number>();
    this.model.rotation.set(0, 0, 0);
    this.model.updateMatrixWorld(true);
    this.model.traverse(node => {
      // Instanced perforations lie within the lid's envelope.
      if (!(node instanceof THREE.Mesh) || node instanceof THREE.InstancedMesh) return;
      const positions = node.geometry.getAttribute('position');
      for (let i = 0; i < positions.count; i++) {
        point.fromBufferAttribute(positions, i).applyMatrix4(node.matrixWorld);
        const height = Math.round(point.y * 100) / 100;
        heights.set(height, Math.max(heights.get(height) || 0, Math.hypot(point.x, point.z)));
      }
    });
    this.envelope = Array.from(heights.entries());
    this.lastPitch = Infinity;
  }
  private frameCamera(pitch: number) {
    // Radial support bounds fit every yaw without zooming in and out on a turn.
    const margin = 1.065 / Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
    const angle = ELEVATION + pitch;
    const sine = Math.sin(angle), cosine = Math.cos(angle);
    let distance = 4;
    for (const [height, radius] of this.envelope) {
      for (const side of [-1, 1]) {
        distance = Math.max(distance, height * (sine + side * margin * cosine) + radius * Math.abs(cosine - side * margin * sine));
      }
      distance = Math.max(distance, height * sine + radius * Math.hypot(cosine, margin / this.camera.aspect));
    }
    this.camera.position.set(0, distance * Math.sin(ELEVATION), distance * Math.cos(ELEVATION));
    this.camera.lookAt(0, 0, 0);
    this.camera.updateProjectionMatrix();
    this.lastPitch = pitch;
  }
  resize(width: number, height: number, dark: boolean) {
    if (this.dead) return;
    this.width = Math.max(1, Math.round(width));
    this.height = Math.max(1, Math.round(height));
    this.dark = dark;
    const mobile = width < 480;
    const cell = (mobile ? 2.9 : 3.9) / this.quality;
    this.columns = Math.max(24, Math.min(250, Math.floor(width / cell)));
    this.rows = Math.max(18, Math.min(132, Math.floor(height / (cell * 1.7))));
    // Keep Retina text sharp without allocating a huge canvas on large displays.
    // Geometry resolution remains tied to the adaptive character grid, not DPR.
    const dpr = Math.min(window.devicePixelRatio || 1, 3, Math.sqrt(MAX_CANVAS_PIXELS / (this.width * this.height)));
    this.canvas.width = Math.max(1, Math.floor(this.width * dpr));
    this.canvas.height = Math.max(1, Math.floor(this.height * dpr));
    this.cellWidth = this.canvas.width / this.columns;
    this.cellHeight = this.canvas.height / this.rows;
    this.context.setTransform(1, 0, 0, 1, 0, 0);
    this.context.imageSmoothingEnabled = false;
    this.target.setSize(this.columns * 2, this.rows * 2);
    this.renderer.setSize(this.columns * 2, this.rows * 2, false);
    this.pixels = new Uint8Array(this.columns * this.rows * 16);
    this.camera.aspect = this.width / this.height;
    this.lastPitch = Infinity;
    this.buildAtlas();
    this.canvas.dataset.columns = String(this.columns);
    this.canvas.dataset.rows = String(this.rows);
    this.canvas.dataset.quality = this.quality.toFixed(2);
    this.canvas.dataset.pixelRatio = dpr.toFixed(2);
  }
  private buildAtlas() {
    this.tileWidth = Math.ceil(this.cellWidth);
    this.tileHeight = Math.ceil(this.cellHeight);
    this.atlas.width = this.tileWidth * LEVELS;
    this.atlas.height = this.tileHeight;
    const ctx = this.atlas.getContext('2d')!;
    const font = Math.min(this.cellWidth / .60, this.cellHeight / 1.05);
    ctx.font = `600 ${font}px "JetBrains Mono", "SFMono-Regular", Consolas, monospace`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (let level = 1; level < LEVELS; level++) {
      const light = level / (LEVELS - 1);
      const glyph = RAMP[clamp(Math.floor(Math.pow(light, .9) * (RAMP.length - 1)), 1, RAMP.length - 1)];
      const start = this.dark ? [88, 110, 89] : [111, 130, 102];
      const end = this.dark ? [207, 225, 190] : [34, 60, 28];
      const color = start.map((v, i) => Math.round(v + (end[i] - v) * light));
      ctx.fillStyle = `rgb(${color.join(',')})`;
      ctx.fillText(glyph, level * this.tileWidth + this.tileWidth / 2, this.tileHeight / 2);
    }
    // Draw every atlas tile at its native pixel size. Fractional destination
    // scaling would blur glyphs even when the canvas itself has a high DPR.
    this.columnPositions = Array.from({ length: this.columns }, (_, column) => Math.round((column + .5) * this.cellWidth - this.tileWidth / 2));
    this.rowPositions = Array.from({ length: this.rows }, (_, row) => Math.round((row + .5) * this.cellHeight - this.tileHeight / 2));
  }
  setVariant(variant: RouterVariant) {
    this.scene.remove(this.model);
    disposeRouterModel(this.model);
    this.model = createRouterModel(variant);
    this.scene.add(this.model);
    this.measure();
  }
  draw(yaw: number, pitch: number, opacity = 1) {
    // Apply a quality change before painting, since resizing clears the canvas.
    // A paused/reduced-motion frame may be the last draw until the next input.
    // Hysteresis and a cooldown prevent visible density oscillation.
    if (this.sampleCount >= 100 && this.averageCost > 23 && this.quality > .64) {
      this.quality *= .86;
      this.sampleCount = 0;
      this.averageCost = 0;
      this.resize(this.width, this.height, this.dark);
    }
    const start = performance.now();
    if (Math.abs(pitch - this.lastPitch) > .001) this.frameCamera(pitch);
    this.model.rotation.set(pitch, yaw, 0, 'YXZ');
    this.renderer.setRenderTarget(this.target);
    this.renderer.render(this.scene, this.camera);
    this.renderer.readRenderTargetPixels(this.target, 0, 0, this.columns * 2, this.rows * 2, this.pixels);
    this.renderer.setRenderTarget(null);
    this.context.clearRect(0, 0, this.canvas.width, this.canvas.height);
    this.context.globalAlpha = opacity;
    const stride = this.columns * 2 * 4;
    for (let row = 0; row < this.rows; row++) {
      const y = (this.rows - 1 - row) * 2;
      for (let column = 0; column < this.columns; column++) {
        const offset = y * stride + column * 8;
        let light = 0, coverage = 0;
        // Four surface samples retain thin bevels, sockets and antenna edges.
        for (let index = 0; index < 4; index++) {
          const sample = offset + (index % 2) * 4 + (index > 1 ? stride : 0);
          if (this.pixels[sample + 3] < 20) continue;
          light += this.pixels[sample] * .2126 + this.pixels[sample + 1] * .7152 + this.pixels[sample + 2] * .0722;
          coverage++;
        }
        if (!coverage) continue;
        // Readbacks are linear-light values. Display exposure and gamma recover
        // midtones without flattening the directional face-to-face contrast.
        light = Math.pow(1 - Math.exp(-light / (coverage * 255) * 3.2), .72) * (.55 + coverage * .1125);
        const level = clamp(Math.round(light * (LEVELS - 1)), 1, LEVELS - 1);
        this.context.drawImage(this.atlas, level * this.tileWidth, 0, this.tileWidth, this.tileHeight, this.columnPositions[column], this.rowPositions[row], this.tileWidth, this.tileHeight);
      }
    }
    this.context.globalAlpha = 1;
    const cost = performance.now() - start;
    // Initial shader compilation is a one-off cost, not a device FPS sample.
    if (this.sampleCount >= 3) this.averageCost = this.averageCost ? this.averageCost * .96 + cost * .04 : cost;
    // Measure actual frame cost instead of assuming a phone must be slow.
    this.sampleCount++;
    this.canvas.dataset.renderMs = this.averageCost.toFixed(1);
  }
  dispose() {
    if (this.dead) return;
    this.dead = true;
    disposeRouterModel(this.model);
    this.target.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.atlas.width = this.atlas.height = 1;
    this.context.clearRect(0, 0, this.canvas.width, this.canvas.height);
  }
}
