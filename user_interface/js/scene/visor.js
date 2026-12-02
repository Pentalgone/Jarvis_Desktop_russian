// Вид изнутри шлема: стекло с приборами и тёмная оправа вокруг него.

import * as THREE from "three";
import { easeInOut, easeOut, mix, progress } from "./timeline.js";
import { VisorPanels } from "./visor_panels.js";

const DISTANCE = 3;

const SCREEN_VERTEX = `
  varying vec2 place;
  void main() {
    place = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

// Приборы нарисованы формулами, поэтому остаются чёткими на любом экране.
const SCREEN_FRAGMENT = `
  uniform vec3 color, spark;
  uniform float time, opening, aspect, fade;
  varying vec2 place;
  const float TURN = 6.2831853;
  // Ширина видимой части стекла. В узком окне прицел уменьшается, чтобы поместиться.
  float wide;

  float stroke(float value, float width) {
    return smoothstep(width + 0.0022, width, abs(value));
  }
  mat2 turn(float angle) {
    return mat2(cos(angle), -sin(angle), sin(angle), cos(angle));
  }
  float angleOf(vec2 point) {
    return fract(atan(point.y, point.x) / TURN);
  }
  // Дуга: часть кольца, которая постепенно прочерчивается.
  float arc(vec2 point, float radius, float width, float start, float part) {
    float angle = fract(angleOf(point) - start);
    return stroke(length(point) - radius, width) * step(angle, part);
  }
  float marks(vec2 point, float radius, float size, float count, float density) {
    float angle = fract(angleOf(point) * count);
    float isInside = step(abs(length(point) - radius), size);
    return isInside * step(angle, density);
  }
  float hexagons(vec2 point) {
    point *= 11.0;
    vec2 cell = vec2(1.0, 1.7320508);
    vec2 first = mod(point, cell) - cell * 0.5;
    vec2 second = mod(point - cell * 0.5, cell) - cell * 0.5;
    vec2 nearest = dot(first, first) < dot(second, second) ? first : second;
    nearest = abs(nearest);
    float border = max(dot(nearest, normalize(cell)), nearest.x);
    return smoothstep(0.455, 0.5, border);
  }
  float bracket(vec2 point, vec2 corner, float size) {
    vec2 local = (corner - abs(point)) ;
    float along = stroke(local.x, 0.0022) * step(0.0, local.y) * step(local.y, size);
    return along + stroke(local.y, 0.0022) * step(0.0, local.x) * step(local.x, size);
  }
  float random(float value) {
    return fract(sin(value * 91.345) * 47453.5453);
  }
  // Треугольный указатель на кольце.
  float pointer(vec2 point, float radius, float angle) {
    vec2 local = turn(-angle) * point - vec2(radius, 0.0);
    return step(abs(local.y), 0.022 - local.x * 0.9) * step(0.0, local.x) * step(local.x, 0.025);
  }

  // Прицел в середине: кольца, засечки, указатели и радар.
  float reticle(vec2 point, float draw) {
    float light = 0.0;
    float distance = length(point);
    light += arc(point, 0.30 * draw, 0.0030, 0.25, draw);
    light += arc(turn(time * 0.5) * point, 0.345 * draw, 0.0085, 0.0, 0.22 * draw) * 0.9;
    light += arc(turn(-time * 0.8) * point, 0.345 * draw, 0.0085, 0.5, 0.11 * draw) * 0.9;
    light += marks(turn(-time * 0.16) * point, 0.415 * draw, 0.013, 90.0, 0.16) * 0.75;
    light += marks(turn(time * 0.1) * point, 0.47 * draw, 0.004, 12.0, 0.72) * 0.8;
    light += arc(turn(time * 0.25) * point, 0.60 * draw, 0.0016, 0.1, 0.38 * draw) * 0.8;
    light += arc(turn(time * 0.25) * point, 0.60 * draw, 0.0016, 0.6, 0.38 * draw) * 0.8;
    light += arc(turn(-time * 0.4) * point, 0.66 * draw, 0.0045, 0.0, 0.06) * 0.7;
    light += arc(turn(-time * 0.4) * point, 0.66 * draw, 0.0045, 0.33, 0.06) * 0.7;
    light += arc(turn(-time * 0.4) * point, 0.66 * draw, 0.0045, 0.66, 0.06) * 0.7;
    for (int index = 0; index < 3; index++) {
      float angle = time * 0.7 + float(index) * TURN / 3.0;
      light += pointer(point, 0.52 * draw, angle) * draw;
    }
    // Радар: луч бежит по кругу и оставляет гаснущий след, на нём вспыхивают отметки.
    float sweep = fract(angleOf(point) - time * 0.45);
    float inside = step(distance, 0.285 * draw);
    light += inside * pow(1.0 - sweep, 7.0) * 0.55;
    for (int index = 0; index < 6; index++) {
      float seed = float(index) + 1.0;
      vec2 blip = vec2(cos(seed * 2.4), sin(seed * 2.4)) * (0.08 + random(seed) * 0.18);
      float age = fract(angleOf(blip) - time * 0.45);
      light += smoothstep(0.012, 0.004, length(point - blip)) * pow(1.0 - age, 2.0) * 1.6 * draw;
    }
    light += inside * (stroke(point.x, 0.0008) + stroke(point.y, 0.0008)) * 0.35;
    return light;
  }

  // Компас сверху: лента засечек едет, пока голова чуть поворачивается.
  float compass(vec2 point, float draw) {
    float band = step(abs(point.y - 0.8), 0.05) * step(abs(point.x), 0.62 * draw);
    float shift = point.x * 6.0 + sin(time * 0.3) * 2.0;
    float minor = step(fract(shift), 0.06) * step(point.y, 0.8);
    float major = step(fract(shift / 5.0), 0.012) * step(point.y, 0.83);
    float base = stroke(point.y - 0.77, 0.0012);
    float needle = step(abs(point.x), 0.012 - (0.86 - point.y) * 0.4) * step(0.82, point.y) * step(point.y, 0.86);
    return band * (minor * 0.6 + major) + base * step(abs(point.x), 0.62 * draw) + needle * draw;
  }

  // Голос: столбики внизу прыгают, как будто Джарвис говорит.
  float voice(vec2 point, float draw) {
    float column = floor(point.x * 60.0);
    float height = 0.01 + 0.045 * pow(random(column + floor(time * 14.0)), 2.0)
      * smoothstep(0.42, 0.0, abs(point.x)) * draw;
    float isBar = step(fract(point.x * 60.0), 0.55) * step(abs(point.x), 0.42);
    return isBar * step(abs(point.y + 0.8), height);
  }

  // Шкалы по бокам: столбики заполняются один за другим.
  float meters(vec2 point, float draw) {
    float light = 0.0;
    float side = abs(point.x) - (wide - 0.2);
    if (side > 0.0 && side < 0.13 && abs(point.y) < 0.45) {
      float row = floor((point.y + 0.45) * 22.0);
      float filled = step(row, 19.0 * draw * (0.6 + 0.4 * random(sign(point.x) + floor(time * 2.0))));
      float cell = step(fract((point.y + 0.45) * 22.0), 0.6);
      float width = step(side, 0.04 + 0.09 * random(row + sign(point.x) * 7.0));
      light += cell * width * (0.25 + filled * 0.75);
    }
    return light;
  }

  float hud(vec2 point) {
    float distance = length(point);
    float draw = smoothstep(0.0, 0.6, opening);
    float light = reticle(point, draw) + compass(point, draw) * 0.9 + voice(point, draw)
      + meters(point, draw) * 0.7;

    // Короткая линия горизонта по бокам прицела.
    float side = step(0.7, abs(point.x)) * step(abs(point.x), 0.7 + 0.1 * draw);
    light += stroke(point.y + sin(time * 0.5) * 0.01, 0.0016) * side;

    vec2 corner = vec2(wide - 0.16, 0.84) * mix(1.14, 1.0, draw);
    light += bracket(point, corner, 0.14 * draw) * 0.9;

    // Волна проверки проходит по стеклу, и за ней на миг видны соты.
    float wave = opening * 2.9;
    float front = smoothstep(0.42, 0.0, wave - distance) * step(distance, wave);
    light += hexagons(point) * front * 0.5;
    light += smoothstep(0.02, 0.0, abs(distance - wave)) * 0.9;
    return light;
  }

  void main() {
    float zoom = max(1.0, 1.55 / aspect);
    wide = aspect * zoom;
    vec2 point = (place - 0.5) * vec2(aspect, 1.0) * 2.0 * zoom;
    float distance = length(point);
    // Стекло слегка разводит цвета по краям, как настоящая линза.
    vec2 offset = point * 0.004;
    float light = hud(point);
    // Посередине цвета почти не расходятся, поэтому там приборы рисуются один раз.
    bool isEdge = distance > 0.75;
    float red = isEdge ? hud(point + offset) : light;
    float blue = isEdge ? hud(point - offset) : light;
    float draw = smoothstep(0.0, 0.6, opening);
    float flare = exp(-distance * 5.0) * (1.0 - draw) * 3.0;
    // Светлее становятся только самые яркие места, иначе пропадёт цвет темы.
    vec3 result = mix(color, spark, smoothstep(0.9, 2.2, light)) * light * 1.15 + color * flare * 2.0;
    result += vec3(max(red - light, 0.0), 0.0, max(blue - light, 0.0)) * 0.6;
    // Мягкое свечение у краёв стекла и редкие помехи при включении.
    result += color * smoothstep(1.0, 1.6, length(point / vec2(wide, 1.0)) * 1.3) * 0.05 * draw;
    float glitch = step(0.985, random(floor(place.y * 60.0) + floor(time * 20.0))) * (1.0 - draw);
    result += color * glitch * 0.6;
    result *= 0.94 + 0.06 * sin(gl_FragCoord.y * 1.4);
    result *= 0.97 + 0.03 * random(gl_FragCoord.x + gl_FragCoord.y * 13.0 + time);
    gl_FragColor = vec4(result * fade, 1.0);
  }
