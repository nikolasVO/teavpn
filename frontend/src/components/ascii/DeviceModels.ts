import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

/** Small, texture-free meshes for the decorative, automatically animated scene. */
export function createDeviceModels() {
  const root = new THREE.Group();
  const shell = new THREE.MeshPhongMaterial({ color: 0x858585, shininess: 28 });
  const edge = new THREE.MeshPhongMaterial({ color: 0xd0d0d0, shininess: 35 });
  const screen = new THREE.MeshPhongMaterial({ color: 0x080808, shininess: 4 });
  const keys = new THREE.MeshPhongMaterial({ color: 0x333333, shininess: 8 });
  const glow = new THREE.MeshBasicMaterial({ color: 0xdddddd });
  const dim = new THREE.MeshBasicMaterial({ color: 0x303030 });
  function box(parent: THREE.Group, w: number, h: number, d: number, x: number, y: number, z: number, material: THREE.Material = shell) {
    const item = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material);
    item.position.set(x, y, z);
    parent.add(item);
    return item;
  }
  function display(parent: THREE.Group, w: number, h: number) {
    box(parent, w, h, .12, 0, 0, 0, edge);
    box(parent, w - .12, h - .12, .025, 0, 0, .071, screen);
  }
  const letters: Record<string, string[]> = {
    T: ['11111', '00100', '00100', '00100', '00100', '00100', '00100'],
    E: ['11111', '10000', '10000', '11110', '10000', '10000', '11111'],
    A: ['01110', '10001', '10001', '11111', '10001', '10001', '10001'],
  };
  function word(parent: THREE.Group, text: string, size: number, y = 0) {
    [...text].forEach((letter, index) => letters[letter].forEach((row, j) => [...row].forEach((pixel, i) => {
      if (pixel === '1') box(parent, size * .88, size * .88, .008, (index * 6 + i - (text.length * 6 - 2) / 2) * size, (3 - j) * size + y, .09, glow);
    })));
  }
  // Merge static details by material within each device; only four groups move.
  function finish(group: THREE.Group, name: string, position: [number, number, number]) {
    group.updateMatrixWorld(true);
    const batches = new Map<THREE.Material, THREE.BufferGeometry[]>();
    group.traverse(node => {
      if (!(node instanceof THREE.Mesh)) return;
      const material = node.material as THREE.Material;
      const geometry = node.geometry.toNonIndexed().applyMatrix4(node.matrixWorld);
      if (!batches.has(material)) batches.set(material, []);
      batches.get(material)!.push(geometry);
      node.geometry.dispose();
    });
    group.clear();
    batches.forEach((geometries, material) => {
      const merged = mergeGeometries(geometries, false);
      if (merged) group.add(new THREE.Mesh(merged, material));
      geometries.forEach(geometry => geometry.dispose());
    });
    group.name = name;
    group.position.set(...position);
    root.add(group);
    return group;
  }

  const monitor = new THREE.Group();
  display(monitor, 3.05, 1.87);
  // Terminal lines and a network mark remain part of the depth-tested screen.
  word(monitor, 'TEA', .09, .1);
  box(monitor, 1.12, .035, .008, -.03, -.35, .09, dim);
  box(monitor, .72, .035, .008, -.23, -.47, .09, dim);
  box(monitor, .18, .55, .17, 0, -1.15, -.02, shell);
  box(monitor, .95, .075, .55, 0, -1.43, .08, edge);
  finish(monitor, 'Desktop display', [.40, .70, -.8]);

  const phone = new THREE.Group();
  display(phone, .78, 1.58);
  box(phone, .23, .045, .012, 0, .65, .091, keys);
  box(phone, .20, .025, .012, 0, -.65, .091, edge);
  box(phone, .035, .22, .07, -.40, .27, 0, edge);
  word(phone, 'T', .065);
  finish(phone, 'Phone', [-1.9, -.1, .52]);

  const laptop = new THREE.Group();
  const lid = new THREE.Group();
  display(lid, 1.94, 1.25);
  word(lid, 'TEA', .065);
  lid.rotation.x = -.16;
  lid.position.set(0, .64, -.37);
  laptop.add(lid);
  box(laptop, 2.06, .08, 1.12, 0, 0, .05, edge);
  for (let row = 0; row < 3; row++) for (let col = 0; col < 10; col++) {
    box(laptop, .13, .015, .09, (col - 4.5) * .17, .048, row * .13 - .21, keys);
  }
  box(laptop, .58, .012, .22, 0, .048, .36, shell);
  finish(laptop, 'Laptop', [-.08, -1.10, 1.05]);

  const router = new THREE.Group();
  box(router, 1.09, .18, .65, 0, 0, 0, edge);
  box(router, 1.03, .09, .59, 0, -.10, 0, keys);
  for (let i = 0; i < 8; i++) box(router, .035, .012, .36, (i - 3.5) * .11, .097, -.01, keys);
  for (const x of [-.43, .43]) {
    const antenna = box(router, .06, .65, .07, x, .36, -.23, shell);
    antenna.rotation.z = x < 0 ? .12 : -.12;
  }
  for (let i = 0; i < 3; i++) box(router, .035, .025, .012, -.23 + i * .12, 0, .332, glow);
  finish(router, 'Ready-to-use router', [1.87, -.77, .43]);

  function animate(phase: number) {
    monitor.position.y = .70 + Math.sin(phase) * .08;
    monitor.rotation.y = -.10 + Math.sin(phase) * .09;
    phone.position.y = -.10 + Math.sin(phase + .8) * .13;
    phone.rotation.set(.03, .22 + Math.sin(phase + .7) * .16, -.055);
    laptop.position.y = -1.10 + Math.sin(phase + 2.5) * .07;
    laptop.rotation.y = -.14 + Math.sin(phase + 1.8) * .12;
    router.position.y = -.77 + Math.sin(phase + 4) * .10;
    router.rotation.y = -.30 + Math.sin(phase + 3) * .20;
  }
  animate(0);
  return { root, animate };
}
