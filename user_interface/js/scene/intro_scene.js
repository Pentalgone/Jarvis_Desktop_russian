// Картинка заставки: части костюма прилетают и собираются, зритель оказывается внутри,
// и перед его глазами снизу вверх поднимается маска. Потом загораются глаза.

import * as THREE from "three";
import { getAgent } from "../agents.js";
import { createArmourState, createPart } from "./armour.js";
import { createPieces } from "./armour_head.js";
import { Blueprint } from "./blueprint.js";
import { BootHud } from "./boot_hud.js";
import { Hangar, Sparks } from "./effects.js";
import { HelmetInterior } from "./helmet_interior.js";
import { Studio } from "./studio.js";
import {
  clamp, easeIn, easeInOut, easeOut, flash, flicker, mix, progress, pseudoRandom,
} from "./timeline.js";
import { Visor } from "./visor.js";

// Главные моменты заставки в секундах. По ним же звучат механизмы.
export const MOMENTS = {
  lights: [0.1, 0.4, 0.7], dive: 4.9, inside: 6.3, rise: 6.35, sealed: 8.05,
  outside: 8.3, eyes: 8.85, enterEye: 10, visor: 10.6, leave: 13.9, end: 15,
};

// Откуда прилетает каждая часть, как она повёрнута и когда встаёт на место.
export const FLIGHTS = {
  nape: { from: [0, -0.8, -3.6], turn: [0.5, 1.1, 0], start: 0.9, end: 1.8, power: 1 },
  chest: { from: [0, -1.2, 3.2], turn: [-0.6, -0.9, 0.2], start: 1.2, end: 2.15, power: 1.2 },
  left_shoulder: { from: [-3.6, 0.5, 0.8], turn: [0.3, -1.4, 0.7], start: 1.6, end: 2.5, power: 1 },
  right_shoulder: { from: [3.6, 0.5, 0.8], turn: [0.3, 1.4, -0.7], start: 1.85, end: 2.75, power: 1 },
  neck: { from: [0, 3, -1.6], turn: [1.2, 0.8, 0], start: 2.2, end: 3.05, power: 0.6 },
  back: { from: [0.5, 0.6, -3.6], turn: [0, 1.5, 0.3], start: 2.5, end: 3.4, power: 1 },
  left_side: { from: [-3.4, 0.6, 0.6], turn: [0.2, -1.3, 0.5], start: 2.8, end: 3.7, power: 0.9 },
  right_side: { from: [3.4, 0.6, 0.6], turn: [0.2, 1.3, -0.5], start: 3.05, end: 3.95, power: 0.9 },
  crown: { from: [0, 3.3, -0.5], turn: [-0.9, 0.4, 0.2], start: 3.4, end: 4.35, power: 1.3 },
};

// В свёрнутом окне новых кадров нет, поэтому ждём не дольше десятой доли секунды.
function waitForFrame() {
  return new Promise((resolve) => {
    requestAnimationFrame(resolve);
    setTimeout(resolve, 100);
  });
}

// Моменты, в которых видно всё, что есть в заставке.
const WARM_UP_MOMENTS = [
  0.8, 1, 3, MOMENTS.dive, MOMENTS.inside + 0.3, MOMENTS.rise + 0.8, MOMENTS.outside + 0.1, MOMENTS.eyes + 0.7,
  MOMENTS.visor + 0.1, MOMENTS.visor + 1, MOMENTS.leave + 0.5, 0,
];

// Насколько ближе к броне ждут парящие части.
const FLIGHT_DISTANCE = 0.62;
// Маска растёт от подбородка и останавливается выше лба.
const MASK_BOTTOM = -1.08;
const MASK_TOP = 2.1;
// Шлем чуть крупнее исходного, чтобы камера поместилась внутри.
const SCALE = 1.2;
const HEAD = new THREE.Vector3(0, 0.06, -0.34);
const LOOK = new THREE.Vector3();
const EYE = new THREE.Vector3(0.34, -0.01, 0.6).multiplyScalar(SCALE);
const TICK_COUNT = 24;

export const IMPACTS = [
  ...Object.values(FLIGHTS).map(({ end, power }) => ({ time: end, power })),
  { time: MOMENTS.sealed, power: 1.4 },
].sort((first, second) => first.time - second.time);

