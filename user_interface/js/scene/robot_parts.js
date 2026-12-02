// Материалы и мелкие детали роботов: кольца, диски, шланги и лампы.

import * as THREE from "three";
import { pseudoRandom } from "./timeline.js";

const TEXTURE_SIZE = 1024;

// Рисует швы между панелями, заклёпки и прорези. Светлое выпирает, тёмное вдавлено.
function drawPanels(context, size) {
  context.fillStyle = "#808080";
  context.fillRect(0, 0, size, size);
  const cell = size / 8;
  context.lineWidth = 3;
  context.strokeStyle = "#202020";
  for (let row = 0; row < 8; row += 1) {
    let column = 0;
    while (column < 8) {
      const seed = row * 8 + column;
      const span = Math.min(8 - column, 1 + Math.floor(pseudoRandom(seed) * 3));
      const [x, y, width] = [column * cell, row * cell, span * cell];
      context.strokeRect(x + 2, y + 2, width - 4, cell - 4);
      if (pseudoRandom(seed + 0.3) > 0.55) {
        context.fillStyle = "#b8b8b8";
        for (const rivet of [x + 14, x + width - 14]) {
          context.beginPath();
          context.arc(rivet, y + 14, 4, 0, Math.PI * 2);
          context.fill();
        }
      }
      if (pseudoRandom(seed + 0.6) > 0.72) {
        context.fillStyle = "#2c2c2c";
        for (let slot = 0; slot < 4; slot += 1) {
          context.fillRect(x + cell * 0.25, y + cell * (0.28 + slot * 0.13), cell * 0.5, 5);
        }
      }
      column += span;
    }
  }
}

function drawScratches(context, size) {
  context.fillStyle = "#b0b0b0";
  context.fillRect(0, 0, size, size);
  for (let index = 0; index < 900; index += 1) {
    const x = pseudoRandom(index) * size;
    const y = pseudoRandom(index + 0.4) * size;
    const length = 4 + pseudoRandom(index + 0.8) ** 4 * 110;
    const angle = pseudoRandom(index + 0.2) * Math.PI;
    const shade = Math.round(90 + pseudoRandom(index + 0.6) * 165);
    context.strokeStyle = `rgb(${shade} ${shade} ${shade} / 45%)`;
    context.lineWidth = 0.6 + pseudoRandom(index + 0.1);
    context.beginPath();
    context.moveTo(x, y);
    context.lineTo(x + Math.cos(angle) * length, y + Math.sin(angle) * length);
    context.stroke();
  }
}

function createTexture(draw, repeat) {
  const canvas = document.createElement("canvas");
  canvas.width = TEXTURE_SIZE;
  canvas.height = TEXTURE_SIZE;
  draw(canvas.getContext("2d"), TEXTURE_SIZE);
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(repeat, repeat);
  texture.anisotropy = 8;
  return texture;
}

// Рисунок металла у всех роботов один, отличаются только цвета.
let savedTextures = null;

export function createMaterials(theme) {
  savedTextures ??= {
    panels: createTexture(drawPanels, 1), scratches: createTexture(drawScratches, 1.5),
  };
  const { panels, scratches } = savedTextures;
  const createMetal = (color, roughness, bump) => new THREE.MeshPhysicalMaterial({
    color, metalness: 0.92, roughness, roughnessMap: scratches,
    bumpMap: bump ? panels : null, bumpScale: bump, clearcoat: 0.35, clearcoatRoughness: 0.25,
  });
  return {
    armour: createMetal(theme.armour, 0.5, 2.4),
    plate: createMetal(theme.plate, 0.42, 0),
    frame: createMetal(new THREE.Color(theme.frame).multiplyScalar(0.55), 0.7, 0),
    chrome: new THREE.MeshPhysicalMaterial({ color: theme.plate, metalness: 1, roughness: 0.04 }),
    trim: createMetal(theme.trim ?? theme.plate, 0.34, 0),
    rubber: new THREE.MeshStandardMaterial({ color: 0x0d0e10, roughness: 0.82, metalness: 0.1 }),
    // Настоящее преломление рисует всю сцену второй раз, поэтому стекло просто прозрачное.
    glass: new THREE.MeshPhysicalMaterial({
      color: 0xffffff, transparent: true, opacity: 0.16, roughness: 0.03, metalness: 0,
      clearcoat: 1, depthWrite: false,
    }),
  };
}

// Светящиеся детали. Их яркость меняется вместе с голосом.
export function createLamp(theme) {
  return new THREE.MeshStandardMaterial({
    color: 0x000000, emissive: theme.light, emissiveIntensity: 3, roughness: 0.4,
  });
}

export function place(mesh, [x, y, z], [turnX, turnY, turnZ] = [0, 0, 0]) {
  mesh.position.set(x, y, z);
  mesh.rotation.set(turnX, turnY, turnZ);
  return mesh;
}

export function createRing(radius, thickness, material, arc = Math.PI * 2) {
  return new THREE.Mesh(new THREE.TorusGeometry(radius, thickness, 18, 96, arc), material);
}

// Круглая деталь с фаской. Лежит лицом вперёд, к зрителю.
export function createDisc(radius, height, material) {
  const edge = Math.min(height * 0.35, radius * 0.2);
  const profile = [
    [0, 0], [radius - edge, 0], [radius, edge], [radius, height - edge],
    [radius - edge, height], [0, height],
  ].map(([x, y]) => new THREE.Vector2(x, y));
  const geometry = new THREE.LatheGeometry(profile, 64);
  geometry.rotateX(Math.PI / 2);
  return new THREE.Mesh(geometry, material);
}

// Гофрированный шланг: рёбра идут по всей длине, на концах металлические муфты.
export function createHose(points, radius, materials) {
  const curve = new THREE.CatmullRomCurve3(points.map((point) => new THREE.Vector3(...point)));
  const group = new THREE.Group();
  group.add(new THREE.Mesh(
    new THREE.TubeGeometry(curve, 96, radius * 0.82, 20), materials.rubber));
  const count = Math.round(curve.getLength() / (radius * 0.62));
  const ribs = new THREE.InstancedMesh(
    new THREE.TorusGeometry(radius * 0.84, radius * 0.17, 10, 28), materials.rubber, count);
  const item = new THREE.Object3D();
  for (let index = 0; index < count; index += 1) {
    const part = (index + 0.5) / count;
    item.position.copy(curve.getPointAt(part));
    item.lookAt(item.position.clone().add(curve.getTangentAt(part)));
    item.updateMatrix();
    ribs.setMatrixAt(index, item.matrix);
  }
  group.add(ribs);
  for (const part of [0.015, 0.985]) {
    const clamp = new THREE.Mesh(
      new THREE.CylinderGeometry(radius * 1.16, radius * 1.16, radius * 1.7, 32).rotateX(Math.PI / 2),
      materials.frame);
    clamp.position.copy(curve.getPointAt(part));
    clamp.lookAt(clamp.position.clone().add(curve.getTangentAt(part)));
    group.add(clamp);
  }
  return group;
}
