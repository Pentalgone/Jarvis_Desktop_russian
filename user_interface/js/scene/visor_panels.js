// Надписи на стекле шлема: слева — что Джарвис узнал о компьютере, справа — время
// и приветствие, внизу — строка, которая печатается по буквам. Панели висят ближе
// прицела, поэтому при лёгком покачивании головы видна глубина. Ближе всего — блики стекла.

import * as THREE from "three";
import { clamp, easeOut, mix } from "./timeline.js";

const PANEL_DEPTH = 2.4;
const GLASS_DEPTH = 1.1;
const WIDTH = 640;
const REDRAW_MILLISECONDS = 45;
const WEEKDAYS = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"];
const MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
  "сентября", "октября", "ноября", "декабря"];

// Короткое название видеокарты из длинной строки браузера.
function readVideoCard(renderer) {
  const context = renderer.getContext();
  const details = context.getExtension("WEBGL_debug_renderer_info");
  const text = details ? context.getParameter(details.UNMASKED_RENDERER_WEBGL) : "";
  const found = /ANGLE \([^,]*,\s*([^,(]+?)\s*(?:\(|Direct3D|,|$)/.exec(text);
  return (found?.[1] ?? text ?? "").replace(/\s+/g, " ").trim().slice(0, 28) || "не определена";
}

function getGreeting(hour) {
  if (hour < 5) return "Доброй ночи";
  if (hour < 12) return "Доброе утро";
  return hour < 18 ? "Добрый день" : "Добрый вечер";
}

function createPanel(height) {
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = height;
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, height / WIDTH), new THREE.MeshBasicMaterial({
    map: texture, transparent: true, depthWrite: false, depthTest: false,
    blending: THREE.AdditiveBlending, toneMapped: false,
  }));
  mesh.renderOrder = 5;
  return { canvas, context: canvas.getContext("2d"), texture, mesh };
}

// Блики на изогнутом стекле: мягкие косые полосы и лёгкая муть по краям.
const GLASS_FRAGMENT = `
  uniform vec3 color;
  uniform float time, strength;
  varying vec2 place;
  void main() {
    vec2 point = place - 0.5;
    float streak = smoothstep(0.035, 0.0, abs(point.x + point.y * 0.55 - 0.18 + sin(time * 0.3) * 0.02));
    streak += smoothstep(0.015, 0.0, abs(point.x + point.y * 0.55 - 0.27)) * 0.6;
    float edge = smoothstep(0.32, 0.7, length(point * vec2(1.0, 1.4)));
    vec3 light = vec3(1.0) * streak * 0.025 + color * edge * 0.03;
    gl_FragColor = vec4(light * strength, 1.0);
  }
`;
const GLASS_VERTEX = `
  varying vec2 place;
  void main() {
    place = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

export class VisorPanels {
  constructor(color, renderer) {
    this.color = `#${new THREE.Color(color).getHexString()}`;
    this.group = new THREE.Group();
    this.facts = [
      ["Процессор", `${navigator.hardwareConcurrency || "?"} потоков`],
      ["Видеокарта", readVideoCard(renderer)],
      ["Экран", `${screen.width} × ${screen.height}`],
      ["Сеть", navigator.onLine ? "подключена" : "нет подключения"],
      ["Голос", "готов"],
    ];
    this.left = createPanel(560);
    this.right = createPanel(300);
    this.bottom = createPanel(80);
    this.glass = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({
      vertexShader: GLASS_VERTEX, fragmentShader: GLASS_FRAGMENT, transparent: true,
      depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending,
      uniforms: { color: { value: new THREE.Color(color) }, time: { value: 0 }, strength: { value: 0 } },
    }));
    this.glass.renderOrder = 6;
    this.group.add(this.left.mesh, this.right.mesh, this.bottom.mesh, this.glass);
    this.drawnAt = -Infinity;
  }

  drawLeft(share) {
    const { context, canvas, texture } = this.left;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = this.color;
    context.strokeStyle = this.color;
    context.font = "600 46px Segoe UI";
    context.globalAlpha = 0.95;
    context.fillText("Сканирование", 0, 50);
    context.fillRect(0, 68, 330 * clamp(share * 3), 4);
    this.facts.forEach(([name, value], index) => {
      const appear = clamp(share * 6 - index * 0.8 - 0.4);
      if (appear <= 0) return;
      const y = 138 + index * 86;
      context.globalAlpha = 0.5 * appear;
      context.font = "400 30px Segoe UI";
      context.fillText(name, 0, y);
      context.globalAlpha = 0.95 * appear;
      context.font = "600 40px Segoe UI";
      const letters = Math.ceil(value.length * clamp(appear * 1.4));
      context.fillText(value.slice(0, letters), 0, y + 42);
      context.globalAlpha = 0.35 * appear;
      context.fillRect(0, y + 56, WIDTH * 0.8, 1);
    });
    texture.needsUpdate = true;
  }

  drawRight(share) {
    const { context, canvas, texture } = this.right;
    const now = new Date();
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = this.color;
    context.textAlign = "right";
    context.globalAlpha = 0.95 * clamp(share * 3);
    context.font = "200 110px Segoe UI";
    const time = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    context.fillText(time, WIDTH, 110);
    context.font = "400 28px Segoe UI";
    context.globalAlpha = 0.6 * clamp(share * 3 - 0.3);
    context.fillText(`${WEEKDAYS[now.getDay()]}, ${now.getDate()} ${MONTHS[now.getMonth()]}`, WIDTH, 156);
    context.globalAlpha = 0.95 * clamp(share * 3 - 0.8);
    context.font = "600 34px Segoe UI";
    const greeting = `${getGreeting(now.getHours())}, сэр`;
    context.fillText(greeting.slice(0, Math.ceil(greeting.length * clamp(share * 2.4 - 0.6))), WIDTH, 230);
    context.textAlign = "left";
    texture.needsUpdate = true;
  }

  drawBottom(share) {
    const { context, canvas, texture } = this.bottom;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = this.color;
    context.textAlign = "center";
    context.font = "400 28px Segoe UI";
    context.globalAlpha = 0.9;
    const line = "Интерфейс шлема готов. Все системы в норме.";
    const shown = line.slice(0, Math.floor(line.length * clamp(share * 1.8 - 0.5)));
    // Мигающий курсор в конце печатаемой строки.
    const cursor = shown.length < line.length && Math.floor(performance.now() / 260) % 2 ? "▌" : "";
    context.fillText(shown + cursor, WIDTH / 2, 50);
    context.textAlign = "left";
    texture.needsUpdate = true;
  }

  // width и height — половина видимой области на расстоянии прицела.
  update(time, opening, leaving, width, height, distance) {
    const fade = 1 - clamp(leaving * 1.6);
    const now = performance.now();
    if (now - this.drawnAt > REDRAW_MILLISECONDS) {
      this.drawnAt = now;
      this.drawLeft(opening);
      this.drawRight(opening);
      this.drawBottom(opening);
    }
    const scale = PANEL_DEPTH / distance;
    const halfWidth = width * scale;
    const halfHeight = height * scale;
    // Панели выезжают из-за краёв и чуть покачиваются, будто голова дышит.
    const slide = 1 - easeOut(clamp(opening * 1.5));
    const sway = Math.sin(time * 0.8) * 0.02;
    const place = (panel, size, x, y) => {
      panel.mesh.scale.setScalar(size);
      panel.mesh.position.set(x, y + sway * 0.5, -PANEL_DEPTH);
      panel.mesh.material.opacity = fade;
    };
    // В узком окне места по бокам нет, поэтому там остаются только часы и строка внизу.
    const isWide = halfWidth / halfHeight > 1.3;
    this.left.mesh.visible = isWide;
    place(this.left, halfWidth * 0.36, mix(-halfWidth * 0.62, -halfWidth * 1.2, slide) + sway, -halfHeight * 0.02);
    place(this.right, isWide ? halfWidth * 0.32 : halfWidth * 0.7, isWide ? mix(halfWidth * 0.62, halfWidth * 1.2, slide) + sway : 0,
      isWide ? halfHeight * 0.3 : halfHeight * 0.62);
    place(this.bottom, isWide ? halfWidth * 0.6 : halfWidth * 0.95, 0, -halfHeight * 0.69);
    this.glass.scale.set(width * (GLASS_DEPTH / distance) * 2, height * (GLASS_DEPTH / distance) * 2, 1);
    this.glass.position.set(-sway * 2, 0, -GLASS_DEPTH);
    this.glass.material.uniforms.time.value = time;
    this.glass.material.uniforms.strength.value = easeOut(clamp(opening * 2)) * fade;
  }

  dispose() {
    for (const panel of [this.left, this.right, this.bottom]) {
      panel.texture.dispose();
      panel.mesh.material.dispose();
      panel.mesh.geometry.dispose();
    }
    this.glass.material.dispose();
    this.glass.geometry.dispose();
  }
}
