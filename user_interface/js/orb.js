// Сфера Джарвиса: плазменное ядро, частицы, металлические кольца и проектор под ними.
// Холст занимает всё окно, а сфера перелетает туда, где ей место в открытом разделе.

import * as THREE from "three";
import { OrbExtras, createRingComets } from "./scene/orb_extras.js";
import { Projector } from "./scene/projector.js";
import { Studio } from "./scene/studio.js";
import { pseudoRandom } from "./scene/timeline.js";
import {
  CORE_FRAGMENT, CORE_VERTEX, HALO_FRAGMENT, HALO_VERTEX, PARTICLE_FRAGMENT, PARTICLE_VERTEX,
} from "./scene/orb_shaders.js";

const PARTICLE_COUNT = 22000;
const ASSEMBLY_SECONDS = 2.6;
const CORE_RADIUS = 0.36;
const MIN_PIXEL_SIZE = 1.4;
// При таком радиусе в пикселях видны все частицы. Маленькой сфере столько не нужно:
// они слились бы в белое пятно.
const FULL_RADIUS = 150;
const MIN_PARTICLES = 0.05;
// Как быстро сфера перелетает на новое место.
const FLIGHT_SPEED = 5;

// Как сфера ведёт себя в каждом состоянии. rings — скорость колец, align — насколько
// они выстраиваются в одну плоскость.
const MODES = {
  starting: { speed: 0.25, waves: 0.1, rings: 0.8, align: 0 },
  ready: { speed: 0.14, waves: 0.07, rings: 0.3, align: 0 },
  listening: { speed: 0.2, waves: 0.05, rings: 0.12, align: 1, listening: 1 },
  thinking: { speed: 0.5, waves: 0.12, rings: 2.6, align: 0, thinking: 1 },
  speaking: { speed: 0.3, waves: 0.1, rings: 0.7, align: 0.35, speaking: 1 },
};
const VALUES = ["speed", "waves", "rings", "align", "listening", "thinking", "speaking"];
// Свет прибавляется к фону окна, а прозрачность холста не меняется.
const GLOW = {
  transparent: true, depthWrite: false, blending: THREE.CustomBlending,
  blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor,
  blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor,
};

// Кольца: размер, число зубцов, разрывы и наклон. Вращаются в разные стороны.
const RINGS = [
  { radius: 1.2, width: 0.034, teeth: 72, gaps: 3, tilt: [0.5, 0, 0.42], turn: 0.5 },
  { radius: 1.36, width: 0.024, teeth: 36, gaps: 2, tilt: [0.95, 0, -0.62], turn: -0.36 },
  { radius: 1.5, width: 0.015, teeth: 120, gaps: 4, tilt: [0.24, 0, -0.22], turn: 0.24 },
];