// Щелчки и искры сопровождают край маски, пока она поднимается.
export const TICKS = Array.from(
  { length: TICK_COUNT }, (_, number) => mix(MOMENTS.rise, MOMENTS.sealed, number / TICK_COUNT));

function getMaskHeight(time) {
  return mix(
    MASK_BOTTOM, MASK_TOP, progress(time, MOMENTS.rise, MOMENTS.sealed, (part) => part ** 1.15));
}

function createTickSpark(time, number) {
  const side = (pseudoRandom(number) - 0.5) * 1.1;
  const position = new THREE.Vector3(side, getMaskHeight(time), 0.7 - side * side * 0.8);
  return { time, power: 0.3, position: position.multiplyScalar(SCALE) };
}

export class IntroScene {
  constructor(canvas, theme) {
    this.studio = new Studio(canvas, theme, { bloom: 0.6 });
    this.theme = theme;
    this.studio.scene.background = new THREE.Color(theme.air).multiplyScalar(0.35);
    this.studio.scene.fog = new THREE.FogExp2(theme.air, 0.045);
  }

  async load() {
    const { scene, quality, renderer, camera } = this.studio;
    const { palette } = getAgent("recordings");
    this.armour = await createPieces(palette);
    this.armour.group.scale.setScalar(SCALE);
    scene.add(this.armour.group);
    // Каркас и внутренности шлема строятся по целому, не разрезанному шлему.
    const shell = await createPart("jarvis", "helmet", createArmourState(palette));
    shell.material.dispose();
    this.interior = new HelmetInterior(shell.geometry, palette, this.armour.state.growth);
    this.armour.group.add(this.interior.group);
    this.blueprint = new Blueprint(this.armour.pieces, palette.light);
    this.armour.group.add(this.blueprint.group);
    this.bootHud = new BootHud(camera, palette.light);
    this.hangar = new Hangar(this.theme, quality.particles);
    this.hangar.floor.position.y = -2.62;
    this.sparks = new Sparks(palette, [
      ...Object.entries(FLIGHTS).map(([name, { end, power }]) => ({
        time: end, power,
        position: this.armour.pieces[name].center.clone().multiplyScalar(SCALE),
      })),
      ...TICKS.map(createTickSpark),
    ], quality.particles);
    this.visor = new Visor(this.theme, camera, renderer);
    this.lights = [
      new THREE.SpotLight(this.theme.rim, 0, 16, 0.5, 0.8),
      new THREE.SpotLight(this.theme.rim, 0, 16, 0.5, 0.8),
      new THREE.SpotLight(0xffffff, 0, 16, 0.6, 0.9),
    ];
    this.lights[0].position.set(-4.2, 4, -3.5);
    this.lights[1].position.set(4.2, 4, -3.5);
    this.lights[2].position.set(0.8, 5, 4.2);
    this.eyeLight = new THREE.PointLight(palette.light, 0, 5);
    this.eyeLight.position.set(0, 0.15, 1.5);
    // Край брони освещает всё вокруг себя.
    this.edgeLight = new THREE.PointLight(palette.light, 0, 4.5);
    scene.add(
      this.hangar.group, this.sparks.lines, this.visor.group, this.bootHud.group, this.eyeLight,
      this.edgeLight, ...this.lights);
    for (const light of this.lights) scene.add(light.target);
    // Заранее готовим материалы, чтобы заставка не дёргалась на первых кадрах.
    await renderer.compileAsync(scene, camera);
    await this.warmUp();
  }

  // Незаметно рисует все части заставки. Материалы и картинки попадают в видеокарту
  // заранее, иначе заставка замирала бы, когда что-то появляется впервые.
  async warmUp() {
    const { style } = this.studio.canvas;
    style.visibility = "hidden";
    for (const time of WARM_UP_MOMENTS) {
      this.show(time);
      await waitForFrame();
    }
    style.visibility = "";
  }

  // Часть летит всё быстрее, ударяется и немного вздрагивает.
  placeFlying(name, { from, turn, start, end }, time) {
    const { pivot, center, uniforms } = this.armour.pieces[name];
    const left = (1 - progress(time, start, end, easeIn)) * FLIGHT_DISTANCE;
    // Край части раскалён, пока она летит, а после удара вспыхивает и остывает.
    uniforms.heat.value = time < end ? 1.5 : flash(time, end, 1.3) * 7;
    const drift = Math.sin(time * 0.9 + center.x * 5 + center.y * 3) * 0.06 * Math.min(1, left * 2);
    const bounce = flash(time, end, 0.5) * Math.sin((time - end) * 46) * 0.02;
    pivot.position.set(
      center.x + from[0] * (left + bounce),
      center.y + from[1] * (left + bounce) + drift,
      center.z + from[2] * (left + bounce),
    );
    const spin = left * (1 + 0.12 * Math.sin(time * 0.7));
    pivot.rotation.set(turn[0] * spin, turn[1] * spin, turn[2] * spin);
  }

