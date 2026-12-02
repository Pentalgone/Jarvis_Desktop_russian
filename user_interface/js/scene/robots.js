// Роботы-агенты. Шлем и плечи каждого лепит программа tools/build_armour.py, а здесь
// добавляются подвижные детали. Ламп внутри роботов нет: когда их число меняется,
// видеокарта заново готовит все материалы, и зал замирает.

import * as THREE from "three";
import { getAgent } from "../agents.js";
import { ARMOUR_HEIGHT, ARMOUR_SCALE, createArmour, NECK } from "./armour_head.js";
import {
  createDisc, createHose, createLamp, createMaterials, createRing, place,
} from "./robot_parts.js";

const SIDES = [-1, 1];
const FLAT = Math.PI / 2;
const ROBOT_SCALE = 0.62;
// Яркость глаз по сравнению с остальными лампами.
const EYE_POWER = 1.1;

// Ставит деталь на голову. Положение удобнее считать от середины шлема.
function attach(head, mesh, [x, y, z], rotation) {
  head.add(place(mesh, [x - NECK.x, y - NECK.y, z - NECK.z], rotation));
  return mesh;
}

// Сигнал: две тонкие антенны и гофрированные шланги от маски к ранцу.
function addRadio({ head, figure }, materials, lamp) {
  const { chrome, frame } = materials;
  for (const side of SIDES) {
    const height = side > 0 ? 0.92 : 0.5;
    const mast = new THREE.Group();
    const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.005, 0.014, height, 24), chrome);
    const base = new THREE.Mesh(new THREE.CylinderGeometry(0.026, 0.034, 0.13, 32), frame);
    const tip = new THREE.Mesh(new THREE.SphereGeometry(0.014, 24, 16), lamp);
    mast.add(
      place(base, [0, 0.04, 0]), place(rod, [0, height / 2, 0]), place(tip, [0, height, 0]));
    attach(head, mast, [side * 0.735, 0.2, -0.12], [-0.22, 0, side * -0.06]);
    figure.add(createHose([
      [side * 0.34, -0.86, 0.5], [side * 0.5, -1.08, 0.74], [side * 0.8, -1.2, 0.6],
      [side * 1.02, -1.16, 0.14], [side * 0.9, -1.1, -0.5],
    ], 0.043, materials));
  }
  return () => {};
}

// Гребень повторяет линию головы и уходит назад. Рисуем его сбоку.
function createFin(depth, inset) {
  const shape = new THREE.Shape();
  shape.moveTo(-0.42 + inset, 0.9);
  shape.quadraticCurveTo(-0.1, 1.1 - inset, 0.35, 1.17 - inset);
  shape.quadraticCurveTo(0.72, 1.2 - inset, 1.1 - inset * 2, 1.06 - inset);
  shape.quadraticCurveTo(0.9, 0.94, 0.74, 0.66);
  shape.quadraticCurveTo(0.2, 1, -0.42 + inset, 0.9);
  return new THREE.ExtrudeGeometry(shape, {
    depth, curveSegments: 48, bevelSize: 0.01, bevelThickness: 0.014, bevelSegments: 6,
  });
}

// Вектор: низкий обтекаемый гребень из двух слоёв металла.
function addFin({ head }, { plate, armour }) {
  for (const [depth, inset, material] of [[0.026, 0, plate], [0.066, 0.05, armour]]) {
    const fin = new THREE.Mesh(createFin(depth, inset), material);
    attach(head, fin, [-depth / 2, 0, 0.1], [0, FLAT, 0]);
  }
  return () => {};
}

// Кузнец: шланги от респиратора уходят за спину, у виска стоит фонарь.
function addHoses({ head, figure }, materials, lamp) {
  const { frame, plate } = materials;
  for (const side of SIDES) {
    for (const shift of [0, 0.11]) {
      figure.add(createHose([
        [side * 0.3, -0.8 - shift, 0.52], [side * (0.58 + shift), -1 - shift, 0.64],
        [side * (0.88 + shift), -1.04, 0.28], [side * (0.9 + shift), -0.98, -0.28],
        [side * 0.72, -1.06, -0.66],
      ], 0.046, materials));
    }
  }
  const torch = new THREE.Group();
  torch.add(new THREE.Mesh(new THREE.CylinderGeometry(0.056, 0.048, 0.26, 40), frame));
  torch.add(place(createRing(0.056, 0.011, plate), [0, 0.13, 0], [FLAT, 0, 0]));
  torch.add(place(createDisc(0.046, 0.01, lamp), [0, 0.125, 0], [-FLAT, 0, 0]));
  attach(head, torch, [0.66, 0.46, 0.16], [FLAT, 0, 0]);
  return () => {};
}

