import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

export type RouterVariant = 'max' | 'ultra';

/** Geometry only. ULTRA follows mi.com/uk/product/xiaomi-router-ax3000t/:
 * four rear blades, perforated sloping lid and raised spine. No brand marks.
 * MAX is a generic design study, not an assertion about supplied hardware. */
export function createRouterModel(variant: RouterVariant): THREE.Group {
  const root = new THREE.Group();
  root.name = `TeaVPN Router ${variant.toUpperCase()}`;
  const parts = new THREE.Group();
  root.add(parts);
  const ultra = variant === 'ultra';
  const shell = new THREE.MeshPhongMaterial({ color: 0xd5d5d5, shininess: 18, specular: 0x252525 });
  const edge = new THREE.MeshPhongMaterial({ color: 0x939393, shininess: 12 });
  const base = new THREE.MeshPhongMaterial({ color: 0x626262, shininess: 8 });
  const recess = new THREE.MeshPhongMaterial({ color: 0x171717, shininess: 4 });
  const metal = new THREE.MeshPhongMaterial({ color: 0xaaaaaa, shininess: 55 });
  const led = new THREE.MeshBasicMaterial({ color: 0xeeeeee });
  function mesh(geometry: THREE.BufferGeometry, material: THREE.Material, x = 0, y = 0, z = 0, parent = parts) {
    const item = new THREE.Mesh(geometry, material);
    item.position.set(x, y, z);
    parent.add(item);
    return item;
  }
  function box(w: number, h: number, d: number, material: THREE.Material, x: number, y: number, z: number, parent = parts) {
    return mesh(new THREE.BoxGeometry(w, h, d), material, x, y, z, parent);
  }
  function slab(w: number, d: number, h: number, radius: number, material: THREE.Material) {
    const shape = new THREE.Shape();
    const x = -w / 2, z = -d / 2;
    shape.moveTo(x + radius, z);
    shape.lineTo(x + w - radius, z);
    shape.quadraticCurveTo(x + w, z, x + w, z + radius);
    shape.lineTo(x + w, z + d - radius);
    shape.quadraticCurveTo(x + w, z + d, x + w - radius, z + d);
    shape.lineTo(x + radius, z + d);
    shape.quadraticCurveTo(x, z + d, x, z + d - radius);
    shape.lineTo(x, z + radius);
    shape.quadraticCurveTo(x, z, x + radius, z);
    const geometry = new THREE.ExtrudeGeometry(shape, { depth: h, bevelEnabled: true, bevelSize: .025, bevelThickness: .025, bevelSegments: 3, curveSegments: 8, steps: 1 });
    geometry.rotateX(-Math.PI / 2);
    return mesh(geometry, material);
  }
  const width = ultra ? 4.5 : 3.9;
  const depth = ultra ? 3.44 : 2.75;
  const slope = ultra ? .12 : 0;
  const roofY = ultra ? .66 : .65;
  const lower = slab(width - .28, depth - .16, .38, .15, base);
  lower.position.y = .13;
  lower.rotation.x = slope;
  const seam = slab(width - .03, depth - .03, .045, .1, recess);
  seam.position.y = roofY - .09;
  seam.rotation.x = slope;
  const lid = slab(width, depth, .15, .10, shell);
  lid.position.y = roofY - .04;
  lid.rotation.x = slope;
  if (ultra) {
    const spine = slab(width + .04, .34, .9, .055, edge);
    spine.position.set(0, .11, -depth / 2 + .1);
    // Depth-tested perforations, batched into one instanced draw call.
    const columns = 37, rows = 25;
    const holes = new THREE.InstancedMesh(new THREE.CircleGeometry(.025, 8), recess, columns * rows);
    const dummy = new THREE.Object3D();
    for (let row = 0; row < rows; row++) {
      const z = -depth / 2 + .44 + row * .108;
      for (let column = 0; column < columns; column++) {
        dummy.position.set((column - (columns - 1) / 2) * .112, roofY + .138 - Math.sin(slope) * z, z);
        dummy.rotation.set(-Math.PI / 2 + slope, 0, 0);
        dummy.updateMatrix();
        holes.setMatrixAt(row * columns + column, dummy.matrix);
      }
    }
    parts.add(holes);
    box(.24, .035, .022, led, 0, roofY - .08 - slope * depth / 2, depth / 2 + .028);
  } else {
    for (let i = -13; i <= 13; i++) box(.045, .012, 1.55, recess, i * .112, roofY + .137, -.17);
    for (let i = -1; i <= 1; i++) box(.065, .035, .024, led, i * .18, .55, depth / 2 + .028);
  }
  // Rear sockets: recessed interiors, metal lips, contacts and latches.
  const backZ = -depth / 2 - .075;
  const portY = ultra ? .51 : .37;
  for (let i = 0; i < 4; i++) {
    const x = (i - 1.5) * .49;
    box(.39, .32, .04, metal, x, portY, backZ);
    box(.32, .24, .046, recess, x, portY, backZ - .025);
    box(.13, .06, .05, recess, x, portY - .14, backZ - .025);
    for (let pin = 0; pin < 6; pin++) box(.016, .055, .01, metal, x + (pin - 2.5) * .043, portY + .065, backZ - .055);
  }
  const power = mesh(new THREE.CylinderGeometry(.13, .13, .055, 20), recess, -1.42, portY, backZ - .01);
  power.rotation.x = Math.PI / 2;
  const powerPin = mesh(new THREE.CylinderGeometry(.035, .035, .06, 12), metal, -1.42, portY, backZ - .04);
  powerPin.rotation.x = Math.PI / 2;
  box(.23, .23, .05, edge, 1.44, portY, backZ);
  for (const side of [-1, 1]) {
    for (let i = 0; i < 14; i++) box(.018, .10, .052, recess, side * (width / 2 - .09), .38, (i - 6.5) * .13);
    for (const end of [-1, 1]) box(.35, .14, .42, recess, side * (width / 2 - .43), .07, end * (depth / 2 - .40));
  }
  function antenna(x: number, z: number, height: number, lean: number) {
    const pivot = new THREE.Group();
    pivot.name = 'antenna';
    pivot.position.set(x, ultra ? 1.01 : .65, z);
    pivot.rotation.z = lean;
    parts.add(pivot);
    const hinge = mesh(new THREE.CylinderGeometry(.115, .115, ultra ? .29 : .19, 16), edge, 0, 0, 0, pivot);
    hinge.rotation.z = Math.PI / 2;
    const blade = slab(ultra ? .31 : .19, ultra ? .145 : .19, height, ultra ? .025 : .07, shell);
    parts.remove(blade);
    pivot.add(blade);
    blade.position.y = .08;
    const joint = mesh(new THREE.CircleGeometry(.055, 12), recess, ultra ? .157 : .106, 0, 0, pivot);
    joint.rotation.y = Math.PI / 2;
    box(ultra ? .25 : .13, .025, .012, edge, 0, .19, .083, pivot);
  }
  if (ultra) [-1.96, -.66, .66, 1.96].forEach(x => antenna(x, -depth / 2 + .06, 3.04, 0));
  else [-1, 1].forEach(side => antenna(side * 1.62, -depth / 2 + .08, 2.72, -side * .1));
  const bounds = new THREE.Box3().setFromObject(parts);
  parts.position.y = -(bounds.max.y + bounds.min.y) / 2;
  root.userData.variant = variant;
  root.userData.antennaCount = ultra ? 4 : 2;
  // Static parts share six materials. Merge them once instead of issuing a
  // separate GPU draw for every port contact, vent rib and antenna hinge.
  root.updateMatrixWorld(true);
  const batches = new Map<THREE.Material, THREE.BufferGeometry[]>();
  const instances: THREE.InstancedMesh[] = [];
  root.traverse(node => {
    if (!(node instanceof THREE.Mesh)) return;
    if (node instanceof THREE.InstancedMesh) {
      node.matrixWorld.decompose(node.position, node.quaternion, node.scale);
      instances.push(node);
      return;
    }
    const material = node.material as THREE.Material;
    const geometry = (node.geometry.index ? node.geometry.toNonIndexed() : node.geometry.clone()).applyMatrix4(node.matrixWorld);
    if (!batches.has(material)) batches.set(material, []);
    batches.get(material)!.push(geometry);
    node.geometry.dispose();
  });
  root.clear();
  batches.forEach((geometries, material) => {
    const merged = mergeGeometries(geometries, false);
    if (!merged) throw new Error('Router geometry could not be merged');
    root.add(new THREE.Mesh(merged, material));
    geometries.forEach(geometry => geometry.dispose());
  });
  instances.forEach(instance => root.add(instance));
  return root;
}

export function disposeRouterModel(model: THREE.Object3D): void {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();
  model.traverse(node => {
    if (!(node instanceof THREE.Mesh)) return;
    geometries.add(node.geometry);
    (Array.isArray(node.material) ? node.material : [node.material]).forEach(material => materials.add(material));
    if (node instanceof THREE.InstancedMesh) node.dispose();
  });
  geometries.forEach(geometry => geometry.dispose());
  materials.forEach(material => material.dispose());
}
