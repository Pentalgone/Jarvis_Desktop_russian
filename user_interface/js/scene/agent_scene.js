// Зал с агентами: роботы стоят по кругу на площадках, выбранный — впереди.

import * as THREE from "three";
import { getAgent } from "../agents.js";
import { Hangar } from "./effects.js";
import { createMaterials } from "./robot_parts.js";
import { createRobot } from "./robots.js";
import { Studio } from "./studio.js";
import { clamp, easeOut } from "./timeline.js";

const CIRCLE_RADIUS = 4.4;
// Угол между соседними роботами. Весь круг они не занимают, поэтому не тесно.
const STEP_ANGLE = 0.66;
const VISIBLE_DISTANCE = 2.6;
const ARRIVAL_SECONDS = 0.9;
const FLOOR_HEIGHT = -1.08;

// Круглая площадка под роботом. Кольца на ней горят ярче у выбранного.
function createPedestal({ frame, plate }, lamp) {
  const pedestal = new THREE.Group();
  const profile = [
    [0, 0], [1.02, 0], [1.1, -0.05], [1.1, -0.12], [1.24, -0.18], [1.24, -0.4], [0, -0.4],
  ].reverse().map(([x, y]) => new THREE.Vector2(x, y));
  pedestal.add(new THREE.Mesh(new THREE.LatheGeometry(profile, 96), frame));
  for (const [radius, height, thickness, material] of [
    [0.98, 0.005, 0.012, lamp], [1.105, -0.085, 0.014, plate], [1.245, -0.29, 0.016, lamp],
  ]) {
    const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, thickness, 12, 128), material);
    ring.rotation.x = Math.PI / 2;
    ring.position.y = height;
    pedestal.add(ring);
  }
  pedestal.position.y = FLOOR_HEIGHT;
  return pedestal;
}

export class AgentScene {
  constructor(canvas, theme) {
    this.studio = new Studio(canvas, theme, { bloom: 0.32, threshold: 2 });
    this.theme = theme;
    this.position = 0;
    this.target = 0;
    this.level = 0;
    this.pointer = { x: 0, y: 0 };
    this.slots = [];
    const { scene, quality } = this.studio;
    scene.background = new THREE.Color(theme.air).multiplyScalar(0.5);
    scene.fog = new THREE.FogExp2(theme.air, 0.075);
    this.hangar = new Hangar(theme, quality.particles * 0.6);
    this.hangar.floor.position.y = FLOOR_HEIGHT - 0.4;
    const key = new THREE.SpotLight(0xffffff, 52, 14, 0.42, 0.9);
    key.position.set(-2.6, 4.6, 5.4);
    key.target.position.set(0, -0.1, 0);
    const back = new THREE.SpotLight(theme.rim, 120, 14, 0.6, 0.8);
    back.position.set(3.4, 3.2, -4.6);
    back.target.position.set(0, 0.1, 0);
    // Одна лампа светит на выбранного робота и усиливается от его голоса.
    this.glow = new THREE.PointLight(theme.light, 0, 5);
    this.glow.position.set(0, 0.1, 1.7);
    scene.add(this.hangar.group, key, key.target, back, back.target, this.glow);
  }

  // Роботы появляются по одному, начиная с выбранного, поэтому окно открывается сразу.
  async load(voiceIds, selected) {
    const { scene, renderer, camera } = this.studio;
    this.position = selected;
    this.target = selected;
    // Площадки в цветах окна, но каждая светится цветом своего робота.
    const materials = createMaterials(this.theme);
    this.slots = voiceIds.map((id) => {
      const group = new THREE.Group();
      const light = new THREE.Color(getAgent(id).palette.light);
      const lamp = new THREE.MeshBasicMaterial({ color: light });
      group.add(createPedestal(materials, lamp));
      scene.add(group);
      return { group, lamp, light, robot: null, arrivedAt: 0 };
    });
    const order = voiceIds.map((_, index) => index)
      .sort((first, second) => Math.abs(first - selected) - Math.abs(second - selected));
    for (const index of order) {
      const robot = await createRobot(voiceIds[index], this.theme);
      if (this.isDisposed) return;
      await renderer.compileAsync(robot.group, camera, scene);
      if (this.isDisposed) return;
      const slot = this.slots[index];
      slot.robot = robot;
      slot.group.add(robot.group);
      this.warmUp(slot.group);
      slot.arrivedAt = this.time ?? 0;
      // Между роботами успевает нарисоваться кадр, и зал остаётся живым.
      await new Promise((resolve) => { requestAnimationFrame(resolve); });
    }
  }

