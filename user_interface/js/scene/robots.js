// Единственная визуальная модель Джарвиса. Голосовые настройки не меняют робота.
import * as THREE from "three";
import { getJarvisAppearance } from "../agents.js";
import { ARMOUR_HEIGHT, ARMOUR_SCALE, createArmour } from "./armour_head.js";
import { createLamp, createMaterials } from "./robot_parts.js";

const ROBOT_SCALE = 0.62;
const EYE_POWER = 1.1;

export async function createRobot(_voiceId, theme) {
  const appearance = getJarvisAppearance();
  const colors = { ...theme, ...appearance.palette };
  const { group: figure, head, state } = await createArmour(colors, "jarvis");
  figure.scale.setScalar(ROBOT_SCALE * ARMOUR_SCALE);
  figure.position.y = ROBOT_SCALE * ARMOUR_HEIGHT;

  const group = new THREE.Group();
  group.add(figure);
  const eyes = {
    userData: { power: EYE_POWER },
    set emissiveIntensity(value) { state.power.value = value; },
  };
  const lamp = createLamp(colors);
  createMaterials(colors);
  return { group, head, lamps: [eyes, lamp], animate: () => {} };
}
