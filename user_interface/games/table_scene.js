// Общая 3D-сцена настольных игр: стол, свет, тени, камера, анимации и выбор клеток мышью.
// Кадры рисуются только когда что-то меняется, поэтому видеокарта отдыхает между ходами.

import * as THREE from "three";
import { Studio } from "../js/scene/studio.js";
import { getTheme } from "../js/themes.js";

const DRAG_PIXELS = 6;
const LIMITS = { pitch: [0.32, 1.45], zoom: [0.72, 1.35] };

export const ease = {
  inOut: (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2),
  out: (t) => 1 - (1 - t) ** 3,
  back: (t) => 1 + 2.4 * (t - 1) ** 3 + 1.4 * (t - 1) ** 2,
  bounce(t) {
    // Классическая формула отскока: четыре дуги, каждая ниже предыдущей.
    const strength = 7.5625;
    if (t < 1 / 2.75) return strength * t * t;
    if (t < 2 / 2.75) return strength * (t -= 1.5 / 2.75) * t + 0.75;
    if (t < 2.5 / 2.75) return strength * (t -= 2.25 / 2.75) * t + 0.9375;
    return strength * (t -= 2.625 / 2.75) * t + 0.984375;
  },
};

// Тонкие полоски, как у обточенного металла. Подходят и для шероховатости, и для рельефа.
export function createGrooves(size = 256, isRound = false) {
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  context.fillStyle = "#808080";
  context.fillRect(0, 0, size, size);
  for (let line = 0; line < size * 3; line += 1) {
    const shade = 100 + Math.random() * 70;
    context.fillStyle = `rgba(${shade},${shade},${shade},0.35)`;
    if (isRound) context.fillRect(0, Math.random() * size, size, 0.6 + Math.random());
    else context.fillRect(Math.random() * size, 0, 0.6 + Math.random(), size);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  return texture;
}

// Мягкое пятно света на столе под доской.
function createFloorTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 512;
  const context = canvas.getContext("2d");
  const gradient = context.createRadialGradient(256, 256, 0, 256, 256, 256);
  gradient.addColorStop(0, "#ffffff");
  gradient.addColorStop(0.45, "#6d6d6d");
  gradient.addColorStop(1, "#000000");
  context.fillStyle = gradient;
  context.fillRect(0, 0, 512, 512);
  return new THREE.CanvasTexture(canvas);
}

export class TableScene {
  // view: { yaw, pitch, radius, target, fov } — откуда смотрит камера и что должно поместиться.
  constructor(field, view, { canTurn = true } = {}) {
    this.canvas = document.createElement("canvas");
    this.canvas.className = "scene";
    this.canvas.setAttribute("aria-hidden", "true");
    field.prepend(this.canvas);
    this.studio = new Studio(this.canvas, getTheme(document.documentElement.dataset.theme), {
      bloom: 0.38, threshold: 1.05,
    });
    const { renderer, scene, camera } = this.studio;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.toneMappingExposure = 0.95;
    camera.fov = view.fov ?? 34;
    this.scene = scene;
    this.camera = camera;
    this.home = { ...view };
    this.view = { ...view, zoom: 1 };
    this.canTurn = canTurn;
    this.target = new THREE.Vector3(...(view.target ?? [0, 0, 0]));
    this.tweens = new Set();
    this.pickables = [];
    this.themeListeners = [];
    this.raycaster = new THREE.Raycaster();
    this.addLights();
    this.addFloor();
    this.setTheme(document.documentElement.dataset.theme);
    this.listen();
    new ResizeObserver(() => this.invalidate()).observe(field);
    this.invalidate();
  }

  addLights() {
    this.hemisphere = new THREE.HemisphereLight(0xffffff, 0x101010, 0.55);
    this.key = new THREE.DirectionalLight(0xffffff, 2.6);
    this.key.position.set(-5, 11, 6);
    this.key.castShadow = true;
    const shadow = this.key.shadow;
    shadow.mapSize.set(2048, 2048);
    shadow.camera.left = -8;
    shadow.camera.right = 8;
    shadow.camera.top = 8;
    shadow.camera.bottom = -8;
    shadow.camera.near = 2;
    shadow.camera.far = 30;
    shadow.bias = -0.0004;
    shadow.normalBias = 0.02;
    shadow.radius = 4;
    this.rim = new THREE.DirectionalLight(0xffffff, 1.6);
    this.rim.position.set(6, 4, -8);
    this.glow = new THREE.PointLight(0xffffff, 6, 14, 2);
    this.glow.position.set(0, 3, 4);
    this.scene.add(this.hemisphere, this.key, this.rim, this.glow);
  }

