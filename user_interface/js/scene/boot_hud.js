// Проверка систем на стекле шлема, пока снизу поднимается маска: список систем по левому
// краю, схема шлема по правому и шкала герметизации внизу.

import * as THREE from "three";
import { clamp } from "./timeline.js";

const DISTANCE = 0.4;
const SYSTEMS = [
  "Питание", "Каркас шлема", "Броневые пластины", "Маска", "Датчики", "Связь", "Голос", "Герметизация",
];
const SIZE = 512;

function createPanel(width, height) {
  const canvas = document.createElement("canvas");
  canvas.width = SIZE;
  canvas.height = Math.round((SIZE * height) / width);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({
    map: texture, transparent: true, depthTest: false, depthWrite: false,
    blending: THREE.AdditiveBlending, toneMapped: false, opacity: 0,
  }));
  mesh.renderOrder = 10;
  return { canvas, texture, mesh, ratio: height / width };
}

export class BootHud {
  constructor(camera, color) {
    this.camera = camera;
    this.color = `#${new THREE.Color(color).getHexString()}`;
    this.group = new THREE.Group();
    this.list = createPanel(1, 1.15);
    this.scheme = createPanel(1, 1);
    this.bar = createPanel(1, 0.12);
    this.group.add(this.list.mesh, this.scheme.mesh, this.bar.mesh);
    this.shown = "";
  }

  drawList(done, part) {
    const { canvas } = this.list;
    const context = canvas.getContext("2d");
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.strokeStyle = this.color;
    context.fillStyle = this.color;
    context.lineWidth = 2;
    context.globalAlpha = 0.9;
    context.font = "600 30px Segoe UI";
    context.fillText("Проверка систем", 24, 50);
    context.fillRect(24, 66, 200, 2);
    SYSTEMS.forEach((name, index) => {
      const y = 116 + index * 64;
      const isDone = index < done;
      const isActive = index === done;
      context.globalAlpha = isDone ? 0.95 : isActive ? 0.75 : 0.28;
      context.font = "400 28px Segoe UI";
      context.fillText(name, 64, y);
      context.strokeRect(24, y - 22, 24, 24);
      if (isDone) context.fillRect(29, y - 17, 14, 14);
      context.textAlign = "right";
      context.fillText(isDone ? "готово" : isActive ? `${Math.round(part * 100)}%` : "", SIZE - 24, y);
      context.textAlign = "left";
    });
    this.list.texture.needsUpdate = true;
  }

  // Схема: контур шлема по кругу и дуги, которые заполняются по мере проверки.
  drawScheme(share) {
    const { canvas } = this.scheme;
    const context = canvas.getContext("2d");
    const middle = SIZE / 2;
    context.clearRect(0, 0, SIZE, SIZE);
    context.strokeStyle = this.color;
    context.fillStyle = this.color;
    context.globalAlpha = 0.35;
    context.lineWidth = 2;
    for (let ring = 0; ring < 3; ring += 1) {
      context.beginPath();
      context.arc(middle, middle, 120 + ring * 50, 0, Math.PI * 2);
      context.stroke();
    }
    context.globalAlpha = 0.95;
    context.lineWidth = 10;
    context.beginPath();
    context.arc(middle, middle, 220, -Math.PI / 2, -Math.PI / 2 + share * Math.PI * 2);
    context.stroke();
    for (let mark = 0; mark < 60; mark += 1) {
      const angle = (mark / 60) * Math.PI * 2;
      context.globalAlpha = mark / 60 < share ? 0.9 : 0.25;
      context.lineWidth = mark % 5 ? 2 : 4;
      context.beginPath();
      context.moveTo(middle + Math.cos(angle) * 178, middle + Math.sin(angle) * 178);
      context.lineTo(middle + Math.cos(angle) * (mark % 5 ? 190 : 200), middle + Math.sin(angle) * (mark % 5 ? 190 : 200));
      context.stroke();
    }
    // Простой силуэт шлема в середине.
    context.globalAlpha = 0.8;
    context.lineWidth = 4;
    context.beginPath();
    context.moveTo(middle - 60, middle + 70);
    context.quadraticCurveTo(middle - 82, middle - 40, middle, middle - 92);
    context.quadraticCurveTo(middle + 82, middle - 40, middle + 60, middle + 70);
    context.lineTo(middle + 26, middle + 90);
    context.lineTo(middle - 26, middle + 90);
    context.closePath();
    context.stroke();
    context.fillRect(middle - 44, middle - 6, 30, 8);
    context.fillRect(middle + 14, middle - 6, 30, 8);
    context.font = "600 40px Segoe UI";
    context.textAlign = "center";
    context.fillText(`${Math.round(share * 100)}%`, middle, middle + 150);
    context.textAlign = "left";
    this.scheme.texture.needsUpdate = true;
  }

  drawBar(share) {
    const { canvas } = this.bar;
    const context = canvas.getContext("2d");
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = this.color;
    context.strokeStyle = this.color;
    context.globalAlpha = 0.85;
    context.font = "600 22px Segoe UI";
    context.fillText("Герметизация", 0, 24);
    context.textAlign = "right";
    context.fillText(`${Math.round(share * 100)}%`, SIZE, 24);
    context.textAlign = "left";
    context.globalAlpha = 0.3;
    context.fillRect(0, 38, SIZE, 10);
    context.globalAlpha = 0.95;
    context.fillRect(0, 38, SIZE * share, 10);
    this.bar.texture.needsUpdate = true;
  }

  // share — насколько поднялась маска, visible — насколько виден экран.
  update(share, visible) {
    this.group.visible = visible > 0.01;
    if (!this.group.visible) return;
    const { camera } = this;
    this.group.position.copy(camera.position);
    this.group.quaternion.copy(camera.quaternion);
    const height = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * DISTANCE;
    const width = height * camera.aspect;
    const flicker = visible * (0.85 + 0.15 * Math.sin(share * 90));
    const place = (panel, size, x, y) => {
      panel.mesh.scale.set(size, size * panel.ratio, 1);
      panel.mesh.position.set(x, y, -DISTANCE);
      panel.mesh.material.opacity = flicker;
    };
    const size = Math.min(width * 0.34, height * 0.62);
    place(this.list, size, -width + size * 0.62, height * 0.12);
    place(this.scheme, size * 0.82, width - size * 0.52, height * 0.2);
    place(this.bar, width * 0.5, 0, -height * 0.78);
    // Перерисовываем, только когда меняется видимое число.
    const percent = Math.round(clamp(share) * 100);
    const done = Math.min(SYSTEMS.length, Math.floor(clamp(share) * SYSTEMS.length * 1.02));
    const key = `${percent}`;
    if (key === this.shown) return;
    this.shown = key;
    this.drawList(done, (clamp(share) * SYSTEMS.length) % 1);
    this.drawScheme(clamp(share));
    this.drawBar(clamp(share));
  }

  dispose() {
    for (const panel of [this.list, this.scheme, this.bar]) {
      panel.texture.dispose();
      panel.mesh.material.dispose();
      panel.mesh.geometry.dispose();
    }
  }
}
