import * as THREE from 'three';

export type RouterVariant = 'max' | 'ultra';

/** Geometry only: no product claims, brand marks, textures, or downloaded models. */
export function createRouterModel(variant: RouterVariant): THREE.Group {
  const root = new THREE.Group();
  root.name = `TeaVPN Router ${variant.toUpperCase()}`;
  const ultra = variant === 'ultra';
  const shell = new THREE.MeshPhongMaterial({ color: ultra ? 0xe0e4db : 0xaab5a4, shininess: 24 });
  const lower = new THREE.MeshPhongMaterial({ color: 0x778571, shininess: 12 });
  const dark = new THREE.MeshPhongMaterial({ color: 0x18231c, shininess: 5 });
  const detail = new THREE.MeshPhongMaterial({ color: 0xb7c4ad, shininess: 15 });
  const indicator = new THREE.MeshBasicMaterial({ color: 0xffffff });

  function box(width: number, height: number, depth: number, material: THREE.Material, x: number, y: number, z: number) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), material);
    mesh.position.set(x, y, z);
    root.add(mesh);
    return mesh;
  }

  function roundedSlab(width: number, depth: number, height: number, radius: number, material: THREE.Material) {
    const shape = new THREE.Shape();
    const x = -width / 2;
    const z = -depth / 2;
    shape.moveTo(x + radius, z);
    shape.lineTo(x + width - radius, z);
    shape.quadraticCurveTo(x + width, z, x + width, z + radius);
    shape.lineTo(x + width, z + depth - radius);
    shape.quadraticCurveTo(x + width, z + depth, x + width - radius, z + depth);
    shape.lineTo(x + radius, z + depth);
    shape.quadraticCurveTo(x, z + depth, x, z + depth - radius);
    shape.lineTo(x, z + radius);
    shape.quadraticCurveTo(x, z, x + radius, z);
    const geometry = new THREE.ExtrudeGeometry(shape, {
      depth: height,
      bevelEnabled: true,
      bevelSegments: 2,
      steps: 1,
      bevelSize: 0.045,
      bevelThickness: 0.035,
      curveSegments: 5,
    });
    geometry.rotateX(-Math.PI / 2);
    return new THREE.Mesh(geometry, material);
  }

  const width = ultra ? 5.0 : 3.8;
  const depth = ultra ? 2.15 : 2.55;
  const base = roundedSlab(width - 0.1, depth - 0.05, 0.15, 0.13, lower);
  base.position.y = 0.08;
  root.add(base);
  const lid = roundedSlab(width, depth, ultra ? 0.23 : 0.33, 0.16, shell);
  lid.position.y = 0.22;
  root.add(lid);
  const top = ultra ? 0.49 : 0.59;

  // Recessed ventilation and a fine seam remain visible as brightness changes.
  for (let i = -9; i <= 9; i += 1) {
    box(0.037, 0.018, depth * 0.55, dark, i * width / 24, top, -0.12);
  }
  for (let i = -1; i <= 1; i += 1) {
    box(0.075, 0.038, 0.021, indicator, i * 0.19, 0.34, depth / 2 + 0.052);
  }
  box(width * 0.22, 0.019, 0.06, detail, width * 0.24, top + 0.014, depth * 0.31);

  // Back ports and feet make the object coherent through a complete turn.
  for (let i = 0; i < 4; i += 1) {
    box(0.32, 0.17, 0.025, dark, (i - 1.5) * 0.46, 0.25, -depth / 2 - 0.043);
    box(0.22, 0.033, 0.033, detail, (i - 1.5) * 0.46, 0.18, -depth / 2 - 0.06);
  }
  [-1, 1].forEach((side) => [-1, 1].forEach((end) => {
    box(0.28, 0.11, 0.27, dark, side * (width / 2 - 0.4), 0.015, end * (depth / 2 - 0.33));
  }));

  function antenna(x: number, z: number, lean: number, height: number, broad: boolean) {
    const pivot = new THREE.Group();
    pivot.position.set(x, 0.39, z);
    pivot.rotation.z = lean;
    const hinge = new THREE.Mesh(new THREE.CylinderGeometry(0.115, 0.115, 0.21, 10), lower);
    hinge.rotation.z = Math.PI / 2;
    pivot.add(hinge);
    const stem = new THREE.Mesh(new THREE.BoxGeometry(broad ? 0.22 : 0.14, height, broad ? 0.13 : 0.14), shell);
    stem.position.y = height / 2 + 0.08;
    pivot.add(stem);
    const cap = new THREE.Mesh(new THREE.CylinderGeometry(broad ? 0.11 : 0.07, broad ? 0.11 : 0.07, broad ? 0.13 : 0.14, 8, 1, false, 0, Math.PI), shell);
    cap.rotation.x = Math.PI / 2;
    cap.rotation.z = Math.PI / 2;
    cap.position.y = height + 0.08;
    pivot.add(cap);
    root.add(pivot);
  }

  if (ultra) {
    antenna(-1.67, -1.0, 0.07, 2.6, true);
    antenna(1.67, -1.0, -0.07, 2.6, true);
    antenna(-2.5, 0.42, 0.11, 2.6, true);
    antenna(2.5, 0.42, -0.11, 2.6, true);
  } else {
    antenna(-1.58, -1.03, 0.13, 2.45, false);
    antenna(1.58, -1.03, -0.13, 2.45, false);
  }
  return root;
}

export function disposeRouterModel(model: THREE.Object3D): void {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();
  model.traverse((node) => {
    if (!(node instanceof THREE.Mesh)) return;
    geometries.add(node.geometry);
    const meshMaterials = Array.isArray(node.material) ? node.material : [node.material];
    meshMaterials.forEach((material) => materials.add(material));
  });
  geometries.forEach((geometry) => geometry.dispose());
  materials.forEach((material) => material.dispose());
}
