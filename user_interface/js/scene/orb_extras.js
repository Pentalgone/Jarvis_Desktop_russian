// Живые слои сферы поверх частиц: голографические оболочки вокруг ядра, силовые линии
// с бегущими кометами, молнии, ударные волны от голоса и световые импульсы на кольцах.
// Всё считается в программах видеокарты, поэтому кадры не тяжелеют.

import * as THREE from "three";
import { pseudoRandom } from "./timeline.js";

// Наклон такой же, как у частиц и звёзд памяти.
const SPIN = `
  vec3 spin(vec3 point, float angle) {
    point.xz = mat2(cos(angle), -sin(angle), sin(angle), cos(angle)) * point.xz;
    point.yz = mat2(0.94, -0.34, 0.34, 0.94) * point.yz;
    return point;
  }
`;

// ---------- Голографические оболочки ----------

const SHELL_VERTEX = `
  ${SPIN}
  uniform float rotation, shellTurn;
  varying vec3 local, normalInView, viewDirection;
  void main() {
    local = normalize(position);
    vec3 point = spin(position, rotation * shellTurn);
    vec4 inView = modelViewMatrix * vec4(point, 1.0);
    normalInView = normalize(normalMatrix * spin(normal, rotation * shellTurn));
    viewDirection = normalize(-inView.xyz);
    gl_Position = projectionMatrix * inView;
  }
`;

const SHELL_FRAGMENT = `
  uniform vec3 color, spark;
  uniform float time, power, level, thinking, shellKind, assembly;
  varying vec3 local, normalInView, viewDirection;
  const float PI = 3.14159265;
  float line(float value, float width) {
    return smoothstep(width, 0.0, abs(fract(value) - 0.5) - (0.5 - width));
  }
  void main() {
    float latitude = asin(clamp(local.y, -1.0, 1.0));
    float longitude = atan(local.z, local.x);
    float light;
    if (shellKind < 0.5) {
      // Сетка широт и долгот, как у голограммы планеты.
      light = line(latitude / PI * 12.0, 0.04) + line(longitude / PI * 12.0, 0.04) * cos(latitude);
    } else {
      // Соты на сфере.
      vec2 point = vec2(longitude * 4.0, latitude * 4.6);
      vec2 cell = vec2(1.0, 1.7320508);
      vec2 first = mod(point, cell) - cell * 0.5;
      vec2 second = mod(point - cell * 0.5, cell) - cell * 0.5;
      vec2 nearest = dot(first, first) < dot(second, second) ? first : second;
      nearest = abs(nearest);
      light = smoothstep(0.44, 0.5, max(dot(nearest, normalize(cell)), nearest.x));
    }
    // Луч сканера проходит снизу вверх, и за ним сетка вспыхивает.
    float scan = fract(time * (0.12 + thinking * 0.3) + shellKind * 0.5) * 2.4 - 1.2;
    float band = exp(-pow((local.y - scan) * 7.0, 2.0));
    float facing = abs(dot(normalize(normalInView), normalize(viewDirection)));
    float rim = pow(1.0 - facing, 2.5);
    float strength = (light * (0.16 + band * 1.1 + level * 0.4) + rim * 0.25 + band * 0.12)
      * (0.55 + thinking * 0.6);
    vec3 result = mix(color, spark, band * 0.6) * strength * power * smoothstep(0.4, 1.0, assembly);
    gl_FragColor = vec4(result, 0.0);
  }
`;

// ---------- Силовые линии с кометами ----------

const LINE_COUNT = 16;
const COMETS_PER_LINE = 2;
const TRAIL = 34;
// Тусклые точки вдоль всей петли: по ним видно саму линию поля.
const GUIDE_POINTS = 240;