  // Один раз незаметно рисует робота, чтобы он уже был в памяти видеокарты.
  // Иначе зал замирал бы, когда робот впервые выезжает из-за края.
  warmUp(group) {
    const { renderer, scene, camera } = this.studio;
    const target = new THREE.WebGLRenderTarget(4, 4);
    const wasVisible = group.visible;
    const culled = [];
    group.visible = true;
    group.traverse((item) => {
      if (item.frustumCulled) culled.push(item);
      item.frustumCulled = false;
    });
    renderer.setRenderTarget(target);
    renderer.render(scene, camera);
    renderer.setRenderTarget(null);
    for (const item of culled) item.frustumCulled = true;
    group.visible = wasVisible;
    target.dispose();
  }

  update(time, deltaSeconds, level) {
    this.time = time;
    this.position += (this.target - this.position) * (1 - Math.exp(-deltaSeconds * 7));
    this.level += (level - this.level) * (1 - Math.exp(-deltaSeconds * 16));
    this.slots.forEach((slot, index) => this.placeSlot(slot, index - this.position, time));
    this.hangar.update(time, [0.6, 0.6, 0.45 + this.level * 0.4], 0.5 + this.level * 0.3);
    const chosen = this.slots[Math.round(this.position)];
    if (chosen) this.glow.color.lerp(chosen.light, 1 - Math.exp(-deltaSeconds * 5));
    this.glow.intensity = 0.8 + this.level * 5;
    this.placeCamera(time);
  }

  placeSlot(slot, offset, time) {
    const distance = Math.abs(offset);
    const { group, robot, lamp, light } = slot;
    group.visible = distance < VISIBLE_DISTANCE;
    if (!group.visible) return;
    const angle = offset * STEP_ANGLE;
    const focus = clamp(1 - distance);
    group.position.set(
      Math.sin(angle) * CIRCLE_RADIUS, 0, (Math.cos(angle) - 1) * CIRCLE_RADIUS);
    group.rotation.y = -angle * 0.35;
    lamp.color.copy(light).multiplyScalar(0.35 + focus * (2.6 + this.level * 3));
    if (!robot) return;
    const arrival = easeOut(clamp((time - slot.arrivedAt) / ARRIVAL_SECONDS));
    robot.group.scale.setScalar(0.7 + 0.3 * arrival);
    robot.group.position.y = (1 - arrival) * -0.5 + Math.sin(time * 0.8 + offset) * 0.012;
    const level = this.level * focus;
    // Голова плавно следит за курсором, а у соседей смотрит прямо.
    const turnY = this.pointer.x * 0.55 * focus + Math.sin(time * 0.43 + offset * 2) * 0.06;
    const turnX = this.pointer.y * 0.2 * focus + Math.sin(time * 0.61 + offset) * 0.025;
    robot.head.rotation.y += (turnY - robot.head.rotation.y) * 0.07;
    robot.head.rotation.x += (turnX - level * 0.06 - robot.head.rotation.x) * 0.07;
    for (const shining of robot.lamps) {
      const power = (shining.userData.power ?? 1) * arrival;
      shining.emissiveIntensity = power * (1.1 + focus * 1.5 + level * 5);
    }
    robot.animate(time, level);
  }

  placeCamera(time) {
    const { camera } = this.studio;
    // В узком окне отодвигаемся, чтобы робот помещался целиком.
    const distance = 5.9 * Math.max(1, 1.05 / camera.aspect);
    camera.position.set(
      this.pointer.x * 0.35 + Math.sin(time * 0.2) * 0.05, 0.42 - this.pointer.y * 0.12, distance);
    // Робот стоит выше середины: снизу находится его описание.
    camera.lookAt(0, -0.62, 0);
  }

  draw() {
    this.studio.draw();
  }

  dispose() {
    this.isDisposed = true;
    this.studio.dispose();
  }
}
