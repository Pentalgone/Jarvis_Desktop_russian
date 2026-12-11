// Детализированный оригинальный андроид Pentalgone JARVIS.
// Процедурная модель: открытое выразительное лицо, многослойная керамика,
// графитовый каркас и тонкие голубые световые акценты. Без чужих образов.

import * as THREE from "three";
import { getJarvisAppearance } from "../agents.js";
import { createLamp } from "./robot_parts.js";

const ROBOT_SCALE = 0.62;
const ARMOUR_SCALE = 1.04;

function material(color, roughness = 0.3, metalness = 0.72, extra = {}) {
  return new THREE.MeshPhysicalMaterial({
    color, roughness, metalness, clearcoat: 0.88, clearcoatRoughness: 0.16,
    ...extra,
  });
}

function ellipsoid(parent, geometry, surface, position, scale, rotation) {
  const mesh = new THREE.Mesh(geometry, surface);
  mesh.position.set(...position);
  mesh.scale.set(...scale);
  if (rotation) mesh.rotation.set(...rotation);
  parent.add(mesh);
  return mesh;
}

function tube(parent, points, radius, surface, segments = 36) {
  const curve = new THREE.CatmullRomCurve3(
    points.map(([x, y, z]) => new THREE.Vector3(x, y, z)),
  );
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, segments, radius, 10, false), surface);
  parent.add(mesh);
  return mesh;
}

function panel(parent, points, depth, surface, z = 0) {
  const shape = new THREE.Shape();
  points.forEach(([x, y], index) => {
    if (index === 0) shape.moveTo(x, y);
    else shape.lineTo(x, y);
  });
  shape.closePath();
  const mesh = new THREE.Mesh(
    new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: true, bevelSegments: 3, steps: 1, bevelSize: 0.025, bevelThickness: 0.025 }),
    surface,
  );
  mesh.position.z = z;
  parent.add(mesh);
  return mesh;
}

function buildHead(head, surfaces, eyeMaterial) {
  const { ceramic, graphite, dark, chrome, seam, accent } = surfaces;
  const sphere = new THREE.SphereGeometry(1, 64, 48);

  // Узкий человеческий силуэт с отдельной лицевой панелью.
  ellipsoid(head, sphere, ceramic, [0, 0.01, 0], [0.57, 0.76, 0.46]);
  ellipsoid(head, sphere, ceramic, [0, -0.34, 0.09], [0.49, 0.43, 0.405]);
  ellipsoid(head, sphere, ceramic, [0, -0.57, 0.12], [0.31, 0.19, 0.31]);

  // Верхняя панель-«корона» и графитовые виски.
  const crown = new THREE.Mesh(
    new THREE.SphereGeometry(0.59, 64, 36, 0, Math.PI * 2, 0, 1.16), graphite,
  );
  crown.position.set(0, 0.13, -0.025);
  crown.scale.set(1, 1.13, 0.83);
  head.add(crown);
  for (const side of [-1, 1]) {
    ellipsoid(head, sphere, graphite, [side * 0.545, -0.015, 0.015], [0.105, 0.37, 0.27], [0, 0, -side * 0.08]);
    ellipsoid(head, sphere, chrome, [side * 0.59, -0.12, 0.04], [0.045, 0.19, 0.15]);
    ellipsoid(head, sphere, dark, [side * 0.605, -0.025, 0.14], [0.028, 0.10, 0.075]);
    // Небольшие акустические прорези на висках.
    for (let i = 0; i < 3; i++) {
      tube(head, [[side * 0.57, -0.23 + i * 0.07, 0.20], [side * 0.60, -0.23 + i * 0.07, 0.20]], 0.012, accent, 6);
    }
    ellipsoid(head, sphere, ceramic, [side * 0.245, -0.15, 0.39], [0.205, 0.17, 0.115]);
  }

  // Глубокие глазницы с голубой оптикой и светлыми отражателями.
  for (const side of [-1, 1]) {
    ellipsoid(head, sphere, dark, [side * 0.225, 0.10, 0.421], [0.19, 0.115, 0.07]);
    ellipsoid(head, sphere, eyeMaterial, [side * 0.225, 0.10, 0.475], [0.132, 0.052, 0.027]);
    ellipsoid(head, sphere, chrome, [side * 0.225, 0.10, 0.497], [0.026, 0.034, 0.012]);
    tube(head, [[side * 0.39, 0.23, 0.405], [side * 0.24, 0.27, 0.455], [side * 0.09, 0.245, 0.43]], 0.028, graphite, 24);
  }

  // Переносица, аккуратный нос и спокойная линия рта.
  ellipsoid(head, sphere, ceramic, [0, -0.015, 0.435], [0.085, 0.205, 0.105]);
  ellipsoid(head, sphere, ceramic, [0, -0.17, 0.49], [0.105, 0.075, 0.09]);
  ellipsoid(head, sphere, dark, [-0.052, -0.205, 0.545], [0.027, 0.014, 0.012]);
  ellipsoid(head, sphere, dark, [0.052, -0.205, 0.545], [0.027, 0.014, 0.012]);
  tube(head, [[-0.14, -0.39, 0.465], [-0.07, -0.405, 0.49], [0, -0.41, 0.495], [0.07, -0.405, 0.49], [0.14, -0.39, 0.465]], 0.010, dark, 28);

  // Скуловые пластины и тонкие технологические швы.
  for (const side of [-1, 1]) {
    tube(head, [[side * 0.46, -0.18, 0.32], [side * 0.40, -0.34, 0.37], [side * 0.26, -0.48, 0.40]], 0.012, chrome, 24);
    tube(head, [[side * 0.12, -0.52, 0.405], [side * 0.22, -0.58, 0.37], [side * 0.29, -0.55, 0.33]], 0.009, seam, 16);
  }
  // Небольшой световой индикатор на затылочной дуге.
  ellipsoid(head, sphere, accent, [0, 0.60, -0.31], [0.08, 0.025, 0.025]);
}

