// Общая основа 3D-сцен: видеокарта, качество, отражения и свечение.

import * as THREE from "three";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";

// Чем слабее видеокарта, тем меньше точек и частиц и тем проще эффекты.
const QUALITY = {
  high: { pixelRatio: 2, samples: 4, bloom: true, particles: 1, textures: 2048 },
  medium: { pixelRatio: 1.25, samples: 2, bloom: true, particles: 0.6, textures: 1024 },
  low: { pixelRatio: 0.8, samples: 0, bloom: false, particles: 0.3, textures: 1024 },
};
const SOFTWARE_RENDERER = /swiftshader|basic render|software|llvmpipe/i;
const SIMPLE_VIDEO_CARD = /intel|uhd|iris|vega|radeon\(tm\) graphics|mali|adreno/i;

// Наибольший размер картинок на роботах. Он известен после создания первой сцены.
let textureSize = QUALITY.medium.textures;

export const getTextureSize = () => textureSize;

function readVideoCard(renderer) {
  const gl = renderer.getContext();
  const details = gl.getExtension("WEBGL_debug_renderer_info");
  return details ? gl.getParameter(details.UNMASKED_RENDERER_WEBGL) : "";
}

// Если видеокарта не определилась, выбираем среднее качество: оно подходит почти всем.
export function chooseQuality(videoCard) {
  if (SOFTWARE_RENDERER.test(videoCard)) return QUALITY.low;
  return !videoCard || SIMPLE_VIDEO_CARD.test(videoCard) ? QUALITY.medium : QUALITY.high;
}

// Отражения делают металл похожим на настоящий. Вместо фотографии используем
// маленькую студию с длинными лампами, поэтому лишний файл не нужен.
function createReflections(renderer, theme) {
  const room = new THREE.Scene();
  const geometry = new THREE.BoxGeometry();
  const walls = new THREE.Mesh(
    geometry, new THREE.MeshBasicMaterial({ color: 0x0a0b0d, side: THREE.BackSide }));
  walls.scale.setScalar(20);
  room.add(walls);
  const lamps = [
    { color: 0xffffff, power: 14, position: [0, 8, 2], size: [7, 0.2, 2.4] },
    { color: 0xffffff, power: 9, position: [-7, 2, 4], size: [0.2, 7, 1.1] },
    { color: theme.rim, power: 12, position: [8, 1, -2], size: [0.2, 8, 1.6] },
    { color: theme.light, power: 7, position: [2, -5, 6], size: [6, 0.2, 0.8] },
    { color: 0xffffff, power: 3, position: [3, 3, 9], size: [3, 1.4, 0.2] },
  ];
  for (const { color, power, position, size } of lamps) {
    const material = new THREE.MeshBasicMaterial({ color });
    material.color.multiplyScalar(power);
    const lamp = new THREE.Mesh(geometry, material);
    lamp.position.set(...position);
    lamp.scale.set(...size);
    room.add(lamp);
  }
  const generator = new THREE.PMREMGenerator(renderer);
  const target = generator.fromScene(room, 0.03);
  generator.dispose();
  for (const item of room.children) item.material.dispose();
  geometry.dispose();
  return target;
}

// Освобождает память видеокарты. Иначе каждая открытая сцена занимала бы её навсегда.
function disposeObject(root) {
  root.traverse((item) => {
    item.geometry?.dispose();
    for (const material of [item.material ?? []].flat()) {
      for (const value of Object.values(material)) if (value?.isTexture) value.dispose();
      material.dispose();
    }
  });
}

export class Studio {
  constructor(canvas, theme, { isTransparent = false, bloom = 0.55, threshold = 1 } = {}) {
    this.canvas = canvas;
    this.renderer = new THREE.WebGLRenderer({
      canvas, alpha: isTransparent, antialias: isTransparent, powerPreference: "high-performance",
    });
    this.quality = chooseQuality(readVideoCard(this.renderer));
    textureSize = this.quality.textures;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(38, 1, 0.02, 60);
    this.setTheme(theme);
    if (!isTransparent && this.quality.bloom) this.addBloom(bloom, threshold);
    this.resize();
  }

  addBloom(strength, threshold) {
    const target = new THREE.WebGLRenderTarget(1, 1, {
      type: THREE.HalfFloatType, samples: this.quality.samples,
    });
    this.composer = new EffectComposer(this.renderer, target);
    // Светиться должны только лампы и глаза, а не весь металл, поэтому порог высокий.
    this.bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), strength, 0.7, threshold);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.composer.addPass(this.bloom);
    this.composer.addPass(new OutputPass());
  }

  setTheme(theme) {
    this.theme = theme;
    this.reflections?.dispose();
    this.reflections = createReflections(this.renderer, theme);
    this.scene.environment = this.reflections.texture;
  }

  resize() {
    const { clientWidth: width, clientHeight: height } = this.canvas;
    if (!width || !height || (width === this.width && height === this.height)) return;
    this.width = width;
    this.height = height;
    const pixelRatio = Math.min(devicePixelRatio, this.quality.pixelRatio);
    this.renderer.setPixelRatio(pixelRatio);
    this.renderer.setSize(width, height, false);
    this.composer?.setPixelRatio(pixelRatio);
    this.composer?.setSize(width, height);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
  }

  draw() {
    this.resize();
    if (this.composer) this.composer.render();
    else this.renderer.render(this.scene, this.camera);
  }

  dispose() {
    disposeObject(this.scene);
    this.reflections.dispose();
    this.composer?.dispose();
    this.bloom?.dispose();
    this.renderer.dispose();
    // Браузер хранит ограниченное число 3D-окон, поэтому это закрываем сразу.
    this.renderer.forceContextLoss();
  }
}
