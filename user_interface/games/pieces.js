// Фигуры шахмат и шашек. Почти все выточены как на станке: профиль вращается вокруг оси.
// Конь собран из сечений, как голова бронированного коня. Размер клетки — 1.

import { THREE, createGrooves } from "./table_scene.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

const TURNS = 56;

// Дуга из точек [радиус, высота]: центр, радиус, углы в градусах.
function arc(cx, cy, r, from, to, steps = 10) {
  return Array.from({ length: steps + 1 }, (_, index) => {
    const angle = THREE.MathUtils.degToRad(from + ((to - from) * index) / steps);
    return [cx + r * Math.cos(angle), cy + r * Math.sin(angle)];
  });
}

function lathe(points) {
  const geometry = new THREE.LatheGeometry(
    points.map(([r, y]) => new THREE.Vector2(Math.max(r, 0.0001), y)), TURNS);
  geometry.computeVertexNormals();
  return geometry;
}

// Подставка у всех фигур одинаковая. Над ней идёт светящаяся канавка.
function base(r) {
  return [
    [0, 0], [r, 0], [r + 0.006, 0.012], [r + 0.006, 0.05], [r - 0.004, 0.062],
    [r - 0.03, 0.07], [r - 0.03, 0.082], [r - 0.02, 0.09], [r - 0.02, 0.12],
    ...arc(r - 0.07, 0.12, 0.05, 0, 90, 4),
  ];
}

const PROFILES = {
  p: () => [
    ...base(0.27),
    [0.16, 0.18], [0.12, 0.26], [0.1, 0.33], [0.16, 0.35], [0.165, 0.37], [0.1, 0.385],
    ...arc(0, 0.5, 0.125, -55, 90, 14),
  ],
  r: () => [
    ...base(0.31),
    [0.22, 0.2], [0.2, 0.4], [0.205, 0.52], [0.26, 0.55], [0.27, 0.58], [0.25, 0.6],
    [0.24, 0.72], [0.17, 0.72], [0.17, 0.69], [0, 0.69],
  ],
  n: () => [
    ...base(0.31),
    [0.22, 0.19], [0.215, 0.24], [0.25, 0.26], [0.25, 0.285], [0.19, 0.3], [0, 0.3],
  ],
  // Голова слона вытянута, как митра, а сверху шарик.
  b: () => [
    ...base(0.3),
    [0.18, 0.2], [0.13, 0.36], [0.11, 0.5], [0.19, 0.53], [0.195, 0.56], [0.11, 0.58],
    ...Array.from({ length: 15 }, (_, index) => {
      const angle = -Math.PI / 2 + (index / 14) * Math.PI;
      return [0.14 * Math.cos(angle) * (angle > 0 ? 1 - angle / 3.4 : 1), 0.74 + 0.19 * Math.sin(angle)];
    }).slice(2),
    [0.035, 0.93], ...arc(0, 0.975, 0.05, -60, 90, 8),
  ],
  q: () => [
    ...base(0.33),
    [0.2, 0.2], [0.14, 0.4], [0.11, 0.6], [0.19, 0.64], [0.195, 0.67], [0.12, 0.69],
    [0.15, 0.78], [0.21, 0.88], [0.19, 0.9], [0.12, 0.895], ...arc(0, 0.9, 0.1, 0, 90, 8),
  ],
  k: () => [
    ...base(0.33),
    [0.21, 0.2], [0.15, 0.42], [0.12, 0.62], [0.2, 0.66], [0.205, 0.69], [0.13, 0.71],
    [0.16, 0.8], [0.2, 0.9], [0.18, 0.93], [0.1, 0.95], [0.06, 0.96], [0, 0.96],
  ],
};

// Голова коня: сечения вдоль изогнутой линии от шеи к морде.
// [вперёд, вверх, полуширина, полутолщина]
const KNIGHT_SPINE = [
  [-0.05, 0.24, 0.17, 0.24], [-0.05, 0.36, 0.16, 0.23], [-0.03, 0.48, 0.15, 0.21],
  [0.01, 0.58, 0.14, 0.19], [0.07, 0.655, 0.13, 0.175], [0.14, 0.685, 0.125, 0.16],
  [0.21, 0.67, 0.115, 0.145], [0.27, 0.63, 0.105, 0.13], [0.315, 0.58, 0.095, 0.11],
  [0.345, 0.535, 0.08, 0.085], [0.36, 0.505, 0.055, 0.055], [0.365, 0.495, 0.025, 0.025],
];