function buildArm(figure, side, surfaces) {
  const { ceramic, graphite, dark, chrome, accent } = surfaces;
  const sphere = new THREE.SphereGeometry(1, 40, 28);
  const shoulder = new THREE.Group();
  shoulder.position.set(side * 0.79, -0.82, -0.015);
  figure.add(shoulder);

  // Шарнир и крупная скульптурная плечевая бронепанель.
  ellipsoid(shoulder, sphere, dark, [0, 0, 0], [0.31, 0.34, 0.32]);
  ellipsoid(shoulder, sphere, ceramic, [side * 0.035, -0.02, 0.055], [0.34, 0.30, 0.36], [0, 0, side * -0.12]);
  ellipsoid(shoulder, sphere, chrome, [0, -0.015, 0.34], [0.17, 0.20, 0.045]);
  ellipsoid(shoulder, sphere, accent, [0, -0.015, 0.382], [0.035, 0.11, 0.012]);

  // Верхняя рука и внешний сегмент предплечья.
  const upper = new THREE.Group();
  upper.position.set(side * 0.08, -0.23, 0);
  shoulder.add(upper);
  ellipsoid(upper, sphere, graphite, [side * 0.015, -0.25, 0], [0.235, 0.37, 0.245], [0, 0, side * -0.08]);
  ellipsoid(upper, sphere, ceramic, [side * 0.025, -0.25, 0.12], [0.22, 0.34, 0.18], [0, 0, side * -0.08]);
  ellipsoid(upper, sphere, chrome, [0, -0.49, 0.06], [0.19, 0.085, 0.20]);
  ellipsoid(upper, sphere, dark, [0, -0.50, 0.20], [0.11, 0.035, 0.025]);

  const forearm = new THREE.Group();
  forearm.position.set(side * 0.025, -0.52, 0.015);
  upper.add(forearm);
  ellipsoid(forearm, sphere, dark, [0, -0.23, 0], [0.205, 0.31, 0.21]);
  ellipsoid(forearm, sphere, ceramic, [0, -0.22, 0.09], [0.205, 0.30, 0.18], [0, 0, side * 0.04]);
  ellipsoid(forearm, sphere, chrome, [0, -0.04, 0.12], [0.17, 0.07, 0.16]);
  tube(forearm, [[-side * 0.11, -0.22, 0.245], [-side * 0.06, -0.34, 0.245], [side * 0.06, -0.39, 0.22]], 0.014, graphite, 18);
  // Компактная ладонь с сегментированными пальцами.
  ellipsoid(forearm, sphere, graphite, [0, -0.52, 0.04], [0.14, 0.16, 0.14]);
  for (let finger = -1; finger <= 1; finger++) {
    ellipsoid(forearm, sphere, ceramic, [finger * 0.075, -0.64, 0.09], [0.045, 0.105, 0.055], [0, 0, finger * -0.08]);
  }
}

