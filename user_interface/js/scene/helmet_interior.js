// Внутренности шлема Джарвиса для заставки: каркас из шестигранников под бронёй,
// мягкая подкладка, рёбра жёсткости, проекторы у висков, кабели и гидравлика шеи.
// Сначала зритель видит голый каркас, потом пластины закрывают его, а изнутри шлема
// видно подкладку и приборы.

import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

// Сетка шлема: 260 колец сверху вниз и 320 точек в каждом. Нулевой столбец смотрит назад.
const ROWS = 260;
const COLUMNS = 320;
// Лицевая часть шлема (маска) — всё, что дальше этой границы вперёд.
const MASK_FRONT = 0.16;

// Шестигранники на поверхности. Возвращает расстояние до края клетки и номер клетки.
const HEX_SHADER = `
  vec3 hexagon(vec2 point) {
    vec2 cell = vec2(1.0, 1.7320508);
    vec2 first = mod(point, cell) - cell * 0.5;
    vec2 second = mod(point - cell * 0.5, cell) - cell * 0.5;
    vec2 nearest = dot(first, first) < dot(second, second) ? first : second;
    vec2 center = point - nearest;
    nearest = abs(nearest);
    float border = 0.5 - max(dot(nearest, normalize(cell)), nearest.x);
    return vec3(border, center);
  }
  float random2(vec2 point) {
    return fract(sin(dot(point, vec2(12.9898, 78.233))) * 43758.5453);
  }
`;