const FIELD_VERTEX = `
  ${SPIN}
  attribute vec3 info;
  attribute float trail;
  uniform float time, rotation, level, flow, assembly, size, thinking, speaking;
  varying float brightness, heat;
  const float PI = 3.14159265;
  void main() {
    float azimuth = info.x;
    float loop = info.y;
    // Петля магнитного поля: r = L·sin²θ. Начинается и кончается у поверхности сферы.
    float start = asin(sqrt(1.02 / loop));
    float speed = 0.07 + flow * 0.05 + thinking * 0.12;
    // Точки дорожки стоят на месте, а кометы бегут по петле с коротким хвостом.
    float isGuide = step(1.5, trail);
    float tail = trail * (1.0 - isGuide);
    float along = mix(fract(info.z + time * speed / loop) - tail * 0.22, info.z, isGuide);
    float theta = mix(start, PI - start, clamp(along, 0.0, 1.0));
    float radius = loop * sin(theta) * sin(theta);
    float wobble = sin(time * 1.3 + azimuth * 3.0) * 0.04 * (1.0 + speaking * level * 4.0);
    vec3 point = vec3(radius * sin(theta) * cos(azimuth + wobble), radius * cos(theta),
      radius * sin(theta) * sin(azimuth + wobble));
    // Ось поля немного наклонена относительно оси вращения.
    point.xy = mat2(0.96, -0.28, 0.28, 0.96) * point.xy;
    point = spin(point, rotation * 0.6);
    vec4 inView = modelViewMatrix * vec4(point, 1.0);
    gl_Position = projectionMatrix * inView;
    float head = mix(pow(1.0 - tail, 1.3), 0.0, isGuide);
    float ends = smoothstep(0.0, 0.08, along) * smoothstep(1.0, 0.92, along);
    float front = clamp((point.z + 1.8) / 3.6, 0.0, 1.0);
    gl_PointSize = size * mix(0.7 + head * 2.4, 0.8, isGuide) * (0.6 + front * 0.6);
    float guideLight = isGuide * (0.09 + 0.07 * sin(along * 40.0 - time * 3.0));
    brightness = (head + guideLight) * ends * (0.4 + front * 0.8) * smoothstep(0.5, 1.0, assembly)
      * (0.55 + level * 0.9 + thinking * 0.4);
    heat = head * head;
  }
`;

const FIELD_FRAGMENT = `
  uniform vec3 color, spark;
  uniform float power;
  varying float brightness, heat;
  void main() {
    float glow = smoothstep(0.5, 0.0, length(gl_PointCoord - 0.5));
    gl_FragColor = vec4(mix(color, spark, heat) * brightness * glow * glow * 1.6 * power, 0.0);
  }
`;

function createFieldGeometry() {
  const count = LINE_COUNT * (COMETS_PER_LINE * TRAIL + GUIDE_POINTS);
  const info = new Float32Array(count * 3);
  const trail = new Float32Array(count);
  let index = 0;
  for (let line = 0; line < LINE_COUNT; line += 1) {
    const azimuth = (line / LINE_COUNT) * Math.PI * 2 + pseudoRandom(line) * 0.3;
    // Петли разного размера: ближние плотнее, дальние шире.
    const loop = 1.3 + pseudoRandom(line + 0.5) * 0.6;
    for (let comet = 0; comet < COMETS_PER_LINE; comet += 1) {
      const phase = comet / COMETS_PER_LINE + pseudoRandom(line * 7 + comet) * 0.2;
      for (let step = 0; step < TRAIL; step += 1) {
        info.set([azimuth, loop, phase], index * 3);
        trail[index] = step / TRAIL;
        index += 1;
      }
    }
    for (let step = 0; step < GUIDE_POINTS; step += 1) {
      info.set([azimuth, loop, (step + 0.5) / GUIDE_POINTS], index * 3);
      trail[index] = 2;
      index += 1;
    }
  }
  const geometry = new THREE.BufferGeometry();
  // Положение считает видеокарта. Этот массив нужен только для размера.
  geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  geometry.setAttribute("info", new THREE.BufferAttribute(info, 3));
  geometry.setAttribute("trail", new THREE.BufferAttribute(trail, 1));
  return geometry;
}

// ---------- Спиральный диск звёздной пыли ----------

const DISK_COUNT = 5200;

const DISK_VERTEX = `
  ${SPIN}
  attribute vec3 dust;
  uniform float time, rotation, level, flow, assembly, size, speaking;
  varying float brightness, heat;
  void main() {
    float distance = dust.x;
    // Внутренние витки вращаются быстрее внешних, поэтому рукава закручиваются.
    float angle = dust.y + time * (0.18 + flow * 0.08) / (distance * distance) ;
    float lift = dust.z * 0.04 * (1.0 + speaking * level * 3.0);
    vec3 point = vec3(cos(angle) * distance, lift, sin(angle) * distance);
    // Диск наклонён к зрителю, чтобы спираль была видна, а не только ребро.
    point.yz = mat2(0.6, -0.8, 0.8, 0.6) * point.yz;
    point.xy = mat2(0.98, -0.2, 0.2, 0.98) * point.xy;
    point.xz = mat2(cos(rotation * 0.4), -sin(rotation * 0.4), sin(rotation * 0.4), cos(rotation * 0.4)) * point.xz;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(point, 1.0);
    float front = clamp((point.z + 2.0) / 4.0, 0.0, 1.0);
    float inner = smoothstep(2.2, 1.15, distance);
    gl_PointSize = size * (0.45 + fract(dust.y * 13.7) * 0.9) * (0.6 + front * 0.5);
    brightness = inner * (0.22 + front * 0.45) * smoothstep(0.6, 1.0, assembly) * (0.8 + level * 0.8);
    heat = inner * inner * 0.6;
  }
`;