function buildBody(figure, surfaces, chestLamp) {
  const { ceramic, graphite, dark, chrome, seam, accent } = surfaces;
  const sphere = new THREE.SphereGeometry(1, 56, 40);

  // Подвижная шея, сервопривод и двойное кольцо воротника.
  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.22, 0.48, 48), graphite);
  neck.position.set(0, -0.50, -0.015);
  figure.add(neck);
  const neckCore = new THREE.Mesh(new THREE.CylinderGeometry(0.105, 0.13, 0.38, 32), chrome);
  neckCore.position.set(0, -0.50, 0.015);
  figure.add(neckCore);
  for (const [radius, y, thickness] of [[0.235, -0.65, 0.045], [0.205, -0.43, 0.022]]) {
    const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, thickness, 16, 72), chrome);
    ring.rotation.x = Math.PI / 2;
    ring.position.y = y;
    figure.add(ring);
  }

  // Силуэт груди: графитовый внутренний корпус и светлые анатомические панели.
  ellipsoid(figure, sphere, graphite, [0, -1.02, -0.02], [0.78, 0.59, 0.40]);
  ellipsoid(figure, sphere, ceramic, [0, -0.83, 0.035], [0.92, 0.36, 0.43]);
  ellipsoid(figure, sphere, ceramic, [0, -1.12, 0.035], [0.72, 0.40, 0.39]);

  // Две ключичные панели с фасками и симметричными световыми швами.
  for (const side of [-1, 1]) {
    ellipsoid(figure, sphere, chrome, [side * 0.39, -0.72, 0.30], [0.36, 0.16, 0.13], [0, 0, side * -0.17]);
    ellipsoid(figure, sphere, ceramic, [side * 0.53, -0.91, 0.31], [0.39, 0.25, 0.17], [0, 0, side * -0.22]);
    tube(figure, [[side * 0.13, -0.70, 0.42], [side * 0.34, -0.77, 0.45], [side * 0.62, -0.88, 0.39]], 0.014, seam, 24);
    ellipsoid(figure, sphere, dark, [side * 0.48, -1.10, 0.36], [0.19, 0.12, 0.075]);
    ellipsoid(figure, sphere, accent, [side * 0.48, -1.10, 0.425], [0.11, 0.025, 0.018]);
  }

  // Центральный фирменный модуль Pentalgone — узкий световой элемент, не реактор.
  ellipsoid(figure, sphere, dark, [0, -0.99, 0.435], [0.145, 0.205, 0.065]);
  ellipsoid(figure, sphere, chrome, [0, -0.99, 0.482], [0.085, 0.15, 0.025]);
  const chest = ellipsoid(figure, sphere, chestLamp, [0, -0.99, 0.512], [0.035, 0.105, 0.018]);
  chest.userData.isJarvisChestLight = true;

  // Нижняя центральная пластина и тонкие вертикальные вентиляционные каналы.
  panel(figure, [[-0.30, -1.22], [-0.22, -1.42], [0.22, -1.42], [0.30, -1.22]], 0.06, graphite, 0.36);
  for (const side of [-1, 1]) {
    for (let line = 0; line < 3; line++) {
      tube(figure, [[side * (0.18 + line * 0.055), -1.22, 0.43], [side * (0.16 + line * 0.055), -1.32, 0.43]], 0.009, chrome, 8);
    }
  }

  buildArm(figure, -1, surfaces);
  buildArm(figure, 1, surfaces);
}

export async function createRobot(_voiceId, theme) {
  const appearance = getJarvisAppearance();
  const colors = { ...theme, ...appearance.palette };
  const surfaces = {
    ceramic: material(0xd5dee7, 0.23, 0.62),
    graphite: material(0x202a36, 0.30, 0.84),
    dark: material(0x080e17, 0.19, 0.48),
    chrome: material(0x91aec3, 0.16, 0.94),
    seam: material(0x536d82, 0.28, 0.8),
    accent: material(0x45cfff, 0.2, 0.55, { emissive: 0x147da9, emissiveIntensity: 0.65 }),
  };
  const eyeMaterial = new THREE.MeshStandardMaterial({
    color: 0xb5f2ff, emissive: 0x42cfff, emissiveIntensity: 1.45,
    metalness: 0.16, roughness: 0.12,
  });
  eyeMaterial.userData.power = 1.1;
  const chestLamp = createLamp({ ...colors, light: 0x63d9ff });
  chestLamp.userData.power = 0.65;

  const figure = new THREE.Group();
  const head = new THREE.Group();
  head.position.set(0, 0.52, 0.015);
  figure.add(head);
  buildHead(head, surfaces, eyeMaterial);
  buildBody(figure, surfaces, chestLamp);

  figure.scale.setScalar(ROBOT_SCALE * ARMOUR_SCALE);
  figure.position.y = ROBOT_SCALE * 0.38;

  const group = new THREE.Group();
  group.add(figure);
  return { group, head, lamps: [eyeMaterial, chestLamp], animate: () => {} };
}
