// Броня Джарвиса и роботов: загрузка деталей, металл, свечение и рост снизу вверх.
// Детали лепит программа tools/build_armour.py.

import * as THREE from "three";
import { CUTS, cutGeometry, PIECE_SHADER } from "./armour_pieces.js";
import { getTextureSize } from "./studio.js";

const FOLDER = new URL("../../models/armour/", import.meta.url).href;
const FLOAT_BYTES = 4;
// Сколько строк и столбцов в сетке каждой детали. Те же числа в tools/build_armour.py.
export const PART_SIZES = {
  helmet: { rows: 260, columns: 320 },
  neck: { rows: 60, columns: 120 },
  collar: { rows: 160, columns: 320 },
};
// Шея у всех роботов одинаковая.
const SHARED_FOLDERS = { neck: "jarvis" };

// Клетки, из которых собирается броня. findCell возвращает случайное число клетки
// и расстояние до её края.
const GROWTH_SHADER = `
  uniform float growth, power;
  uniform vec3 growthLight, glowColor;
  varying vec3 bodyPoint;
  vec3 scatter(vec3 cell) {
    return fract(sin(vec3(dot(cell, vec3(127.1, 311.7, 74.7)),
      dot(cell, vec3(269.5, 183.3, 246.1)), dot(cell, vec3(113.5, 271.9, 124.6)))) * 43758.5453);
  }
  vec2 findCell(vec3 point) {
    vec3 base = floor(point);
    vec3 part = fract(point);
    float first = 8.0, second = 8.0, number = 0.0;
    for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) for (int z = -1; z <= 1; z++) {
      vec3 shift = vec3(x, y, z);
      vec3 random = scatter(base + shift);
      vec3 away = shift + random * 0.8 + 0.1 - part;
      float distance = dot(away, away);
      if (distance < first) {
        second = first;
        first = distance;
        number = random.x;
      } else {
        second = min(second, distance);
      }
    }
    return vec2(number, sqrt(second) - sqrt(first));
  }
`;

// Шейдеры деталей отличаются только значениями, поэтому программа у них общая.
function addGrowth(material, uniforms) {
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", `
        #include <common>
        uniform float growth;
        varying vec3 bodyPoint;
      `)
      .replace("#include <begin_vertex>", `
        #include <begin_vertex>
        bodyPoint = position;
        // Новые пластинки сначала приподняты, а потом садятся на место.
        float fresh = smoothstep(0.34, 0.0, growth - bodyPoint.y);
        transformed += normalize(objectNormal) * fresh * 0.07;
      `);
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>\n${GROWTH_SHADER}\n${PIECE_SHADER}`)
      .replace("#include <map_fragment>", `
        bool isCut = pieceCut > 0.5;
        if (isCut && abs(findPiece(bodyPoint) - piece) > 0.5) discard;
        #include <map_fragment>
        float edgeLight = 0.0;
        float bare = 0.0;
        float age = growth - bodyPoint.y;
        if (age < 1.1) {
          vec2 cell = findCell(bodyPoint * 15.0);
          float cellAge = age - cell.x * 0.22;
          if (cellAge < 0.0) discard;
          float open = smoothstep(0.0, 0.12, cellAge);
          // Пластинка вырастает из своей середины.
          if (cell.y < (1.0 - open) * 0.5) discard;
          bare = 1.0 - smoothstep(0.25, 0.62, cellAge);
          float seam = 1.0 - smoothstep(0.02, 0.10, cell.y - (1.0 - open) * 0.5);
          edgeLight = seam * (1.0 - smoothstep(0.1, 0.7, cellAge)) * 2.2
            + (1.0 - smoothstep(0.0, 0.07, cellAge)) * 1.5;
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.20, 0.215, 0.235), bare);
        }
      `)
      .replace("#include <metalnessmap_fragment>", `
        #include <metalnessmap_fragment>
        // Прозрачность картинки хранит металл: половина — стекло или жемчуг, полная — металл.
        float metal = clamp(texture2D(map, vMapUv).a * 2.0 - 1.0, 0.0, 1.0);
        metalnessFactor = max(metal, bare);
      `)
      .replace("#include <emissivemap_fragment>", `
        #include <emissivemap_fragment>
        // Сжатие картинки оставляет слабые следы света на тёмных местах. Их отбрасываем.
        float lamp = max(texture2D(roughnessMap, vRoughnessMapUv).b - 0.14, 0.0) / 0.86;
        totalEmissiveRadiance += glowColor * lamp * power + growthLight * edgeLight;
        if (isCut && heat > 0.001) {
          totalEmissiveRadiance += growthLight * findPieceEdge(bodyPoint) * heat;
        }
      `);
  };
  material.customProgramCacheKey = () => "armour-growth";
}

