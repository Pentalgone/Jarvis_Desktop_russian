// Собирает из деталей брони голову с шеей и плечами.

import * as THREE from "three";
import { createArmourState, createPart } from "./armour.js";
import { findCenter, PIECES } from "./armour_pieces.js";

// С этим размером и на этой высоте Джарвис стоит вровень с остальными роботами.
export const ARMOUR_SCALE = 1.04;
export const ARMOUR_HEIGHT = 0.44;
// Вокруг этой точки поворачивается голова.
export const NECK = new THREE.Vector3(0, -0.62, -0.1);

// light — цвет глаз и ламп. Возвращает фигуру, голову, шлем и общие значения брони.
// folder — папка робота в models/armour.
export async function createArmour({ light }, folder = "jarvis") {
  const state = createArmourState({ light });
  const [helmet, neck, collar] = await Promise.all(
    ["helmet", "neck", "collar"].map((name) => createPart(folder, name, state)));
  const group = new THREE.Group();
  const head = new THREE.Group();
  head.position.copy(NECK);
  helmet.position.copy(NECK).negate();
  head.add(helmet);
  group.add(head, neck, collar);
  return { group, head, helmet, state };
}

// Та же броня отдельными кусками для заставки. Растёт только маска, остальные куски летают.
export async function createPieces({ light }) {
  const state = createArmourState({ light });
  const group = new THREE.Group();
  const pieces = {};
  await Promise.all(Object.entries(PIECES).map(async ([name, piece]) => {
    const own = name === "mask" ? state : { ...state, growth: { value: 100 } };
    const mesh = await createPart("jarvis", piece.source, own, piece);
    const center = findCenter(mesh.geometry, new THREE.Vector3());
    const pivot = new THREE.Group();
    pivot.position.copy(center);
    mesh.position.copy(center).negate();
    pivot.add(mesh);
    group.add(pivot);
    pieces[name] = { pivot, center, uniforms: mesh.userData.uniforms };
  }));
  return { group, pieces, state };
}