  addFloor() {
    this.floorMaterial = new THREE.MeshStandardMaterial({
      color: 0x111111, roughness: 0.92, metalness: 0, alphaMap: createFloorTexture(),
      transparent: true, depthWrite: false,
    });
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), this.floorMaterial);
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.5;
    floor.receiveShadow = true;
    this.scene.add(floor);
  }

  setTheme(name) {
    const theme = getTheme(name);
    this.theme = theme;
    this.studio.setTheme(theme);
    this.scene.background = new THREE.Color(theme.air).multiplyScalar(0.8);
    this.scene.fog = new THREE.Fog(theme.air, 18, 40);
    this.floorMaterial.color.set(theme.armour).multiplyScalar(0.18);
    this.rim.color.set(theme.rim);
    this.glow.color.set(theme.light);
    for (const listener of this.themeListeners) listener(theme);
    this.invalidate();
  }

  onTheme(listener) {
    this.themeListeners.push(listener);
    listener(this.theme);
  }

  // ---------- Камера ----------

  placeCamera() {
    const { yaw, pitch, radius, zoom } = this.view;
    const { width, height } = this.studio;
    const aspect = width && height ? width / height : 1;
    const vertical = THREE.MathUtils.degToRad(this.camera.fov / 2);
    const horizontal = Math.atan(Math.tan(vertical) * aspect);
    // Расстояние, при котором шар радиуса radius целиком помещается в кадр.
    const distance = (radius / Math.sin(Math.min(vertical, horizontal))) * zoom;
    this.camera.position.set(
      this.target.x + distance * Math.cos(pitch) * Math.sin(yaw),
      this.target.y + distance * Math.sin(pitch),
      this.target.z + distance * Math.cos(pitch) * Math.cos(yaw),
    );
    this.camera.lookAt(this.target);
    this.camera.near = Math.max(0.1, distance - radius * 3);
    this.camera.far = distance + radius * 6 + 30;
    this.camera.updateProjectionMatrix();
  }

  turnTo(view, seconds = 0.8) {
    const from = { ...this.view };
    const to = { ...this.view, ...view };
    // Поворот идёт по короткой дороге.
    to.yaw = from.yaw + Math.atan2(Math.sin(to.yaw - from.yaw), Math.cos(to.yaw - from.yaw));
    return this.animate(seconds, (t) => {
      for (const name of ["yaw", "pitch", "zoom"]) this.view[name] = from[name] + (to[name] - from[name]) * t;
    }, ease.inOut);
  }

  resetView() {
    return this.turnTo({ yaw: this.home.yaw, pitch: this.home.pitch, zoom: 1 });
  }

  // ---------- Мышь ----------

  listen() {
    const { canvas } = this;
    let press = null;
    canvas.addEventListener("pointerdown", (event) => {
      press = { x: event.clientX, y: event.clientY, view: { ...this.view }, moved: false };
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (press && this.canTurn) {
        const dx = event.clientX - press.x;
        const dy = event.clientY - press.y;
        if (!press.moved && Math.hypot(dx, dy) > DRAG_PIXELS) press.moved = true;
        if (press.moved) {
          canvas.classList.add("grabbing");
          this.view.yaw = press.view.yaw - dx * 0.006;
          this.view.pitch = THREE.MathUtils.clamp(press.view.pitch + dy * 0.005, ...LIMITS.pitch);
          this.invalidate();
          return;
        }
      }
      const hit = this.pick(event);
      canvas.classList.toggle("pointer", Boolean(hit && this.isClickable?.(hit)));
      if (hit?.key !== this.hovered?.key) {
        this.hovered = hit;
        this.onHover?.(hit);
      }
    });
    canvas.addEventListener("pointerup", (event) => {
      canvas.classList.remove("grabbing");
      if (press && !press.moved) {
        const hit = this.pick(event);
        if (hit) this.onPick?.(hit);
      }
      press = null;
    });
    canvas.addEventListener("pointerleave", () => {
      this.hovered = null;
      this.onHover?.(null);
    });
    canvas.addEventListener("wheel", (event) => {
      if (!this.canTurn) return;
      event.preventDefault();
      this.view.zoom = THREE.MathUtils.clamp(this.view.zoom * (1 + event.deltaY * 0.001), ...LIMITS.zoom);
      this.invalidate();
    }, { passive: false });
    canvas.addEventListener("dblclick", () => this.resetView());
  }

  // Каждый объект в pickables хранит в userData.pick то, что вернётся при нажатии.
  pick(event) {
    const box = this.canvas.getBoundingClientRect();
    const pointer = new THREE.Vector2(
      ((event.clientX - box.left) / box.width) * 2 - 1,
      -((event.clientY - box.top) / box.height) * 2 + 1,
    );
    this.raycaster.setFromCamera(pointer, this.camera);
    const [hit] = this.raycaster.intersectObjects(this.pickables, true);
    if (!hit) return null;
    let item = hit.object;
    while (item && !item.userData.pick) item = item.parent;
    const found = item?.userData.pick;
    if (typeof found === "function") return found(hit);
    return found ?? null;
  }

  // ---------- Анимация ----------

  // update(t) получает долю от 0 до 1. Возвращает обещание, которое выполнится в конце.
  animate(seconds, update, easing = ease.inOut, delay = 0) {
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    return new Promise((resolve) => {
      this.tweens.add({
        start: performance.now() + delay * 1000,
        length: reduce ? 1 : seconds * 1000,
        update, easing, resolve,
      });
      this.invalidate();
    });
  }

  invalidate() {
    if (this.frame) return;
    this.frame = requestAnimationFrame((now) => this.draw(now));
  }

  draw(now) {
    this.frame = 0;
    for (const tween of this.tweens) {
      const t = Math.min(1, Math.max(0, (now - tween.start) / tween.length));
      tween.update(tween.easing(t));
      if (t >= 1) {
        this.tweens.delete(tween);
        tween.resolve();
      }
    }
    this.studio.resize();
    this.placeCamera();
    this.onFrame?.(now);
    this.studio.draw();
    if (this.tweens.size || this.isAlive) this.invalidate();
  }
}

export { THREE };