// Аврора: парящий венец из колец и кристаллов, которые раскрываются от голоса.
function addCrown({ head }, { chrome, trim }, lamp) {
  const crown = new THREE.Group();
  crown.add(createRing(0.98, 0.011, trim), createRing(1.04, 0.0045, lamp));
  crown.add(createRing(1.3, 0.004, trim, Math.PI));
  const crystals = Array.from({ length: 21 }, (_, index) => {
    const angle = -0.25 + (Math.PI + 0.5) * (index / 20);
    const material = index % 2 ? chrome : lamp;
    const crystal = new THREE.Mesh(new THREE.OctahedronGeometry(0.036), material);
    crystal.scale.set(0.6, 1.8 + Math.max(0, Math.sin(angle)) * 2.4, 0.6);
    crystal.rotation.z = angle - FLAT;
    crown.add(crystal);
    return { crystal, angle };
  });
  attach(head, crown, [0, 0.2, -0.62]);
  return (time, level) => {
    crown.rotation.z = Math.sin(time * 0.5) * 0.05;
    crystals.forEach(({ crystal, angle }, index) => {
      const distance = 1.17 + level * 0.2 * (0.5 + 0.5 * Math.sin(time * 8 + index));
      crystal.position.set(Math.cos(angle) * distance, Math.sin(angle) * distance, 0);
      crystal.rotation.y = time * 0.7 + index;
    });
  };
}

// Эхо: от одной стороны головы отлетают кристаллические осколки и возвращаются.
function addShards({ head }, { chrome, armour }, lamp) {
  const materials = [chrome, armour, chrome, lamp];
  const shards = Array.from({ length: 54 }, (_, index) => {
    const size = 0.022 + (index % 5) * 0.012;
    const shard = new THREE.Mesh(
      new THREE.OctahedronGeometry(size), materials[index % materials.length]);
    return attach(head, shard, [0, 0, 0]);
  });
  return (time, level) => {
    shards.forEach((shard, index) => {
      const part = (index * 0.381 + time * 0.06) % 1;
      const spread = 0.74 + part * (0.6 + level * 0.5);
      const angle = (index * 2.399) % 2.7 - 0.75;
      const depth = ((index * 0.7) % 1.2) - 0.75;
      shard.position.set(
        Math.cos(angle) * spread, Math.sin(angle) * spread + 0.75, depth - NECK.z);
      shard.rotation.set(time * 0.8 + index, time * 0.6, index);
      const size = Math.sin(part * Math.PI);
      shard.scale.set(size * 0.55, size * 1.7, size * 0.55);
    });
  };
}

// Папка с моделью и подвижные детали каждого робота.
const ROBOTS = {
  recordings: { folder: "jarvis" },
  jarvis_deep: { folder: "jarvis_deep" },
  jarvis_radio: { folder: "jarvis_radio", addDetails: addRadio },
  dmitri: { folder: "dmitri", addDetails: addFin },
  ruslan: { folder: "ruslan", addDetails: addHoses },
  irina: { folder: "irina", addDetails: addCrown },
  clone: { folder: "clone", addDetails: addShards },
};

// Цвета робота не зависят от темы окна, от неё берутся только отражения и туман.
export async function createRobot(voiceId, theme) {
  const { folder, addDetails } = ROBOTS[voiceId] ?? ROBOTS.recordings;
  const colors = { ...theme, ...getAgent(voiceId).palette };
  const { group: figure, head, state } = await createArmour(colors, folder);
  const group = new THREE.Group();
  figure.scale.setScalar(ROBOT_SCALE * ARMOUR_SCALE);
  figure.position.y = ROBOT_SCALE * ARMOUR_HEIGHT;
  group.add(figure);
  // Яркость глаз меняется так же, как у обычных ламп.
  const eyes = {
    userData: { power: EYE_POWER },
    set emissiveIntensity(value) { state.power.value = value; },
  };
  const lamp = createLamp(colors);
  const animate = addDetails?.({ head, figure }, createMaterials(colors), lamp) ?? (() => {});
  return { group, head, lamps: [eyes, lamp], animate };
}