async function loadTexture(name, isColor) {
  const response = await fetch(`${FOLDER}${name}.webp`);
  if (!response.ok) throw new Error(`Не загрузилась картинка ${name}`);
  // Картинка распаковывается в отдельном потоке, поэтому кадры не задерживаются.
  const file = await response.blob();
  const options = { premultiplyAlpha: "none", colorSpaceConversion: "none" };
  let image = await createImageBitmap(file, options);
  const limit = getTextureSize();
  if (image.width > limit) {
    // Восемь роботов с большими картинками не поместились бы в память слабой видеокарты.
    const size = { resizeWidth: limit, resizeHeight: Math.round(image.height * limit / image.width) };
    image.close();
    image = await createImageBitmap(file, { ...options, ...size, resizeQuality: "high" });
  }
  const texture = new THREE.Texture(image);
  texture.needsUpdate = true;
  texture.colorSpace = isColor ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  texture.flipY = false;
  texture.wrapS = THREE.RepeatWrapping;
  texture.anisotropy = 8;
  return texture;
}

// Деталь — сетка, обёрнутая вокруг формы, поэтому хватает одних положений точек.
async function loadGeometry(name, { rows, columns }) {
  const response = await fetch(`${FOLDER}${name}.bin`);
  if (!response.ok) throw new Error(`Не загрузилась деталь ${name}`);
  const positions = new Float32Array(await response.arrayBuffer());
  if (positions.byteLength !== rows * columns * 3 * FLOAT_BYTES) {
    throw new Error(`Деталь ${name} повреждена`);
  }
  const places = new Float32Array(rows * columns * 2);
  const indices = new Uint32Array((rows - 1) * (columns - 1) * 6);
  let next = 0;
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      const point = row * columns + column;
      places[point * 2] = column / (columns - 1);
      places[point * 2 + 1] = row / (rows - 1);
      if (row === rows - 1 || column === columns - 1) continue;
      const below = point + columns;
      indices.set([point, below, point + 1, point + 1, below, below + 1], next);
      next += 6;
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.BufferAttribute(places, 2));
  geometry.setIndex(new THREE.BufferAttribute(indices, 1));
  geometry.computeVertexNormals();
  return geometry;
}

// Файлы читаются один раз, а заставка, зал и портреты используют их вместе.
const savedParts = new Map();

function loadPart(folder, part) {
  const name = `${SHARED_FOLDERS[part] ?? folder}/${part}`;
  if (!savedParts.has(name)) {
    const files = Promise.all([
      loadGeometry(name, PART_SIZES[part]), loadTexture(`${name}_color`, true),
      loadTexture(`${name}_normal`, false), loadTexture(`${name}_surface`, false),
    ]);
    // После сбоя следующая попытка должна начаться заново.
    files.catch(() => savedParts.delete(name));
    savedParts.set(name, files);
  }
  return savedParts.get(name);
}

// Создаёт деталь робота или её кусок. state — значения роста и света, а piece — кусок
// из PIECES.
export async function createPart(folder, name, state, piece = { cut: CUTS.none, number: 0 }) {
  const [geometry, color, normal, surface] = await loadPart(folder, name);
  const material = new THREE.MeshPhysicalMaterial({
    map: color, normalMap: normal,
    roughnessMap: surface, aoMap: surface, metalness: 1, roughness: 1,
    clearcoat: 0.45, clearcoatRoughness: 0.16, side: THREE.DoubleSide,
  });
  const uniforms = {
    ...state, piece: { value: piece.number }, pieceCut: { value: piece.cut }, heat: { value: 0 },
  };
  addGrowth(material, uniforms);
  const shape = piece.cut === CUTS.none ? geometry : cutGeometry(geometry, piece);
  const mesh = new THREE.Mesh(shape, material);
  mesh.userData.uniforms = uniforms;
  return mesh;
}

// growth — высота, до которой броня уже собрана, power — яркость глаз и ламп.
export function createArmourState({ light }) {
  return {
    growth: { value: 100 }, power: { value: 1 },
    glowColor: { value: new THREE.Color(light) },
    growthLight: { value: new THREE.Color(light) },
  };
}
