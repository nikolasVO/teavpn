const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../src/components/ascii/routerMotion.ts'), 'utf8');
const moduleData = { exports: {} };
new Function('module', 'exports', ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText)(moduleData, moduleData.exports);
const { RouterMotion, INITIAL_YAW } = moduleData.exports;
function advance(motion, seconds, fps = 60, from = 0) {
  for (let i = 1; i <= seconds * fps; i++) motion.step(1 / fps, from + i / fps);
}
test('automatic rotation completes 360 degrees without wrapping or jumping', () => {
  const motion = new RouterMotion();
  let last = motion.yaw;
  for (let i = 1; i <= 32 * 60; i++) {
    motion.step(1 / 60, i / 60);
    assert.ok(motion.yaw >= last && motion.yaw - last < .01);
    last = motion.yaw;
  }
  assert.ok(motion.yaw - INITIAL_YAW > Math.PI * 2);
});
test('spin speed is independent of display refresh rate', () => {
  const fast = new RouterMotion(), slow = new RouterMotion();
  advance(fast, 30, 120); advance(slow, 30, 30);
  assert.ok(Math.abs(fast.yaw - slow.yaw) < .01);
});
test('drag inertia retains direction, decays, then smoothly returns to auto rotation', () => {
  const motion = new RouterMotion();
  motion.begin(); motion.drag(-.3, .06, .08); motion.release(0);
  const released = motion.yaw;
  advance(motion, .5);
  assert.ok(motion.yaw < released);
  advance(motion, 5, 60, .5);
  const settled = motion.yaw;
  advance(motion, 1, 60, 5.5);
  assert.ok(motion.yaw > settled + .19 && motion.yaw < settled + .23);
});
test('paused auto rotation permits inertia but eventually comes to rest', () => {
  const motion = new RouterMotion(); motion.autoRotate = false;
  motion.begin(); motion.drag(.5, .1, .08); motion.release(0);
  const released = motion.yaw;
  advance(motion, 5);
  assert.ok(motion.yaw > released && !motion.moving);
  const resting = motion.yaw; advance(motion, 5, 60, 5);
  assert.equal(motion.yaw, resting);
});
test('reduced motion and pointer cancellation suppress inertia; keyboard/reset remain usable', () => {
  const motion = new RouterMotion(); motion.reducedMotion = true;
  motion.begin(); motion.drag(.5, 5, .1); motion.release(0);
  const released = motion.yaw; advance(motion, 5);
  assert.equal(motion.yaw, released); assert.equal(motion.pitch, .5);
  motion.nudge(.2, -.2, 5); assert.equal(motion.yaw, released + .2);
  motion.reset(5); assert.equal(motion.yaw, INITIAL_YAW); assert.equal(motion.pitch, 0);
  motion.reducedMotion = false; motion.autoRotate = false;
  motion.begin(); motion.drag(.4, 0, .05); motion.release(6, true);
  assert.equal(motion.moving, false);
});