`;

// Отверстие в оправе похоже на забрало: сверху широкое, внизу уже, посередине — переносица.
function traceOpening(path, width, height) {
  path.moveTo(-width, height * 0.72);
  path.quadraticCurveTo(-width * 0.96, height, -width * 0.8, height);
  path.lineTo(-width * 0.2, height * 0.93);
  path.lineTo(width * 0.2, height * 0.93);
  path.lineTo(width * 0.8, height);
  path.quadraticCurveTo(width * 0.96, height, width, height * 0.72);
  path.lineTo(width * 0.93, -height * 0.38);
  path.quadraticCurveTo(width * 0.88, -height * 0.8, width * 0.62, -height * 0.86);
  path.lineTo(width * 0.22, -height * 0.98);
  path.lineTo(width * 0.1, -height * 0.84);
  path.lineTo(-width * 0.1, -height * 0.84);
  path.lineTo(-width * 0.22, -height * 0.98);
  path.lineTo(-width * 0.62, -height * 0.86);
  path.quadraticCurveTo(-width * 0.88, -height * 0.8, -width * 0.93, -height * 0.38);
  path.closePath();
}

function createFrame(width, height, scale, depth, material) {
  const shape = new THREE.Shape();
  shape.moveTo(-width * 2.4, -height * 2.4);
  shape.lineTo(width * 2.4, -height * 2.4);
  shape.lineTo(width * 2.4, height * 2.4);
  shape.lineTo(-width * 2.4, height * 2.4);
  shape.closePath();
  const hole = new THREE.Path();
  traceOpening(hole, width * scale, height * scale);
  shape.holes.push(hole);
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth, bevelEnabled: true, bevelThickness: 0.045, bevelSize: 0.045, bevelSegments: 5,
    curveSegments: 20,
  });
  return new THREE.Mesh(geometry, material);
}

export class Visor {
  constructor(theme, camera, renderer) {
    this.camera = camera;
    this.panels = new VisorPanels(theme.light, renderer);
    this.group = new THREE.Group();
    this.group.visible = false;
    this.screen = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      vertexShader: SCREEN_VERTEX, fragmentShader: SCREEN_FRAGMENT,
      uniforms: {
        color: { value: new THREE.Color(theme.light) },
        spark: { value: new THREE.Color(theme.spark) },
        time: { value: 0 }, opening: { value: 0 }, aspect: { value: 1 }, fade: { value: 1 },
      },
    }));
    this.screen.position.z = -DISTANCE;
    this.glow = new THREE.PointLight(theme.light, 0, 9);
    this.glow.position.set(0, 0.1, -DISTANCE + 0.9);
    this.metal = new THREE.MeshStandardMaterial({
      color: new THREE.Color(theme.armour).multiplyScalar(0.3), metalness: 0.9,
      roughness: 0.42, envMapIntensity: 0.5,
    });
    this.rubber = new THREE.MeshStandardMaterial({
      color: 0x111214, metalness: 0.1, roughness: 0.85, envMapIntensity: 0.2,
    });
    this.group.add(this.screen, this.glow, this.panels.group);
    this.frames = [];
  }

  // Размер оправы зависит от окна: стекло должно занимать почти весь экран.
  build(aspect) {
    for (const frame of this.frames) {
      this.group.remove(frame.mesh);
      frame.mesh.geometry.dispose();
    }
    const height = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2)) * DISTANCE;
    const width = height * aspect;
    this.screen.scale.set(width * 2, height * 2, 1);
    this.screen.material.uniforms.aspect.value = aspect;
    this.frames = [
      { scale: 0.97, depth: 0.1, near: 0.1, material: this.metal },
      { scale: 1.01, depth: 0.2, near: 0.42, material: this.rubber },
      { scale: 0.96, depth: 0.12, near: 0.8, material: this.metal },
    ].map(({ scale, depth, near, material }) => {
      // Ближние части оправы кажутся крупнее, поэтому отверстие в них уменьшаем.
      const closer = (DISTANCE - near) / DISTANCE;
      const mesh = createFrame(width * closer, height * closer, scale, depth, material);
      this.group.add(mesh);
      return { mesh, near };
    });
    this.aspect = aspect;
  }

  // opening: 0 — приборы выключены, 1 — полностью включены. leaving: шлем растворяется.
  update(time, opening, leaving) {
    if (this.aspect !== this.camera.aspect) this.build(this.camera.aspect);
    this.group.visible = true;
    this.group.position.copy(this.camera.position);
    this.group.quaternion.copy(this.camera.quaternion);
    const { uniforms } = this.screen.material;
    uniforms.time.value = time;
    uniforms.opening.value = opening;
    uniforms.fade.value = 1 - progress(leaving, 0.35, 1);
    this.screen.position.z = mix(-DISTANCE, -DISTANCE * 0.8, easeInOut(leaving));
    this.glow.intensity = 5 * easeOut(opening) * (1 - leaving);
    const height = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2)) * DISTANCE;
    this.panels.update(time, opening, leaving, height * this.camera.aspect, height, DISTANCE);
    for (const { mesh, near } of this.frames) {
      // В конце оправа расходится в стороны, как открытое забрало.
      mesh.scale.setScalar(mix(mix(1.22, 1, easeOut(opening)), 2.3 + near, easeInOut(leaving)));
      mesh.position.z = -DISTANCE + near;
    }
  }

  // Материалы оправы создаются сразу, но используются только после build.
  dispose() {
    this.panels.dispose();
    this.metal.dispose();
    this.rubber.dispose();
  }
}