  // Маска никуда не летит: она поднимается снизу и собирается прямо перед глазами.
  raiseMask(time) {
    const { pieces, state } = this.armour;
    const height = getMaskHeight(time);
    const isRising = time > MOMENTS.rise && time < MOMENTS.sealed;
    pieces.mask.pivot.visible = time > MOMENTS.rise;
    state.growth.value = time >= MOMENTS.outside ? MASK_TOP + 1 : height;
    this.edgeLight.intensity = isRising ? 0.5 : 0;
    this.edgeLight.position.set(Math.sin(time * 2.6) * 0.5, height * SCALE, 0.2);
  }

  moveCamera(time) {
    const { camera } = this.studio;
    let fov = 38;
    camera.up.set(0, 1, 0);
    if (time < MOMENTS.outside) {
      // Облёт костюма, а затем полёт внутрь шлема: спереди он ещё открыт.
      const orbit = progress(time, 0, MOMENTS.dive);
      const angle = mix(0.95, 0, orbit) - Math.sin(orbit * Math.PI) * 1.1;
      const radius = mix(7.4, 6, orbit);
      const dive = progress(time, MOMENTS.dive, MOMENTS.inside);
      camera.position.set(
        Math.sin(angle) * radius, mix(1.2, 0.1, orbit), Math.cos(angle) * radius);
      camera.position.lerp(HEAD, dive);
      // Уже внутри зритель разворачивается и смотрит наружу.
      const turn = progress(time, MOMENTS.inside - 0.75, MOMENTS.inside + 0.35);
      LOOK.set(0, mix(-0.8, -0.35, orbit), 0).lerp(HEAD, dive);
      const direction = Math.PI + angle * (1 - dive) + Math.PI * turn;
      const facing = new THREE.Vector3(Math.sin(direction), -0.1, Math.cos(direction));
      camera.lookAt(dive < 0.02 ? LOOK : camera.position.clone().add(
        facing.lerp(LOOK.clone().sub(camera.position).normalize(), 1 - clamp(dive * 3))));
      fov = mix(38, 82, dive);
    } else {
      const closeUp = progress(time, MOMENTS.outside, MOMENTS.enterEye, easeOut);
      const enter = progress(time, MOMENTS.enterEye, MOMENTS.visor, easeIn);
      camera.position.set(
        mix(mix(-1.1, 0.1, closeUp), EYE.x, enter),
        mix(mix(-0.5, -0.05, closeUp), EYE.y, enter),
        mix(mix(5.6, 4.4, closeUp), EYE.z + 0.1, enter),
      );
      LOOK.set(mix(0, EYE.x, enter), mix(-0.32, EYE.y, enter), 0);
      camera.lookAt(LOOK);
      fov = mix(36, 62, enter);
    }
    this.shake(time);
    camera.fov = fov;
    camera.updateProjectionMatrix();
  }

  // Камера вздрагивает от ударов и слегка дрожит, пока поднимается маска.
  shake(time) {
    let strength = time > MOMENTS.rise && time < MOMENTS.sealed ? 0.14 : 0;
    for (const impact of IMPACTS) strength += flash(time, impact.time, 0.6) * impact.power;
    const { camera } = this.studio;
    const frame = Math.floor(time * 60);
    camera.position.x += (pseudoRandom(frame) - 0.5) * strength * 0.022;
    camera.position.y += (pseudoRandom(frame + 0.5) - 0.5) * strength * 0.022;
    camera.rotation.z += (pseudoRandom(frame + 0.8) - 0.5) * strength * 0.008;
  }

