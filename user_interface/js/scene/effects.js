// Ангар для заставки: площадка, лучи света, пыль и искры от ударов.

import * as THREE from "three";
import { pseudoRandom } from "./timeline.js";

const SPARK_GRAVITY = 3.4;
const SPARK_SECONDS = 1.1;

const BEAM_VERTEX = `
  varying vec2 place;
  varying vec3 normalInView;
  varying vec3 viewDirection;
  void main() {
    place = uv;
    vec4 inView = modelViewMatrix * vec4(position, 1.0);
    normalInView = normalize(normalMatrix * normal);
    viewDirection = normalize(-inView.xyz);
    gl_Position = projectionMatrix * inView;
  }
`;
const BEAM_FRAGMENT = `
  uniform vec3 color;
  uniform float power;
  varying vec2 place;
  varying vec3 normalInView;
  varying vec3 viewDirection;
  void main() {
    // К краям конуса луч тает, поэтому похож на свет в пыльном воздухе.
    float edge = pow(abs(dot(normalInView, viewDirection)), 2.6);
    // На краях сглаживание даёт числа чуть меньше нуля. Степень от них — ошибка,
    // из-за которой почернел бы весь экран.
    float height = pow(max(place.y, 0.0), 1.7);
    gl_FragColor = vec4(color * edge * height * power, 1.0);
  }
`;

const FLOOR_FRAGMENT = `
  uniform vec3 color;
  uniform float power, time;
  varying vec2 place;
  float line(float value, float width) {
    return smoothstep(width, 0.0, abs(value));
  }
  void main() {
    vec2 point = (place - 0.5) * 2.0;
    float distance = length(point);
    float angle = atan(point.y, point.x);
    float ticks = step(0.5, fract(angle * 11.459)) * line(distance - 0.50, 0.011);
    float dashes = step(0.2, fract(angle * 1.9099 + time * 0.06)) * line(distance - 0.62, 0.004);
    float rings = line(distance - 0.44, 0.004) + line(distance - 0.78, 0.0025);
    float spokes = line(fract(angle * 1.9099) - 0.5, 0.006) * step(0.62, distance)
      * step(distance, 0.78);
    // Круг света расходится по полу от центра.
    float pulse = line(distance - fract(time * 0.22), 0.09) * 0.25;
    float light = ticks + dashes + rings + spokes * 0.7 + pulse * (1.0 - distance);
    light += exp(-distance * 5.5) * 0.4;
    gl_FragColor = vec4(color * light * power * smoothstep(1.0, 0.35, distance), 1.0);
  }
`;

const POINTS_VERTEX = `
  attribute float seed;
  uniform float time, size;
  varying float alpha;
  void main() {
    vec3 point = position;
    point.y = mod(point.y + time * (0.03 + seed * 0.07) + 3.0, 6.0) - 3.0;
    point.x += sin(time * 0.4 + seed * 40.0) * 0.12;
    vec4 inView = modelViewMatrix * vec4(point, 1.0);
    gl_PointSize = min(size * (0.35 + seed) / max(0.2, -inView.z), 26.0);
    alpha = (0.15 + seed * 0.5) * smoothstep(0.1, 0.9, -inView.z);
    gl_Position = projectionMatrix * inView;
  }
`;
const POINTS_FRAGMENT = `
  uniform vec3 color;
  uniform float power;
  varying float alpha;
  void main() {
    float glow = smoothstep(0.5, 0.0, length(gl_PointCoord - 0.5));
    gl_FragColor = vec4(color * glow * glow * alpha * power, 1.0);
  }
`;

const GLOW = { transparent: true, depthWrite: false, blending: THREE.AdditiveBlending };

function createBeam(color, position, tilt) {
  const height = 9;
  const material = new THREE.ShaderMaterial({
    ...GLOW, side: THREE.DoubleSide, vertexShader: BEAM_VERTEX, fragmentShader: BEAM_FRAGMENT,
    uniforms: { color: { value: new THREE.Color(color) }, power: { value: 0 } },
  });
  const geometry = new THREE.CylinderGeometry(0.12, 2.1, height, 64, 1, true);
  geometry.translate(0, -height / 2, 0);
  const beam = new THREE.Mesh(geometry, material);
  beam.position.set(...position);
  beam.rotation.z = tilt;
  return beam;
}

