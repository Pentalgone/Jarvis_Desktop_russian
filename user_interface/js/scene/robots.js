// Оригинальный человекоподобный андроид Pentalgone JARVIS.
// Геометрия создаётся процедурно: модель не зависит от старых файлов шлема и брони.

import * as THREE from "three";
import { getJarvisAppearance } from "../agents.js";
import { createLamp } from "./robot_parts.js";

const ROBOT_SCALE = 0.62;
const ARMOUR_SCALE = 1.04;

function material(color, roughness = 0.34, metalness = 0.72) {
  return new THREE.MeshPhysicalMaterial({
    color, roughness, metalness, clearcoat: 0.72, clearcoatRoughness: 0.2,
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

function tube(parent, points, radius, surface, segments = 32) {
  const curve = new THREE.CatmullRomCurve3(
    points.map(([x, y, z]) => new THREE.Vector3(x, y, z)),
  );
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, segments, radius, 8, false), surface);
  parent.add(mesh);
  return mesh;
}

function buildHead(head, surfaces, eyeMaterial) {
  const { ceramic, graphite, dark, chrome } = surfaces;
  const sphere = new THREE.SphereGeometry(1, 48, 36);

  // Мягкая форма черепа и челюсти вместо закрытого металлического шлема.
  ellipsoid(head, sphere, ceramic, [0, 0.02, 0], [0.62, 0.79, 0.49]);
  ellipsoid(head, sphere, ceramic, [0, -0.36, 0.105], [0.51, 0.43, 0.43]);
  ellipsoid(head, sphere, ceramic, [0, -0.58, 0.12], [0.29, 0.19, 0.34]);

  // Верхняя графитовая панель повторяет линию волос, но оставляет лицо открытым.
  const crown = new THREE.Mesh(
    new THREE.SphereGeometry(0.635, 48, 28, 0, Math.PI * 2, 0, 1.18),
    graphite,
  );
  crown.position.set(0, 0.11, -0.015);
  crown.scale.set(1, 1.12, 0.82);
  head.add(crown);

  // Виски и аккуратные боковые панели.
  for (const side of [-1, 1]) {
    ellipsoid(head, sphere, graphite, [side * 0.59, -0.02, 0.015], [0.105, 0.39, 0.28], [0, 0, side * -0.08]);
    ellipsoid(head, sphere, chrome, [side * 0.65, -0.12, 0.035], [0.045, 0.18, 0.16]);
    ellipsoid(head, sphere, dark, [side * 0.65, -0.04, 0.12], [0.035, 0.105, 0.085]);
    ellipsoid(head, sphere, ceramic, [side * 0.265, -0.13, 0.405], [0.22, 0.18, 0.12]);
  }

  // Глубокие глазницы, светящиеся линзы и небольшие зрачки.
  for (const side of [-1, 1]) {
    ellipsoid(head, sphere, dark, [side * 0.245, 0.105, 0.438], [0.205, 0.125, 0.075]);
    ellipsoid(head, sphere, eyeMaterial, [side * 0.245, 0.105, 0.492], [0.145, 0.064, 0.035]);
    ellipsoid(head, sphere, chrome, [side * 0.245, 0.105, 0.52], [0.035, 0.045, 0.018]);
    tube(head, [
      [side * 0.43, 0.235, 0.43],
      [side * 0.27, 0.285, 0.475],
      [side * 0.11, 0.255, 0.46],
    ], 0.035, graphite, 20);
  }

  // Нос, переносица и едва заметная линия рта.
  ellipsoid(head, sphere, ceramic, [0, -0.02, 0.47], [0.105, 0.23, 0.12]);
  ellipsoid(head, sphere, ceramic, [0, -0.19, 0.53], [0.12, 0.09, 0.105]);
  ellipsoid(head, sphere, graphite, [-0.065, -0.22, 0.565], [0.035, 0.022, 0.018]);
  ellipsoid(head, sphere, graphite, [0.065, -0.22, 0.565], [0.035, 0.022, 0.018]);
  tube(head, [
    [-0.16, -0.405, 0.49], [-0.08, -0.43, 0.515],
    [0, -0.438, 0.52], [0.08, -0.43, 0.515], [0.16, -0.405, 0.49],
  ], 0.012, dark, 28);

  // Тонкие технологические швы на скулах и подбородке.
  for (const side of [-1, 1]) {
    tube(head, [
      [side * 0.48, -0.22, 0.34],
      [side * 0.43, -0.36, 0.39],
      [side * 0.29, -0.49, 0.43],
    ], 0.009, chrome, 20);
  }
}

function buildBody(figure, surfaces, chestLamp) {
  const { ceramic, graphite, dark, chrome } = surfaces;
  const sphere = new THREE.SphereGeometry(1, 48, 32);

  // Шея подвижна вместе с головой, а плечи и корпус остаются устойчивыми.
  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.19, 0.25, 0.52, 40), graphite);
  neck.position.set(0, -0.53, -0.015);
  figure.add(neck);

  const collar = new THREE.Mesh(new THREE.TorusGeometry(0.25, 0.055, 14, 64), chrome);
  collar.position.set(0, -0.69, 0);
  collar.rotation.x = Math.PI / 2;
  figure.add(collar);

  ellipsoid(figure, sphere, graphite, [0, -1.04, -0.02], [0.78, 0.57, 0.39]);
  ellipsoid(figure, sphere, ceramic, [0, -0.82, 0.02], [0.94, 0.34, 0.43]);
  for (const side of [-1, 1]) {
    ellipsoid(figure, sphere, ceramic, [side * 0.78, -0.86, 0], [0.35, 0.34, 0.39], [0, 0, side * -0.18]);
    ellipsoid(figure, sphere, graphite, [side * 0.48, -1.18, 0.31], [0.22, 0.16, 0.07]);
  }

  // Центральная световая метка — фирменный элемент, а не декоративный реактор.
  ellipsoid(figure, sphere, dark, [0, -0.98, 0.405], [0.17, 0.22, 0.055]);
  const chest = ellipsoid(figure, sphere, chestLamp, [0, -0.98, 0.46], [0.045, 0.12, 0.025]);
  chest.userData.isJarvisChestLight = true;
}

export async function createRobot(_voiceId, theme) {
  const appearance = getJarvisAppearance();
  const colors = { ...theme, ...appearance.palette };
  const surfaces = {
    ceramic: material(0xc9d2dc, 0.27, 0.58),
    graphite: material(0x252d39, 0.32, 0.82),
    dark: material(0x080e17, 0.2, 0.45),
    chrome: material(0x8eabc0, 0.18, 0.92),
  };
  const eyeMaterial = new THREE.MeshStandardMaterial({
    color: 0x9beaff, emissive: 0x42cfff, emissiveIntensity: 1.1,
    metalness: 0.22, roughness: 0.18,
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
