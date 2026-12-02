// Живой агент на главном экране: дышит, оглядывается, моргает и светит глазами,
// когда говорит. Рисуется, только пока его видно.

import * as THREE from "three";
import { getAgent } from "./agents.js";
import { Hangar } from "./scene/effects.js";
import { createRobot } from "./scene/robots.js";
import { Studio } from "./scene/studio.js";
import { clamp, pseudoRandom } from "./scene/timeline.js";

const GLANCE_SECONDS = 3.4;
const BLINK_SECONDS = 4.6;
const BLINK_LENGTH = 0.16;
// Если курсор давно не двигали, агент смотрит по сторонам сам.
const POINTER_SECONDS = 4;
const EYE_POWER = 3.4;

// Как агент держит голову в каждом состоянии Джарвиса.
const POSES = {
  listening: { x: 0.08, z: 0.16 },
  thinking: { x: -0.16, y: 0.34, z: -0.05 },
};

// Мягкое пятно света за головой, чтобы она не сливалась с фоном.
function createBackLight(color) {
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  const gradient = context.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  gradient.addColorStop(0, "rgb(255 255 255 / 75%)");
  gradient.addColorStop(0.45, "rgb(255 255 255 / 22%)");
  gradient.addColorStop(1, "rgb(255 255 255 / 0%)");
  context.fillStyle = gradient;
  context.fillRect(0, 0, size, size);
  const light = new THREE.Mesh(
    new THREE.PlaneGeometry(6.4, 6.4),
    new THREE.MeshBasicMaterial({
      map: new THREE.CanvasTexture(canvas), color, transparent: true, depthWrite: false,
      blending: THREE.AdditiveBlending, fog: false,
    }));
  light.position.set(0, 0.25, -1.8);
  return light;
}

export class LiveAgent {
  constructor(container) {
    this.container = container;
    this.pointer = { x: 0, y: 0, movedAt: -POINTER_SECONDS };
    this.look = { x: 0, y: 0, z: 0 };
    this.level = 0;
    this.time = 0;
    document.addEventListener("pointermove", (event) => {
      const box = this.container.getBoundingClientRect();
      if (!box.width) return;
      // Агент следит за курсором во всём окне, а не только над карточкой.
      const x = (event.clientX - box.left - box.width / 2) / innerWidth;
      const y = (event.clientY - box.top - box.height / 2) / innerHeight;
      this.pointer = { x: clamp(x * 1.5, -1, 1), y: clamp(y * 1.5, -1, 1), movedAt: this.time };
    });
  }

  // Меняет агента. Прошлый остаётся на месте, пока новый не загрузится.
  async show(id, theme) {
    const key = `${id} ${theme.title}`;
    if (key === this.key) return;
    this.key = key;
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    let studio = null;
    try {
      studio = new Studio(canvas, theme, { bloom: 0.26, threshold: 2.4 });
      const scene = await this.build(studio, id, theme);
      // Материалы готовятся в стороне, поэтому окно не замирает.
      await studio.renderer.compileAsync(studio.scene, studio.camera);
      if (key !== this.key) {
        studio.dispose();
        return;
      }
      this.dispose();
      Object.assign(this, scene, { studio });
      this.container.replaceChildren(canvas);
      this.draw();
    } catch (error) {
      console.warn("Агент на главном экране показан без 3D:", error);
      studio?.dispose();
      if (key === this.key) this.key = "";
    }
  }

