// Проектор под сферой: металлическое основание и конус света, в котором она висит.

import * as THREE from "three";

// Проектор виден немного сверху, как стол, на который смотрит человек.
const TILT = 0.3;
const BASE_HEIGHT = -1.72;
const BASE_RADIUS = 1.02;
const BEAM_HEIGHT = 1.5;
const TEETH = 64;

const BEAM_VERTEX = `
  varying vec2 place;
  varying vec3 normalInView, viewDirection;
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
  uniform float time, power, level;
  varying vec2 place;
  varying vec3 normalInView, viewDirection;
  void main() {
    // У края конуса свет мягче, поэтому он похож на луч, а не на стекло.
    float facing = abs(dot(normalize(normalInView), normalize(viewDirection)));
    float fade = pow(max(1.0 - place.y, 0.0), 2.2);
    float lines = 0.72 + 0.28 * sin(place.y * 90.0 - time * 5.0);
    float rays = 0.65 + 0.35 * sin(place.x * 150.8) * sin(place.x * 69.1 + time * 0.3);
    float light = facing * facing * fade * lines * rays * (0.34 + level * 0.5) * power;
    gl_FragColor = vec4(color * light, 0.0);
  }
`;

export class Projector {
  // glow — настройки прозрачности, с которыми свет прибавляется к окну.
  constructor(glow) {
    this.group = new THREE.Group();
    this.group.rotation.x = TILT;
    this.dark = new THREE.MeshStandardMaterial({ metalness: 1, roughness: 0.42 });
    this.bright = new THREE.MeshStandardMaterial({ metalness: 1, roughness: 0.2 });
    this.lamp = new THREE.MeshBasicMaterial();
    this.lampColor = new THREE.Color();
    this.uniforms = {
      color: { value: new THREE.Color() }, time: { value: 0 }, power: { value: 0 },
      level: { value: 0 },
    };
    this.base = new THREE.Group();
    this.base.position.y = BASE_HEIGHT;
    this.buildBase();
    const beam = new THREE.Mesh(
      new THREE.CylinderGeometry(0.95, 0.5, BEAM_HEIGHT, 96, 1, true),
      new THREE.ShaderMaterial({
        ...glow, vertexShader: BEAM_VERTEX, fragmentShader: BEAM_FRAGMENT,
        uniforms: this.uniforms, side: THREE.DoubleSide,
      }));
    beam.position.y = BASE_HEIGHT + BEAM_HEIGHT / 2 + 0.03;
    this.group.add(this.base, beam);
  }

  buildBase() {
    const profile = [
      [0, -0.06], [0.44, -0.06], [0.48, 0.02], [0.6, 0.02], [0.64, -0.02], [0.84, -0.04],
      [0.88, 0.01], [0.97, 0.01], [BASE_RADIUS, -0.05], [BASE_RADIUS, -0.13], [0.9, -0.2],
      [0, -0.2],
    ].reverse().map(([x, y]) => new THREE.Vector2(x, y));
    this.base.add(new THREE.Mesh(new THREE.LatheGeometry(profile, 128), this.dark));
    for (const [radius, height, thickness, material] of [
      [0.46, 0, 0.016, this.lamp], [0.62, 0.02, 0.01, this.bright],
      [0.925, 0.012, 0.013, this.lamp], [BASE_RADIUS, -0.09, 0.016, this.bright],
    ]) {
      const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, thickness, 10, 160), material);
      ring.rotation.x = Math.PI / 2;
      ring.position.y = height;
      this.base.add(ring);
    }
    // Зубцы между кольцами медленно вращаются.
    this.teeth = new THREE.InstancedMesh(
      new THREE.BoxGeometry(0.022, 0.03, 0.12), this.bright, TEETH);
    const item = new THREE.Object3D();
    for (let index = 0; index < TEETH; index += 1) {
      const angle = (index / TEETH) * Math.PI * 2;
      item.position.set(Math.sin(angle) * 0.74, -0.015, Math.cos(angle) * 0.74);
      item.rotation.y = angle;
      item.scale.z = index % 4 ? 0.6 : 1.25;
      item.updateMatrix();
      this.teeth.setMatrixAt(index, item.matrix);
    }
    this.base.add(this.teeth);
  }

  setTheme({ light, armour, plate }) {
    this.uniforms.color.value.set(light);
    this.lampColor.set(light);
    this.dark.color.set(armour).multiplyScalar(0.6);
    this.bright.color.set(plate);
  }

  // power от 0 до 1: проектор выдвигается снизу и включается.
  update(time, level, power) {
    this.group.visible = power > 0.01;
    if (!this.group.visible) return;
    this.base.scale.setScalar(0.4 + 0.6 * power);
    this.base.position.y = BASE_HEIGHT - (1 - power) * 0.8;
    this.teeth.rotation.y = time * 0.12;
    this.lamp.color.copy(this.lampColor).multiplyScalar(power * (0.9 + level));
    this.uniforms.time.value = time;
    this.uniforms.level.value = level;
    this.uniforms.power.value = power * power;
  }
}