export class Hangar {
  constructor(theme, density) {
    this.group = new THREE.Group();
    this.floor = new THREE.Mesh(new THREE.PlaneGeometry(13, 13), new THREE.ShaderMaterial({
      ...GLOW, vertexShader: BEAM_VERTEX, fragmentShader: FLOOR_FRAGMENT,
      uniforms: {
        color: { value: new THREE.Color(theme.light) }, power: { value: 0 }, time: { value: 0 },
      },
    }));
    this.floor.rotation.x = -Math.PI / 2;
    this.floor.position.y = -1.72;
    this.beams = [
      createBeam(theme.rim, [-4.2, 6, -3.5], 0.36),
      createBeam(theme.rim, [4.2, 6, -3.5], -0.36),
      createBeam(theme.light, [0, 7, -4.5], 0),
    ];
    this.dust = this.createDust(theme, Math.round(1300 * density));
    this.group.add(this.floor, this.dust, ...this.beams);
  }

  createDust(theme, count) {
    const positions = new Float32Array(count * 3);
    const seeds = new Float32Array(count);
    for (let index = 0; index < count; index += 1) {
      positions[index * 3] = (pseudoRandom(index) - 0.5) * 11;
      positions[index * 3 + 1] = (pseudoRandom(index + 0.3) - 0.5) * 6;
      positions[index * 3 + 2] = (pseudoRandom(index + 0.7) - 0.5) * 11;
      seeds[index] = pseudoRandom(index + 0.9);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute("seed", new THREE.BufferAttribute(seeds, 1));
    return new THREE.Points(geometry, new THREE.ShaderMaterial({
      ...GLOW, vertexShader: POINTS_VERTEX, fragmentShader: POINTS_FRAGMENT,
      uniforms: {
        color: { value: new THREE.Color(theme.spark) }, power: { value: 0 },
        time: { value: 0 }, size: { value: 22 },
      },
    }));
  }

  // powers — яркость трёх лучей, они загораются по очереди.
  update(time, powers, floorPower) {
    this.beams.forEach((beam, index) => {
      beam.material.uniforms.power.value = (powers[index] ?? 0) * 0.2;
    });
    this.floor.material.uniforms.power.value = floorPower;
    this.floor.material.uniforms.time.value = time;
    this.dust.material.uniforms.power.value = Math.max(...powers) * 0.8;
    this.dust.material.uniforms.time.value = time;
  }
}

// Искры летят по дуге и гаснут. Их след вытянут по направлению полёта.
export class Sparks {
  // bursts — удары { time, position, power }.
  constructor(theme, bursts, density) {
    this.items = [];
    for (const [number, burst] of bursts.entries()) {
      const count = Math.round(70 * burst.power * density);
      for (let index = 0; index < count; index += 1) {
        const seed = number * 1000 + index;
        const angle = pseudoRandom(seed) * Math.PI * 2;
        const height = pseudoRandom(seed + 0.2) * 2 - 1;
        const ring = Math.sqrt(1 - height * height);
        const speed = (0.5 + pseudoRandom(seed + 0.4) * 2.6) * burst.power;
        this.items.push({
          time: burst.time,
          start: burst.position,
          velocity: new THREE.Vector3(
            Math.cos(angle) * ring, height + 0.35, Math.sin(angle) * ring).multiplyScalar(speed),
          life: SPARK_SECONDS * (0.35 + pseudoRandom(seed + 0.6) * 0.65),
        });
      }
    }
    const geometry = new THREE.BufferGeometry();
    this.positions = new Float32Array(this.items.length * 6);
    this.colors = new Float32Array(this.items.length * 6);
    geometry.setAttribute("position", new THREE.BufferAttribute(this.positions, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(this.colors, 3));
    this.hot = new THREE.Color(theme.spark).multiplyScalar(5);
    this.cold = new THREE.Color(theme.light);
    this.lines = new THREE.LineSegments(
      geometry, new THREE.LineBasicMaterial({ ...GLOW, vertexColors: true }));
    this.lines.frustumCulled = false;
  }

  place(item, age, offset) {
    const { start, velocity } = item;
    this.positions[offset] = start.x + velocity.x * age;
    this.positions[offset + 1] = start.y + velocity.y * age - SPARK_GRAVITY * age * age / 2;
    this.positions[offset + 2] = start.z + velocity.z * age;
  }

  update(time) {
    this.items.forEach((item, index) => {
      const age = time - item.time;
      const isAlive = age > 0 && age < item.life;
      const fade = isAlive ? 1 - age / item.life : 0;
      this.place(item, isAlive ? age : 0, index * 6);
      this.place(item, isAlive ? Math.max(0, age - 0.035) : 0, index * 6 + 3);
      for (const [channel, name] of ["r", "g", "b"].entries()) {
        const value = (this.cold[name] + (this.hot[name] - this.cold[name]) * fade) * fade;
        this.colors[index * 6 + channel] = value;
        this.colors[index * 6 + 3 + channel] = value * 0.2;
      }
    });
    this.lines.geometry.attributes.position.needsUpdate = true;
    this.lines.geometry.attributes.color.needsUpdate = true;
  }
}