  async build(studio, id, theme) {
    const { scene, camera, quality } = studio;
    const { palette } = getAgent(id);
    const back = new THREE.Color(palette.armour).multiplyScalar(0.22);
    scene.background = new THREE.Color(palette.armour).multiplyScalar(0.045);
    const robot = await createRobot(id, theme);
    const hangar = new Hangar({ ...theme, light: palette.light, spark: palette.spark }, quality.particles * 0.4);
    // Перед лицом лучи выглядели бы дымкой. Оставляем только пылинки.
    for (const item of [hangar.floor, ...hangar.beams]) item.visible = false;
    const key = new THREE.DirectionalLight(0xffffff, 1.5);
    key.position.set(-2, 3, 4);
    const rim = new THREE.DirectionalLight(palette.light, 2.6);
    rim.position.set(3, 2, -3);
    scene.add(robot.group, hangar.group, createBackLight(back), key, rim);
    scene.environmentIntensity = 0.8;
    camera.fov = 30;
    return { robot, hangar };
  }

  // Куда смотреть: за курсором, а если он стоит — по сторонам.
  findTarget(mode) {
    const pose = POSES[mode] ?? {};
    const isFollowing = this.time - this.pointer.movedAt < POINTER_SECONDS;
    const glance = Math.floor(this.time / GLANCE_SECONDS);
    const side = isFollowing ? this.pointer.x * 0.75 : (pseudoRandom(glance) - 0.5) * 0.75;
    const down = isFollowing ? this.pointer.y * 0.35 : (pseudoRandom(glance + 0.5) - 0.5) * 0.16;
    return {
      x: (pose.x ?? 0) + down, y: pose.y ?? side, z: (pose.z ?? 0) + side * -0.06,
    };
  }

  // Глаза на мгновение гаснут. Время от времени агент моргает дважды.
  getBlink() {
    const number = Math.floor(this.time / BLINK_SECONDS);
    const start = pseudoRandom(number + 0.3) * (BLINK_SECONDS - 1);
    const age = this.time - number * BLINK_SECONDS - start;
    const isDouble = pseudoRandom(number + 0.8) > 0.65;
    const isClosed = (moment) => moment > 0 && moment < BLINK_LENGTH;
    return isClosed(age) || (isDouble && isClosed(age - 0.3)) ? 0.08 : 1;
  }

  update(deltaSeconds, level, mode) {
    if (!this.robot || !this.container.offsetWidth) return;
    // При просьбе уменьшить движение агент почти неподвижен.
    const motion = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0.12 : 1;
    this.time += deltaSeconds;
    this.level += (level - this.level) * (1 - Math.exp(-deltaSeconds * 16));
    const target = this.findTarget(mode);
    const step = 1 - Math.exp(-deltaSeconds * 4.5);
    for (const axis of ["x", "y", "z"]) {
      this.look[axis] += (target[axis] * motion - this.look[axis]) * step;
    }
    const { robot, time } = this;
    const breath = Math.sin(time * 1.5) * motion;
    // Голова кивает в такт словам.
    const nod = this.level * (0.07 + Math.sin(time * 7) * 0.05) * motion;
    robot.head.rotation.set(this.look.x + nod + breath * 0.012, this.look.y, this.look.z);
    robot.group.rotation.y = -0.16 + this.look.y * 0.22;
    robot.group.rotation.x = breath * 0.008;
    robot.group.position.y = breath * 0.014;
    robot.group.scale.setScalar(1 + breath * 0.004);
    const eyes = (EYE_POWER + Math.sin(time * 2.3) * 0.25 + this.level * 6) * this.getBlink();
    for (const lamp of robot.lamps) lamp.emissiveIntensity = (lamp.userData.power ?? 1) * eyes;
    robot.animate(time, this.level);
    this.hangar.update(time, [0.7 + this.level * 0.6], 0);
    this.draw();
  }

  draw() {
    const { studio } = this;
    studio.resize();
    // Плечи доходят до краёв карточки, а низ фигуры всегда остаётся за кадром.
    const distance = 3.15 * Math.max(1, 1.25 / studio.camera.aspect);
    studio.camera.position.set(0, 0.12, distance);
    studio.camera.lookAt(0, 0.02, 0);
    studio.draw();
  }

  dispose() {
    this.robot = null;
    this.studio?.dispose();
    this.studio = null;
  }
}
