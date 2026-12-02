// Снимает робота для портрета. Нужен только программе tools/create_portraits.py.

import * as THREE from "three";
import { getAgent } from "../agents.js";
import { DEFAULT_THEME, getTheme } from "../themes.js";
import { createRobot } from "./robots.js";
import { Studio } from "./studio.js";

const WIDTH = 640;
const HEIGHT = 560;

// Возвращает снимок с прозрачным фоном в виде адреса data:.
export async function drawPortrait(id) {
  const theme = getTheme(DEFAULT_THEME);
  const canvas = document.createElement("canvas");
  const studio = new Studio(canvas, theme, { isTransparent: true });
  const { scene, camera, renderer } = studio;
  const robot = await createRobot(id, theme);
  scene.add(robot.group);
  const key = new THREE.DirectionalLight(0xffffff, 1.6);
  key.position.set(-2, 3, 4);
  const back = new THREE.DirectionalLight(getAgent(id).palette.light, 3);
  back.position.set(3, 2, -3);
  scene.add(key, back);
  robot.head.rotation.set(0.02, -0.34, 0);
  robot.group.rotation.y = -0.12;
  for (const lamp of robot.lamps) lamp.emissiveIntensity = (lamp.userData.power ?? 1) * 1.6;
  robot.animate(1, 0.15);
  camera.aspect = WIDTH / HEIGHT;
  camera.position.set(0, 0.14, 3.3);
  camera.lookAt(0, 0.04, 0);
  camera.updateProjectionMatrix();
  renderer.setPixelRatio(1);
  renderer.setSize(WIDTH, HEIGHT, false);
  renderer.render(scene, camera);
  const address = canvas.toDataURL("image/webp", 0.9);
  studio.dispose();
  return address;
}