  updateLights(time) {
    const { sealed, outside, eyes, visor } = MOMENTS;
    const powers = MOMENTS.lights.map((start) => flicker(time, start));
    // Внутри темнеет, пока маска закрывается, и светло снова только снаружи.
    const covered = progress(time, MOMENTS.rise, sealed);
    const world = time < outside ? 1 - covered * 0.92 : 1;
    const closeUp = time >= outside ? 0.2 : 0.6;
    this.lights.forEach((light, index) => {
      light.intensity = powers[index] * world * closeUp * (index === 2 ? 95 : 260);
    });
    const ambient = (powers[0] + powers[1] + powers[2]) / 3;
    this.studio.scene.environmentIntensity = world * mix(0.02, 0.8, ambient) * (time >= outside ? 0.8 : 1);
    this.hangar.update(time, powers.map((power) => power * world * closeUp), powers[2] * world * closeUp);
    const eyesOn = flicker(time, eyes);
    const surge = flash(time, eyes + 0.6, 1.1);
    const enter = progress(time, MOMENTS.enterEye, visor, easeIn);
    // Лампы на шее загораются вместе с глазами.
    this.armour.state.power.value = eyesOn * (3.2 + surge * 5 + enter * 24);
    this.eyeLight.intensity = eyesOn * (0.3 + surge * 0.5);
    if (this.studio.bloom) {
      this.studio.bloom.strength = 0.42 + surge * 0.22 * eyesOn + enter * 1.5;
      if (time >= visor) this.studio.bloom.strength = 0.5 + flash(time, visor, 0.8) * 1.6;
    }
  }

  // Разметка загорается вместе со светом и гаснет у каждой детали, когда та встала на место.
  updateBlueprint(time) {
    const on = flicker(time, 0.35);
    const strengths = {};
    for (const [name, { end }] of Object.entries(FLIGHTS)) {
      strengths[name] = on * (time < end ? 0.5 : flash(time, end, 0.4) * 1.4);
    }
    // Контур маски держится, пока она не поднимется.
    strengths.mask = on * (time < MOMENTS.rise ? 0.3 : flash(time, MOMENTS.rise, 0.6) * 0.5);
    const scan = mix(-2.2, 1.3, progress(time, 0.4, 1.7, (part) => part));
    const scanPower = flash(time, 0.4, 3) * (time < 1.75 ? 1 : 0);
    this.blueprint.update(time, strengths, scan, scanPower);
  }

  // Каркас светится, как только включается свет. Изнутри шлема включаются проекторы.
  updateInterior(time) {
    const lights = flicker(time, MOMENTS.lights[0]);
    const eyes = flicker(time, MOMENTS.eyes);
    const inside = time < MOMENTS.outside
      ? progress(time, MOMENTS.dive + 0.7, MOMENTS.inside) : 0;
    this.interior.update(time, lights * 0.6 + inside * 0.4 + eyes * 0.4, inside);
    const hud = time < MOMENTS.outside ? progress(time, MOMENTS.inside - 0.15, MOMENTS.inside + 0.25) : 0;
    this.bootHud.update(progress(time, MOMENTS.rise, MOMENTS.sealed, (part) => part), hud);
  }

  // Показывает заставку в указанный момент.
  show(time) {
    const isInVisor = time >= MOMENTS.visor;
    for (const item of [this.armour.group, this.hangar.group, this.sparks.lines]) {
      item.visible = !isInVisor;
    }
    if (!isInVisor) {
      for (const [name, flight] of Object.entries(FLIGHTS)) this.placeFlying(name, flight, time);
      this.raiseMask(time);
      this.updateBlueprint(time);
      this.updateInterior(time);
      this.sparks.update(time);
      this.moveCamera(time);
    }
    this.updateLights(time);
    if (isInVisor) {
      this.showVisor(time);
      this.bootHud.group.visible = false;
    } else {
      this.visor.group.visible = false;
    }
    this.studio.draw();
  }

  showVisor(time) {
    const { camera, scene } = this.studio;
    for (const light of this.lights) light.intensity = 0;
    this.eyeLight.intensity = 0;
    this.edgeLight.intensity = 0;
    scene.environmentIntensity = 0.9;
    camera.position.set(0, 0, 0);
    camera.rotation.set(0, 0, Math.sin(time * 0.9) * 0.004);
    camera.fov = 50;
    camera.updateProjectionMatrix();
    const opening = progress(time, MOMENTS.visor, MOMENTS.visor + 2.2, easeInOut);
    this.visor.update(time, opening, clamp((time - MOMENTS.leave) / (MOMENTS.end - MOMENTS.leave)));
  }

  dispose() {
    this.visor?.dispose();
    this.bootHud?.dispose();
    this.studio.dispose();
  }
}
