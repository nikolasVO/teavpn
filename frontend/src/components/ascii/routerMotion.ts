export const INITIAL_YAW = -.57;
const AUTO_SPEED = .22; // A complete, unbroken revolution in ~29 seconds.
const clamp = (n: number, a: number, b: number) => Math.max(a, Math.min(b, n));

/** Time-based motion, independent of the renderer, event source and frame rate. */
export class RouterMotion {
  yaw = INITIAL_YAW;
  pitch = 0;
  dragging = false;
  autoRotate = true;
  reducedMotion = false;
  private yawVelocity = 0;
  private pitchVelocity = 0;
  private releaseTime = -Infinity;
  get moving() {
    return !this.dragging && !this.reducedMotion && (this.autoRotate || Math.abs(this.yawVelocity) + Math.abs(this.pitchVelocity) > .002);
  }
  begin() { this.dragging = true; this.stop(); }
  drag(yaw: number, pitch: number, seconds: number) {
    this.yaw += yaw;
    this.pitch = clamp(this.pitch + pitch, -.5, .5);
    const dt = Math.max(seconds, .008);
    this.yawVelocity = .55 * this.yawVelocity + .45 * clamp(yaw / dt, -3.5, 3.5);
    this.pitchVelocity = .55 * this.pitchVelocity + .45 * clamp(pitch / dt, -1, 1);
  }
  release(time: number, cancelled = false) {
    this.dragging = false;
    this.releaseTime = time;
    if (cancelled || this.reducedMotion) this.stop();
  }
  nudge(yaw: number, pitch: number, time: number) {
    this.stop();
    this.yaw += yaw;
    this.pitch = clamp(this.pitch + pitch, -.5, .5);
    this.releaseTime = time;
  }
  stop() { this.yawVelocity = this.pitchVelocity = 0; }
  reset(time: number) { this.yaw = INITIAL_YAW; this.pitch = 0; this.stop(); this.releaseTime = time; }
  step(seconds: number, time: number) {
    if (!this.moving) return;
    const dt = Math.min(seconds, .05);
    const returning = this.autoRotate && time - this.releaseTime > 1.0;
    const target = returning ? AUTO_SPEED : 0;
    this.yawVelocity += (target - this.yawVelocity) * (1 - Math.exp(-dt * (returning ? 2.2 : 2.8)));
    this.pitchVelocity *= Math.exp(-dt * 4.5);
    this.yaw += this.yawVelocity * dt;
    const nextPitch = clamp(this.pitch + this.pitchVelocity * dt, -.5, .5);
    if (Math.abs(nextPitch) === .5) this.pitchVelocity = 0;
    this.pitch = nextPitch;
  }
}