function createParticles(count) {
  const positions = new Float32Array(count * 3);
  const scattered = new Float32Array(count * 3);
  const seeds = new Float32Array(count);
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  // Точки перемешаны, поэтому любая первая часть тоже покрывает всю сферу.
  const order = Array.from({ length: count }, (_, index) => index)
    .sort((first, second) => pseudoRandom(first + 0.2) - pseudoRandom(second + 0.2));
  for (let index = 0; index < count; index += 1) {
    // Спираль Фибоначчи равномерно покрывает сферу, без сгустков у полюсов.
    const y = 1 - (2 * (order[index] + 0.5)) / count;
    const ring = Math.sqrt(1 - y * y);
    const angle = goldenAngle * order[index];
    positions.set([Math.cos(angle) * ring, y, Math.sin(angle) * ring], index * 3);

    const distance = 1.6 + pseudoRandom(index) * 1.2;
    const startAngle = pseudoRandom(index + 0.4) * Math.PI * 2;
    scattered.set([
      Math.cos(startAngle) * distance, (pseudoRandom(index + 0.7) - 0.5) * 4,
      Math.sin(startAngle) * 1.2,
    ], index * 3);
    seeds[index] = pseudoRandom(index + 0.9);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute("scattered", new THREE.BufferAttribute(scattered, 3));
  geometry.setAttribute("seed", new THREE.BufferAttribute(seeds, 1));
  return geometry;
}

// Сечение кольца с фасками: на них ложатся блики, и металл выглядит объёмным.
function createBand(radius, width, start, length) {
  const edge = width * 0.3;
  const profile = [
    [radius - width, -width * 0.6], [radius - width + edge, -width],
    [radius + width - edge, -width], [radius + width, -width * 0.6],
    [radius + width, width * 0.6], [radius + width - edge, width],
    [radius - width + edge, width], [radius - width, width * 0.6],
    [radius - width, -width * 0.6],
  ].map(([x, y]) => new THREE.Vector2(x, y));
  return new THREE.LatheGeometry(profile, 110, start, length);
}

function createTeeth({ radius, width, teeth }, material) {
  const geometry = new THREE.BoxGeometry(width * 1.1, width * 2.6, width * 0.55);
  const mesh = new THREE.InstancedMesh(geometry, material, teeth);
  const item = new THREE.Object3D();
  for (let index = 0; index < teeth; index += 1) {
    const angle = (index / teeth) * Math.PI * 2;
    item.position.set(Math.sin(angle) * radius, 0, Math.cos(angle) * radius);
    item.rotation.y = angle;
    item.scale.setScalar(index % 6 ? 0.8 : 1.35);
    item.updateMatrix();
    mesh.setMatrixAt(index, item.matrix);
  }
  return mesh;
}

export class Orb {
  constructor(canvas, theme) {
    this.canvas = canvas;
    this.prefersLessMotion = matchMedia("(prefers-reduced-motion: reduce)");
    this.theme = theme;
    this.color = new THREE.Color(theme.light).toArray();
    this.targetMode = MODES.starting;
    this.values = Object.fromEntries(VALUES.map((name) => [name, MODES.starting[name] ?? 0]));
    this.level = 0;
    this.targetLevel = 0;
    this.rotation = 0;
    this.ringAngle = 0;
    this.assembly = this.prefersLessMotion.matches ? 1 : 0;
    this.time = 0;
    // Центр и радиус сферы в пикселях. projector — насколько включён проектор.
    this.place = null;
    this.targetPlace = null;
    this.setUp();
    // Где курсор: сфера смотрит на него.
    addEventListener("pointermove", (event) => { this.pointer = { x: event.clientX, y: event.clientY }; });
    document.addEventListener("pointerleave", () => { this.pointer = null; });
    // Windows может сбросить видеокарту, например после сна. Three.js восстановит сцену
    // сам, а отражения нужно создать заново.
    canvas.addEventListener("webglcontextrestored", () => this.studio?.setTheme(this.theme));
  }

  setUp() {
    try {
      this.studio = new Studio(this.canvas, this.theme, { isTransparent: true });
      this.build();
      document.body.classList.remove("no-webgl");
    } catch (error) {
      console.warn("Сфера показана без 3D:", error);
      this.studio = null;
      document.body.classList.add("no-webgl");
    }
  }

  build() {
    const { scene, quality } = this.studio;
    this.uniforms = {
      color: { value: new THREE.Color() }, spark: { value: new THREE.Color() },
      size: { value: 1 }, power: { value: 1 }, time: { value: 0 }, rotation: { value: 0 },
      level: { value: 0 }, assembly: { value: 0 }, waves: { value: 0 },
      listening: { value: 0 }, thinking: { value: 0 }, speaking: { value: 0 },
      // flow — скорость потоков, beat — удар сердца, hover — мышь рядом со сферой.
      flow: { value: 0 }, beat: { value: 0 }, hover: { value: 0 },
    };
    this.body = new THREE.Group();
    const createGlow = (vertexShader, fragmentShader) => new THREE.ShaderMaterial({
      ...GLOW, vertexShader, fragmentShader, uniforms: this.uniforms,
    });
    this.particleCount = Math.round(PARTICLE_COUNT * quality.particles);
    this.particles = new THREE.Points(
      createParticles(this.particleCount), createGlow(PARTICLE_VERTEX, PARTICLE_FRAGMENT));
    this.particles.frustumCulled = false;
    const core = new THREE.Mesh(
      new THREE.IcosahedronGeometry(CORE_RADIUS, 24), createGlow(CORE_VERTEX, CORE_FRAGMENT));
    const halo = new THREE.Mesh(
      new THREE.PlaneGeometry(6.4, 6.4), createGlow(HALO_VERTEX, HALO_FRAGMENT));
    halo.position.z = -0.6;
    this.coreLight = new THREE.PointLight(0xffffff, 1, 6);
    this.body.add(halo, core, this.particles, this.coreLight);
    this.buildRings();
    this.extras = new OrbExtras(this.uniforms, GLOW, quality.particles);
    this.body.add(this.extras.group);
    this.projector = new Projector(GLOW);
    this.body.add(this.projector.group);
    scene.add(this.body);
    this.applyColors();
  }

  buildRings() {
    this.metal = new THREE.MeshStandardMaterial({ metalness: 1, roughness: 0.3 });
    this.accent = new THREE.MeshStandardMaterial({ metalness: 1, roughness: 0.22 });
    this.lamp = new THREE.MeshBasicMaterial();
    this.rings = RINGS.map((options, number) => {
      const ring = new THREE.Group();
      const part = (Math.PI * 2) / options.gaps;
      for (let index = 0; index < options.gaps; index += 1) {
        const length = part * (number === 1 ? 0.72 : 0.9);
        const band = createBand(options.radius, options.width, index * part, length);
        ring.add(new THREE.Mesh(band, number === 1 ? this.accent : this.metal));
        const lamp = new THREE.Mesh(
          new THREE.SphereGeometry(options.width * 0.75, 16, 12), this.lamp);
        const angle = index * part + length + (part - length) / 2;
        lamp.position.set(
          Math.sin(angle) * options.radius, 0, Math.cos(angle) * options.radius);
        ring.add(lamp);
      }
      ring.add(createTeeth(options, number === 1 ? this.metal : this.accent));
      // По ободу бегут световые импульсы, у каждого кольца в свою сторону.
      ring.add(createRingComets(options.radius + options.width * 1.3, this.uniforms, GLOW,
        0.22 * Math.sign(options.turn) * (1 + number * 0.35), number * 0.33));
      this.body.add(ring);
      return { ring, options };
    });
  }

  setTheme(theme) {
    this.theme = theme;
    if (!this.studio) return;
    this.studio.setTheme(theme);
    this.applyColors();
  }

  applyColors() {
    const { light, spark, armour, plate } = this.theme;
    this.uniforms.color.value.set(light);
    this.uniforms.spark.value.set(spark);
    this.metal.color.set(armour);
    this.accent.color.set(plate);
    this.projector.setTheme(this.theme);
    this.lamp.color.set(light).lerp(new THREE.Color(spark), 0.4);
    this.coreLight.color.set(light);
    // Звёзды памяти рисуются на обычном холсте, и им нужен цвет в обычном виде.
    this.color = new THREE.Color(light).getRGB({}, THREE.SRGBColorSpace);
    this.color = [this.color.r, this.color.g, this.color.b];
  }

  setMode(mode) {
    this.targetMode = MODES[mode] ?? MODES.ready;
  }

  setLevel(level) {
    this.targetLevel = level;
  }

  // Новое место сферы. Первый раз она появляется там сразу, а потом перелетает.
  setPlace(place) {
    this.targetPlace = place;
    if (!this.place || this.prefersLessMotion.matches) this.place = { ...place };
  }

  // Незаметно рисует собранную сферу, чтобы её материалы уже были в видеокарте.
  warmUp() {
    const { assembly } = this;
    this.assembly = 1;
    this.draw();
    this.assembly = assembly;
  }

  // Запускает сборку сферы заново, например сразу после заставки.
  assemble() {
    this.assembly = this.prefersLessMotion.matches ? 1 : 0;
  }

  update(deltaSeconds) {
    const motion = this.prefersLessMotion.matches ? 0.15 : 1;
    // Такая формула даёт одинаковую плавность при любой частоте кадров.
    const smoothing = 1 - Math.exp(-deltaSeconds * 3.2);
    const levelSmoothing = 1 - Math.exp(-deltaSeconds * 18);
    for (const name of VALUES) {
      this.values[name] += ((this.targetMode[name] ?? 0) - this.values[name]) * smoothing;
    }
    this.level += (this.targetLevel * motion - this.level) * levelSmoothing;
    this.rotation += deltaSeconds * this.values.speed * motion;
    this.ringAngle += deltaSeconds * this.values.rings * motion;
    this.time += deltaSeconds * motion;
    this.assembly = Math.min(1, this.assembly + deltaSeconds / ASSEMBLY_SECONDS);
    this.fly(deltaSeconds);
    this.follow(deltaSeconds, motion);
    if (this.extras) this.extras.update(this.time, this.level, this.values);
  }

  // Сфера чуть поворачивается к курсору и оживает, когда мышь рядом.
  follow(deltaSeconds, motion) {
    if (!this.body || !this.place) return;
    const { x, y, radius } = this.place;
    const kind = this.targetPlace?.kind;
    const pointer = this.pointer ?? { x, y };
    const dx = (pointer.x - x) / Math.max(radius * 3, 1);
    const dy = (pointer.y - y) / Math.max(radius * 3, 1);
    // На вкладке «Память» не наклоняемся: звёзды должны стоять на своих местах.
    const allowed = kind === "stars" ? 0 : motion;
    const smoothing = 1 - Math.exp(-deltaSeconds * 4);
    this.body.rotation.y += (Math.max(-1, Math.min(1, dx)) * 0.32 * allowed - this.body.rotation.y) * smoothing;
    this.body.rotation.x += (Math.max(-1, Math.min(1, dy)) * 0.22 * allowed - this.body.rotation.x) * smoothing;
    const near = Math.hypot(pointer.x - x, pointer.y - y) < radius * 1.4 ? 1 : 0;
    this.hover = (this.hover ?? 0) + (near - (this.hover ?? 0)) * smoothing;
  }

  fly(deltaSeconds) {
    if (!this.place) return;
    const step = 1 - Math.exp(-deltaSeconds * FLIGHT_SPEED);
    const { place, targetPlace } = this;
    for (const name of ["x", "y", "projector"]) {
      place[name] += (targetPlace[name] - place[name]) * step;
    }
    // Размер меняется во сколько-то раз, а не на сколько-то пикселей, иначе полёт рваный.
    place.radius *= (targetPlace.radius / place.radius) ** step;
  }

  // Подбирает расстояние до камеры, чтобы сфера совпадала со звёздами памяти.
  fitCamera() {
    const { camera, width, height } = this.studio;
    const halfHeight = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    const { x, y, radius, projector } = this.place;
    const distance = height / (2 * halfHeight * radius);
    camera.position.set(0, 0, distance);
    camera.near = Math.max(0.1, distance - 8);
    camera.far = distance + 12;
    // Сдвигаем кадр, а не саму сферу: у края окна она не вытягивается.
    camera.setViewOffset(width, height, width / 2 - x, height / 2 - y, width, height);
    const pixelRatio = this.studio.renderer.getPixelRatio();
    this.uniforms.size.value = pixelRatio * Math.max(MIN_PIXEL_SIZE, radius / 53);
    const share = Math.min(1, Math.max(MIN_PARTICLES, (radius / FULL_RADIUS) ** 2));
    this.particles.geometry.setDrawRange(0, Math.round(this.particleCount * share));
    this.projector.update(this.time, this.level, projector * this.uniforms.power.value);
  }

  placeRings() {
    const { align, listening } = this.values;
    this.rings.forEach(({ ring, options }, number) => {
      const [x, y, z] = options.tilt;
      const wobble = Math.sin(this.time * 0.4 + number * 2) * 0.1 * (1 - align);
      // Когда Джарвис слушает, кольца поворачиваются к человеку, как мишень.
      const facing = Math.PI / 2;
      ring.rotation.set(
        x + (facing - x) * align + wobble, y * (1 - align) + wobble, z * (1 - align));
      ring.rotateY(this.ringAngle * options.turn);
      // При сборке кольца прилетают снаружи одно за другим.
      const arrival = Math.min(1, Math.max(0, this.assembly * 1.8 - 0.5 - number * 0.15));
      const eased = 1 - (1 - arrival) ** 3;
      const pulse = 1 + this.level * (0.03 + listening * 0.03) * (number + 1);
      ring.scale.setScalar((2.2 - 1.2 * eased) * pulse);
      ring.visible = arrival > 0;
    });
  }

  draw() {
    if (!this.studio) return;
    this.studio.resize();
    if (!this.studio.width || !this.place) return;
    this.fitCamera();
    this.placeRings();
    const { uniforms, values } = this;
    for (const name of ["waves", "listening", "thinking", "speaking"]) {
      uniforms[name].value = values[name];
    }
    uniforms.time.value = this.time;
    uniforms.rotation.value = this.rotation;
    uniforms.level.value = this.level;
    uniforms.assembly.value = this.assembly;
    uniforms.flow.value = values.rings;
    uniforms.hover.value = this.hover ?? 0;
    // Сердце бьётся раз в несколько секунд: короткий подъём яркости по всей сфере.
    uniforms.beat.value = Math.exp(-((this.time - (this.extras?.lastBeat ?? -9)) * 3.2));
    uniforms.power.value = Math.min(1, this.assembly * 1.4);
    this.coreLight.intensity = (2.2 + this.level * 7) * uniforms.power.value;
    this.studio.draw();
  }
}