// Слой рисуется чуть внутри брони: точки сдвигаются против нормали.
function addLayer(material, uniforms, inset, fragment) {
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec3 bodyPoint;\nvarying vec2 gridPlace;")
      .replace("#include <begin_vertex>", `
        #include <begin_vertex>
        transformed -= normalize(objectNormal) * ${inset.toFixed(3)};
        bodyPoint = position;
        gridPlace = uv;
      `);
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>
        uniform float growth, time, power;
        uniform vec3 glowColor;
        varying vec3 bodyPoint;
        varying vec2 gridPlace;
        ${HEX_SHADER}`)
      .replace("#include <map_fragment>", `#include <map_fragment>\n${fragment.color}`)
      .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>\n${fragment.light}`);
  };
}

// Каркас: решётка из шестигранных рёбер, по которой бегут огоньки.
function createCage(geometry, uniforms, palette) {
  const material = new THREE.MeshStandardMaterial({
    color: palette.frame, metalness: 0.95, roughness: 0.32, side: THREE.DoubleSide,
  });
  addLayer(material, uniforms, 0.04, {
    color: `
      vec3 hex = hexagon(gridPlace * vec2(34.0, 15.0));
      float rib = 1.0 - smoothstep(0.05, 0.085, hex.x);
      // Между рёбрами пусто: сквозь каркас видно лицо, пока маска не поднялась.
      if (rib < 0.5) discard;
      diffuseColor.rgb *= 0.8 + 0.4 * random2(hex.yz);
    `,
    light: `
      float pulse = smoothstep(0.92, 1.0, sin(gridPlace.y * 40.0 - time * 5.0 + random2(hex.yz) * 6.0));
      float lit = step(0.8, random2(hex.yz + 3.1));
      totalEmissiveRadiance += glowColor * (pulse * lit * 1.4 + 0.04) * power;
    `,
  });
  material.customProgramCacheKey = () => "helmet-cage";
  return new THREE.Mesh(geometry, material);
}

// Подкладка: стёганые подушки с тонкими светящимися швами. Видна только изнутри.
function createLiner(geometry, uniforms) {
  const material = new THREE.MeshStandardMaterial({
    color: 0x1a1b1f, metalness: 0.15, roughness: 0.7, side: THREE.BackSide,
  });
  addLayer(material, uniforms, 0.075, {
    color: `
      // Перед лицом подкладка растёт вслед за маской и чуть отстаёт, чтобы были видны
      // светящиеся клетки брони.
      if (bodyPoint.z > ${MASK_FRONT.toFixed(2)} && bodyPoint.y > growth - 0.32) discard;
      vec3 pad = hexagon(gridPlace * vec2(22.0, 10.0));
      float pillow = smoothstep(0.0, 0.32, pad.x);
      diffuseColor.rgb *= 0.35 + 0.75 * pillow;
    `,
    light: `
      float seam = 1.0 - smoothstep(0.0, 0.035, pad.x);
      float front = bodyPoint.z > ${MASK_FRONT.toFixed(2)}
        ? 1.0 - smoothstep(0.0, 0.18, growth - 0.32 - bodyPoint.y) : 0.0;
      float wave = 0.55 + 0.45 * sin(time * 2.0 + bodyPoint.y * 6.0);
      totalEmissiveRadiance += glowColor * (seam * 0.3 * wave + front * 1.2) * power;
    `,
  });
  material.customProgramCacheKey = () => "helmet-liner";
  return new THREE.Mesh(geometry, material);
}

// Точка сетки шлема, подтянутая к середине головы, чтобы ребро шло по внутренней стороне.
function pointOf(positions, row, column, shrink = 0.86) {
  const index = (row * COLUMNS + (((column % COLUMNS) + COLUMNS) % COLUMNS)) * 3;
  const point = new THREE.Vector3(positions[index], positions[index + 1], positions[index + 2]);
  const middle = new THREE.Vector3(0, point.y * 0.35, 0);
  return middle.lerp(point, shrink);
}

function createTube(points, radius, material) {
  const curve = new THREE.CatmullRomCurve3(points);
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, points.length * 3, radius, 10), material);
  mesh.castShadow = true;
  return { mesh, curve };
}

// Рёбра: кольца по затылку и вискам и дуга через макушку от уха до уха.
function createRibs(positions, metal, lamps) {
  const group = new THREE.Group();
  const rows = [70, 150, 205];
  const lampPlaces = [];
  for (const row of rows) {
    const points = [];
    for (let column = 200; column <= 440; column += 10) points.push(pointOf(positions, row, column));
    const { mesh, curve } = createTube(points, 0.022, metal);
    group.add(mesh);
    for (let step = 1; step < 12; step += 1) lampPlaces.push(curve.getPoint(step / 12));
  }
  for (const [column, from, to] of [[80, 18, 0], [240, 0, 18]]) {
    // Дуга над головой: левый бок, макушка, правый бок.
    const points = [];
    if (from > to) for (let row = 215; row >= 18; row -= 12) points.push(pointOf(positions, row, column, 0.9));
    else for (let row = 18; row <= 215; row += 12) points.push(pointOf(positions, row, column, 0.9));
    const { mesh, curve } = createTube(points, 0.026, metal);
    group.add(mesh);
    for (let step = 1; step < 8; step += 1) lampPlaces.push(curve.getPoint(step / 8));
  }
  // Маленькие лампы и заклёпки по рёбрам.
  const bolts = new THREE.InstancedMesh(new THREE.SphereGeometry(0.016, 10, 8), lamps, lampPlaces.length);
  lampPlaces.forEach((place, index) => bolts.setMatrixAt(index, new THREE.Matrix4().makeTranslation(place)));
  group.add(bolts);
  return group;
}

// Проекторы у висков: корпус, линза и слабый луч к лицу.
function createProjectors(metal, glass, beam) {
  const group = new THREE.Group();
  for (const side of [-1, 1]) {
    const body = new THREE.Mesh(new RoundedBoxGeometry(0.08, 0.06, 0.14, 3, 0.018), metal);
    body.position.set(side * 0.56, 0.1, 0.02);
    // Линза смотрит в глаз зрителя, который сидит внутри шлема.
    body.rotation.y = Math.atan2(-side * 0.56, -0.3);
    const lens = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.026, 0.03, 20), glass.lens);
    lens.rotation.x = Math.PI / 2;
    lens.position.set(0, 0, 0.095);
    body.add(lens);
    const cone = new THREE.Mesh(new THREE.ConeGeometry(0.05, 0.2, 24, 1, true), beam);
    cone.rotation.x = -Math.PI / 2;
    cone.position.set(0, 0, 0.17);
    body.add(cone);
    // Ряд маленьких индикаторов на корпусе.
    for (let index = 0; index < 3; index += 1) {
      const led = new THREE.Mesh(new THREE.BoxGeometry(0.012, 0.008, 0.02), glass.led);
      led.position.set(side * -0.051, 0.018 - index * 0.016, -0.04);
      body.add(led);
    }
    group.add(body);
  }
  return group;
}

// Кабели идут от затылка вдоль висков к проекторам.
function createCables(rubber, lit) {
  const group = new THREE.Group();
  for (const side of [-1, 1]) {
    for (let index = 0; index < 3; index += 1) {
      const spread = index * 0.035;
      const points = [
        new THREE.Vector3(side * (0.18 + spread), -0.82, -0.42),
        new THREE.Vector3(side * (0.42 + spread * 0.5), -0.5, -0.4 + spread),
        new THREE.Vector3(side * (0.52 + spread * 0.3), -0.18, -0.12),
        new THREE.Vector3(side * 0.56, 0.08 - spread, -0.04),
      ];
      group.add(createTube(points, index === 1 ? 0.016 : 0.011, index === 1 ? lit : rubber).mesh);
    }
  }
  return group;
}

// Гидравлика шеи видна, пока шея ещё не закрыта бронёй.
function createNeck(metal, chrome, rubber) {
  const group = new THREE.Group();
  for (let index = 0; index < 6; index += 1) {
    const angle = (index / 6) * Math.PI * 2 + 0.3;
    const bottom = new THREE.Vector3(Math.sin(angle) * 0.36, -1.12, Math.cos(angle) * 0.3 - 0.06);
    const top = new THREE.Vector3(Math.sin(angle) * 0.26, -0.74, Math.cos(angle) * 0.22 - 0.06);
    const length = bottom.distanceTo(top);
    const direction = top.clone().sub(bottom).normalize();
    const sleeve = new THREE.Mesh(new THREE.CylinderGeometry(0.032, 0.036, length * 0.6, 14), metal);
    sleeve.position.copy(bottom).addScaledVector(direction, length * 0.3);
    sleeve.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction);
    const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.014, length * 0.55, 10), chrome);
    rod.position.copy(bottom).addScaledVector(direction, length * 0.72);
    rod.quaternion.copy(sleeve.quaternion);
    group.add(sleeve, rod);
  }
  // Позвонки: кольца вокруг оси шеи.
  for (let index = 0; index < 4; index += 1) {
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.17 - index * 0.008, 0.03, 10, 32), index % 2 ? rubber : metal);
    ring.rotation.x = Math.PI / 2;
    ring.position.set(0, -1.08 + index * 0.1, -0.08);
    group.add(ring);
  }
  return group;
}

export class HelmetInterior {
  // geometry — целый шлем (не разрезанный), palette — цвета Джарвиса.
  constructor(geometry, palette, growth) {
    this.uniforms = {
      growth, time: { value: 0 }, power: { value: 0 },
      glowColor: { value: new THREE.Color(palette.light) },
    };
    this.group = new THREE.Group();
    this.metal = new THREE.MeshStandardMaterial({ color: palette.frame, metalness: 1, roughness: 0.3 });
    this.chrome = new THREE.MeshStandardMaterial({ color: 0xd8dde3, metalness: 1, roughness: 0.12 });
    this.rubber = new THREE.MeshStandardMaterial({ color: 0x101113, metalness: 0.1, roughness: 0.8 });
    this.lamps = new THREE.MeshStandardMaterial({ color: 0, emissive: palette.light, emissiveIntensity: 0 });
    this.lit = new THREE.MeshStandardMaterial({
      color: 0x15161a, roughness: 0.5, emissive: palette.light, emissiveIntensity: 0,
    });
    // Линза — тёмное стекло с мягкой подсветкой, чтобы вблизи она не слепила.
    this.lens = new THREE.MeshStandardMaterial({
      color: 0x05070a, metalness: 0.2, roughness: 0.08, emissive: palette.light, emissiveIntensity: 0,
    });
    this.beam = new THREE.MeshBasicMaterial({
      color: palette.light, transparent: true, opacity: 0, depthWrite: false,
      blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    });
    const positions = geometry.attributes.position.array;
    this.cage = createCage(geometry, this.uniforms, palette);
    this.liner = createLiner(geometry, this.uniforms);
    this.group.add(
      this.cage, this.liner, createRibs(positions, this.metal, this.lamps),
      createProjectors(this.metal, { lens: this.lens, led: this.lamps }, this.beam), createCables(this.rubber, this.lit),
      createNeck(this.metal, this.chrome, this.rubber),
    );
    this.light = new THREE.PointLight(palette.light, 0, 2.2, 1.6);
    this.light.position.set(0, 0.1, -0.1);
    this.group.add(this.light);
  }

  // power — сколько энергии в костюме, inside — насколько зритель внутри шлема.
  update(time, power, inside) {
    this.uniforms.time.value = time;
    this.uniforms.power.value = power;
    const blink = 0.5 + 0.5 * Math.sin(time * 9.0);
    this.lamps.emissiveIntensity = power * (1.2 + blink * 1.6);
    this.lit.emissiveIntensity = power * (0.4 + 0.6 * Math.sin(time * 3.0) ** 2);
    this.lens.emissiveIntensity = power * 0.45;
    this.beam.opacity = inside * power * 0.06;
    this.light.intensity = inside * power * 1.6;
  }
}