function createKnightHead() {
  const ring = 32;
  const positions = [];
  const indices = [];
  const spine = KNIGHT_SPINE.map(([x, y]) => new THREE.Vector2(x, y));
  KNIGHT_SPINE.forEach(([, , side, depth], index) => {
    const before = spine[Math.max(0, index - 1)];
    const after = spine[Math.min(spine.length - 1, index + 1)];
    const tangent = after.clone().sub(before).normalize();
    const normal = new THREE.Vector2(-tangent.y, tangent.x);
    for (let step = 0; step < ring; step += 1) {
      const angle = (step / ring) * Math.PI * 2;
      // Сечение почти квадратное, как у брони, а не круглое.
      const shape = (value) => Math.sign(value) * Math.abs(value) ** 0.7;
      const across = shape(Math.cos(angle)) * depth;
      positions.push(
        spine[index].x + normal.x * across, spine[index].y + normal.y * across,
        shape(Math.sin(angle)) * side);
    }
  });
  for (let row = 0; row < spine.length - 1; row += 1) {
    for (let step = 0; step < ring; step += 1) {
      const corner = row * ring + step;
      const next = row * ring + ((step + 1) % ring);
      indices.push(corner, corner + ring, next, next, corner + ring, next + ring);
    }
  }
  // Закрываем кончик морды.
  const tip = positions.length / 3;
  const last = KNIGHT_SPINE[KNIGHT_SPINE.length - 1];
  positions.push(last[0] + 0.012, last[1] - 0.005, 0);
  const lastRow = (spine.length - 1) * ring;
  for (let step = 0; step < ring; step += 1) {
    indices.push(lastRow + step, tip, lastRow + ((step + 1) % ring));
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

// Материалы двух сторон. Светлые — жемчужная сталь, тёмные — чёрный хром.
export function createMaterials() {
  const grooves = createGrooves(256, true);
  grooves.repeat.set(1, 6);
  const make = (color, roughness, metalness) => new THREE.MeshPhysicalMaterial({
    color, roughness, metalness, roughnessMap: grooves, bumpMap: grooves, bumpScale: 0.4,
    clearcoat: 0.6, clearcoatRoughness: 0.18,
  });
  return {
    white: make(0xcfc8bb, 0.36, 0.6),
    black: make(0x1d1f24, 0.3, 0.9),
    whiteTrim: new THREE.MeshStandardMaterial({ color: 0xc9a56a, roughness: 0.25, metalness: 1 }),
    blackTrim: new THREE.MeshStandardMaterial({ color: 0x7d838d, roughness: 0.22, metalness: 1 }),
    // Свечение каждой стороны задаёт тема или цвет агента.
    whiteGlow: new THREE.MeshStandardMaterial({ color: 0x000000, emissive: 0xffffff, emissiveIntensity: 1.4 }),
    blackGlow: new THREE.MeshStandardMaterial({ color: 0x000000, emissive: 0xffffff, emissiveIntensity: 2.4 }),
  };
}

// Детали, которые не выточить: зубцы ладьи, грива и уши коня, корона ферзя, крест короля.
function createExtras(kind) {
  const parts = [];
  if (kind === "r") {
    for (let index = 0; index < 4; index += 1) {
      const shape = new THREE.Shape();
      const from = index * (Math.PI / 2) + 0.22;
      const to = from + Math.PI / 2 - 0.44;
      shape.absarc(0, 0, 0.245, from, to, false);
      shape.absarc(0, 0, 0.17, to, from, true);
      const tooth = new THREE.ExtrudeGeometry(shape, {
        depth: 0.09, bevelEnabled: true, bevelSize: 0.008, bevelThickness: 0.008, bevelSegments: 2,
        curveSegments: 10,
      });
      tooth.rotateX(-Math.PI / 2);
      tooth.translate(0, 0.72, 0);
      parts.push(["body", tooth]);
    }
  }
  if (kind === "n") {
    parts.push(["body", createKnightHead()]);
    // Грива из бронепластин вдоль затылка.
    for (let index = 0; index < 6; index += 1) {
      const plate = new RoundedBoxGeometry(0.05, 0.11, 0.07, 2, 0.015);
      const t = index / 5;
      plate.rotateZ(0.5 - t * 1.25);
      plate.translate(-0.24 + t * 0.24, 0.32 + t * 0.44, 0);
      parts.push(["trim", plate]);
    }
    for (const side of [-1, 1]) {
      const ear = new THREE.ConeGeometry(0.035, 0.12, 4);
      ear.rotateZ(0.35);
      ear.translate(0.02, 0.86, side * 0.065);
      parts.push(["body", ear]);
      const eye = new THREE.SphereGeometry(0.018, 10, 8);
      eye.scale(1.6, 0.8, 0.6);
      eye.translate(0.2, 0.72, side * 0.118);
      parts.push(["glow", eye]);
    }
  }
  if (kind === "b") {
    const band = new THREE.TorusGeometry(0.122, 0.012, 8, 48);
    band.rotateX(Math.PI / 2);
    band.rotateZ(0.6);
    band.translate(0, 0.76, 0);
    parts.push(["glow", band]);
  }
  if (kind === "q") {
    for (let index = 0; index < 8; index += 1) {
      const angle = (index / 8) * Math.PI * 2;
      const point = new THREE.SphereGeometry(0.03, 12, 10);
      point.translate(Math.cos(angle) * 0.19, 0.92, Math.sin(angle) * 0.19);
      parts.push(["trim", point]);
    }
    const top = new THREE.SphereGeometry(0.045, 16, 12);
    top.translate(0, 1.04, 0);
    parts.push(["glow", top]);
  }
  if (kind === "k") {
    const upright = new RoundedBoxGeometry(0.085, 0.27, 0.085, 2, 0.02);
    upright.translate(0, 1.08, 0);
    const across = new RoundedBoxGeometry(0.23, 0.075, 0.085, 2, 0.02);
    across.translate(0, 1.12, 0);
    parts.push(["trim", upright], ["trim", across]);
  }
  return parts;
}

function createGlowRing(radius, height) {
  const ring = new THREE.TorusGeometry(radius, 0.007, 6, 64);
  ring.rotateX(Math.PI / 2);
  ring.translate(0, height, 0);
  return ring;
}

// Готовые формы каждой фигуры. Их делят все одинаковые фигуры на доске.
const shapes = new Map();

function getShape(kind) {
  if (!shapes.has(kind)) {
    const parts = [["body", lathe(PROFILES[kind]())], ...createExtras(kind)];
    parts.push(["glow", createGlowRing({ p: 0.255, r: 0.295, n: 0.295, b: 0.285, q: 0.315, k: 0.315 }[kind], 0.076)]);
    shapes.set(kind, parts);
  }
  return shapes.get(kind);
}

// kind — буква фигуры (p, n, b, r, q, k), side — white или black.
export function createChessPiece(kind, side, materials) {
  const group = new THREE.Group();
  for (const [role, geometry] of getShape(kind)) {
    const material = role === "glow" ? materials[`${side}Glow`]
      : role === "trim" ? materials[`${side}Trim`] : materials[side];
    const mesh = new THREE.Mesh(geometry, material);
    mesh.castShadow = role !== "glow";
    mesh.receiveShadow = role === "body";
    group.add(mesh);
  }
  // Кони стоят боком, чтобы игрок видел голову, а не затылок: белые смотрят влево, чёрные вправо.
  group.rotation.y = side === "white" ? Math.PI : 0;
  group.userData.kind = kind;
  return group;
}

// ---------- Шашки ----------

const CHECKER = [
  [0, 0], [0.37, 0], [0.385, 0.012], [0.39, 0.03], [0.385, 0.05], [0.37, 0.06], [0.39, 0.075],
  [0.39, 0.1], [0.375, 0.118], [0.33, 0.126], [0.3, 0.115], [0.29, 0.122], [0.21, 0.122],
  [0.2, 0.112], [0.12, 0.112], [0.11, 0.122], [0, 0.122],
];

let checkerShape = null;

export function createChecker(isKing, side, materials) {
  checkerShape ??= {
    body: lathe(CHECKER),
    ring: createGlowRing(0.25, 0.123),
    crown: (() => {
      const items = [];
      for (let index = 0; index < 6; index += 1) {
        const angle = (index / 6) * Math.PI * 2;
        const spike = new THREE.ConeGeometry(0.035, 0.11, 6);
        spike.translate(Math.cos(angle) * 0.18, 0.3, Math.sin(angle) * 0.18);
        items.push(spike);
      }
      const band = new THREE.CylinderGeometry(0.2, 0.22, 0.06, 40, 1, true);
      band.translate(0, 0.25, 0);
      items.push(band);
      return items;
    })(),
  };
  const group = new THREE.Group();
  const add = (geometry, material, y = 0, cast = true) => {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.y = y;
    mesh.castShadow = cast;
    mesh.receiveShadow = true;
    group.add(mesh);
  };
  add(checkerShape.body, materials[side]);
  add(checkerShape.ring, materials[`${side}Glow`], 0, false);
  // Дамка — две шашки друг на друге и корона.
  if (isKing) {
    add(checkerShape.body, materials[side], 0.125);
    add(checkerShape.ring, materials[`${side}Glow`], 0.125, false);
    for (const part of checkerShape.crown) add(part, materials[`${side}Trim`], 0.02);
  }
  return group;
}