function createDiskGeometry(count) {
  const dust = new Float32Array(count * 3);
  for (let index = 0; index < count; index += 1) {
    const distance = 1.12 + Math.pow(pseudoRandom(index + 0.11), 1.6) * 1.1;
    // Две спиральные ветви и немного случайной пыли между ними.
    const arm = index % 2 ? Math.PI : 0;
    const spread = (pseudoRandom(index + 0.33) - 0.5) * (index % 5 ? 0.55 : 3.0);
    dust.set([distance, arm + distance * 2.4 + spread, pseudoRandom(index + 0.77) * 2 - 1], index * 3);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  geometry.setAttribute("dust", new THREE.BufferAttribute(dust, 3));
  return geometry;
}

// ---------- Молнии ----------

const ARC_COUNT = 7;
const ARC_POINTS = 64;

const ARC_VERTEX = `
  ${SPIN}
  attribute vec2 arc;
  uniform float time, rotation, level, thinking, speaking, size, assembly;
  varying float brightness;
  float random(float value) { return fract(sin(value * 91.345) * 47453.5453); }
  void main() {
    float number = arc.x;
    float along = arc.y;
    // Каждая молния живёт долю секунды и появляется снова в другом месте.
    float rate = 1.4 + thinking * 3.0 + speaking * level * 5.0;
    float moment = floor(time * rate + number * 0.37);
    float age = fract(time * rate + number * 0.37);
    float chance = 0.25 + thinking * 0.45 + speaking * level * 0.6;
    float alive = step(random(moment * 13.1 + number), chance) * smoothstep(0.0, 0.05, age)
      * smoothstep(0.5, 0.2, age);
    vec3 from = normalize(vec3(random(moment + number) - 0.5, random(moment * 1.7 + number) - 0.5,
      random(moment * 2.3 + number) - 0.5));
    vec3 to = normalize(from + vec3(random(moment * 3.1) - 0.5, random(moment * 4.7) - 0.5,
      random(moment * 5.3) - 0.5) * 1.2);
    vec3 point = mix(from * 0.38, to * (0.66 + random(moment * 6.1) * 0.3), along);
    // Ломаная линия: чем дальше от концов, тем сильнее изгибы.
    float jag = sin(along * 3.14159);
    float seed = floor(along * 12.0) + moment * 7.0;
    point += (vec3(random(seed), random(seed + 0.3), random(seed + 0.7)) - 0.5) * 0.12 * jag;
    point = spin(point, rotation);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(point, 1.0);
    gl_PointSize = size * (1.2 + (1.0 - jag) * 0.5);
    brightness = alive * (0.6 + 0.6 * random(seed * 3.0)) * smoothstep(0.7, 1.0, assembly);
  }
`;

const ARC_FRAGMENT = `
  uniform vec3 color, spark;
  uniform float power;
  varying float brightness;
  void main() {
    float glow = smoothstep(0.5, 0.0, length(gl_PointCoord - 0.5));
    gl_FragColor = vec4(mix(spark, vec3(1.0), 0.4) * brightness * glow * 1.8 * power, 0.0);
  }
`;

function createArcGeometry() {
  const count = ARC_COUNT * ARC_POINTS;
  const arc = new Float32Array(count * 2);
  for (let index = 0; index < count; index += 1) {
    arc.set([Math.floor(index / ARC_POINTS), (index % ARC_POINTS) / (ARC_POINTS - 1)], index * 2);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  geometry.setAttribute("arc", new THREE.BufferAttribute(arc, 2));
  return geometry;
}

// ---------- Ударные волны ----------

const WAVE_VERTEX = `
  varying vec2 place;
  void main() {
    place = uv * 2.0 - 1.0;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const WAVE_FRAGMENT = `
  uniform vec3 color, spark;
  uniform float age, strength, power;
  varying vec2 place;
  void main() {
    float distance = length(place);
    float radius = 0.18 + age * 0.8;
    float ring = exp(-pow((distance - radius) * 34.0, 2.0)) + exp(-pow((distance - radius) * 9.0, 2.0)) * 0.3;
    float fade = (1.0 - age) * (1.0 - age) * strength;
    gl_FragColor = vec4(mix(spark, color, age) * ring * fade * power, 0.0);
  }
`;

const WAVE_COUNT = 4;

export class OrbExtras {
  // uniforms — общие значения сферы, glow — смешивание света с окном.
  // quality — доля частиц для этой видеокарты.
  constructor(uniforms, glow, quality = 1) {
    this.uniforms = uniforms;
    this.group = new THREE.Group();
    this.shells = [0.52, 0.64].map((radius, index) => {
      const material = new THREE.ShaderMaterial({
        ...glow, vertexShader: SHELL_VERTEX, fragmentShader: SHELL_FRAGMENT, side: THREE.DoubleSide,
        uniforms: { ...uniforms, shellKind: { value: index }, shellTurn: { value: index ? -0.7 : 1.4 } },
      });
      const shell = new THREE.Mesh(new THREE.IcosahedronGeometry(radius, 6), material);
      this.group.add(shell);
      return shell;
    });
    this.field = new THREE.Points(createFieldGeometry(), new THREE.ShaderMaterial({
      ...glow, vertexShader: FIELD_VERTEX, fragmentShader: FIELD_FRAGMENT, uniforms,
    }));
    this.arcs = new THREE.Points(createArcGeometry(), new THREE.ShaderMaterial({
      ...glow, vertexShader: ARC_VERTEX, fragmentShader: ARC_FRAGMENT, uniforms,
    }));
    this.disk = new THREE.Points(createDiskGeometry(Math.round(DISK_COUNT * quality)), new THREE.ShaderMaterial({
      ...glow, vertexShader: DISK_VERTEX, fragmentShader: FIELD_FRAGMENT, uniforms,
    }));
    for (const points of [this.field, this.arcs, this.disk]) points.frustumCulled = false;
    this.waves = Array.from({ length: WAVE_COUNT }, () => {
      const material = new THREE.ShaderMaterial({
        ...glow, vertexShader: WAVE_VERTEX, fragmentShader: WAVE_FRAGMENT,
        uniforms: { ...uniforms, age: { value: 1 }, strength: { value: 0 } },
      });
      const wave = new THREE.Mesh(new THREE.PlaneGeometry(4.4, 4.4), material);
      wave.position.z = 0.2;
      wave.visible = false;
      this.group.add(wave);
      return { wave, born: -10, strength: 0 };
    });
    this.group.add(this.disk, this.field, this.arcs);
    this.nextWave = 0;
    this.lastLevel = 0;
    this.lastBeat = 0;
  }

  // Новая ударная волна: от слога в речи или от «удара сердца» сферы.
  launchWave(time, strength) {
    const slot = this.waves[this.nextWave];
    this.nextWave = (this.nextWave + 1) % WAVE_COUNT;
    slot.born = time;
    slot.strength = strength;
  }

  update(time, level, values) {
    // Голос: каждый резкий подъём громкости даёт волну.
    if (values.speaking > 0.5 && level > 0.35 && level - this.lastLevel > 0.12) {
      this.launchWave(time, 0.6 + level * 0.8);
    }
    this.lastLevel = level;
    // В покое сфера изредка «бьётся», как сердце: тихая волна раз в несколько секунд.
    const beatEvery = values.thinking > 0.5 ? 1.2 : 4.5;
    if (time - this.lastBeat > beatEvery) {
      this.lastBeat = time;
      this.launchWave(time, values.thinking > 0.5 ? 0.45 : 0.28);
    }
    for (const slot of this.waves) {
      const age = (time - slot.born) / 1.6;
      slot.wave.visible = age >= 0 && age < 1;
      slot.wave.material.uniforms.age.value = Math.min(1, Math.max(0, age));
      slot.wave.material.uniforms.strength.value = slot.strength;
    }
  }
}

// ---------- Световые импульсы на кольцах ----------

const COMET_VERTEX = `
  varying float along;
  void main() {
    along = uv.x;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const COMET_FRAGMENT = `
  uniform vec3 color, spark;
  uniform float time, power, level, cometSpeed, cometShift;
  varying float along;
  void main() {
    // Два импульса бегут по кольцу, за каждым тянется гаснущий хвост.
    float light = 0.0;
    for (int index = 0; index < 2; index++) {
      float head = fract(time * cometSpeed + cometShift + float(index) * 0.5);
      float behind = fract(head - along);
      light += pow(1.0 - behind, 18.0) * 1.6 + pow(1.0 - behind, 4.0) * 0.12;
    }
    gl_FragColor = vec4(mix(color, spark, 0.5) * light * (0.6 + level * 1.2) * power, 0.0);
  }
`;

// Тонкий светящийся обод, по которому бегут импульсы. radius — радиус кольца.
export function createRingComets(radius, uniforms, glow, speed, shift) {
  const geometry = new THREE.TorusGeometry(radius, 0.006, 6, 220);
  geometry.rotateX(Math.PI / 2);
  return new THREE.Mesh(geometry, new THREE.ShaderMaterial({
    ...glow, vertexShader: COMET_VERTEX, fragmentShader: COMET_FRAGMENT,
    uniforms: { ...uniforms, cometSpeed: { value: speed }, cometShift: { value: shift } },
  }));
}
