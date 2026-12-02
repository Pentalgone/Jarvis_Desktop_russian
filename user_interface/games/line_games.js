// «Четыре в ряд» и крестики-нолики на объёмном поле. Правила и ходы Джарвиса — в line_rules.js.

/* global Lines */
import { createEngine, createKit, wait, watchTheme } from "./kit.js";
import { THREE, TableScene, createGrooves, ease } from "./table_scene.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { getAgent } from "../js/agents.js";

const isFour = document.body.dataset.game === "four_in_row";
const MIN_THINKING = 420;
const PLAYER = 1;
const JARVIS = 2;
const LEVEL_NAMES = { 1: "Легко", 2: "Обычно", 3: "Сложно" };

const kit = await createKit({
  id: isFour ? "four_in_row" : "tic_tac_toe",
  title: isFour ? "Четыре в ряд" : "Крестики-нолики",
  rival: true,
  rules: isFour
    ? "Нажмите на столбец, и фишка упадёт на самый низ. Соберите четыре фишки подряд: по горизонтали, вертикали или диагонали.\nДжарвис на сложном уровне просчитывает ходы далеко вперёд и не прощает ошибок."
    : "Соберите линию раньше Джарвиса. На поле 3 на 3 нужно три знака подряд, на поле 5 на 5 — четыре.\nНа сложном уровне 3 на 3 Джарвис не проигрывает: лучшее, чего можно добиться, — ничья.",
  options: [
    { id: "level", title: "Сложность", value: "2", choices: [["1", "Легко"], ["2", "Обычно"], ["3", "Сложно"]] },
    ...(isFour ? [] : [{ id: "size", title: "Поле", value: "3", choices: [["3", "3 на 3"], ["5", "5 на 5"]] }]),
    { id: "first", title: "Первым ходит", value: "player", choices: [["player", "Вы"], ["jarvis", "Соперник"], ["turns", "По очереди"]] },
  ],
  variant: (options) => (isFour ? options.level : `${options.size}-${options.level}`),
  describeVariant: (options) => (isFour ? `Счёт на уровне «${LEVEL_NAMES[options.level]}»`
    : `Счёт: поле ${options.size} на ${options.size}, «${LEVEL_NAMES[options.level]}»`),
  actions: [{ id: "hint", title: "Подсказка" }],
  onAction: () => showHint(),
  start: () => start(),
  resultDelay: 900,
});

const engine = createEngine(({ name, board, level, side }) => Lines.chooseMove(name, board, level, side));
const agentPalette = getAgent(kit.agent.id).palette;
let scene = null;
try {
  scene = new TableScene(kit.field, isFour
    ? { yaw: 0, pitch: 0.18, radius: 4.9, fov: 30, target: [0, 3.25, 0] }
    : { yaw: 0, pitch: 0.95, radius: 2.6, fov: 30 });
  watchTheme((name) => scene.setTheme(name));
} catch (error) {
  console.warn("3D недоступно, поле будет плоским", error);
  kit.field.classList.add("flat");
}

let name = "tic_tac_toe";
let rules = Lines.GAMES.tic_tac_toe;
let board = [];
let level = 2;
let isBusy = false;
let gameNumber = 0;
let playerStarts = true;
let lastStarter = JARVIS;
let hintCell = -1;
const pieces = new Map();
let world = null;

// ---------- Материалы ----------

function createMaterials() {
  const grooves = createGrooves(256, true);
  grooves.repeat.set(1, 3);
  const glow = (color, power = 2) => new THREE.MeshStandardMaterial({
    color: 0, emissive: color, emissiveIntensity: power,
  });
  return {
    player: new THREE.MeshPhysicalMaterial({
      color: 0xd9d3c8, roughness: 0.3, metalness: 0.55, clearcoat: 0.7, roughnessMap: grooves,
    }),
    jarvis: new THREE.MeshPhysicalMaterial({
      color: agentPalette.armour, roughness: 0.28, metalness: 0.75, clearcoat: 0.8, roughnessMap: grooves,
    }),
    playerGlow: glow(0xffffff),
    jarvisGlow: glow(agentPalette.light, 2.4),
    frame: new THREE.MeshPhysicalMaterial({ color: 0x1b1d22, roughness: 0.35, metalness: 0.8, clearcoat: 0.6, roughnessMap: grooves }),
    well: new THREE.MeshPhysicalMaterial({ color: 0x0c0d10, roughness: 0.6, metalness: 0.3 }),
    line: glow(0xffffff, 3),
    rim: glow(0xffffff, 0.35),
    ghost: new THREE.MeshStandardMaterial({ color: 0xffffff, transparent: true, opacity: 0.28, depthWrite: false }),
  };
}

// ---------- «Четыре в ряд» ----------

const SLOT = 1;
const slotPlace = (index) => {
  const column = index % 7;
  const row = Math.floor(index / 7);
  return new THREE.Vector3((column - 3) * SLOT, (5 - row) * SLOT + 0.75, 0);
};

function createDiscGeometry() {
  const profile = [
    [0, -0.11], [0.3, -0.11], [0.36, -0.1], [0.39, -0.07], [0.395, 0], [0.39, 0.07], [0.36, 0.1],
    [0.3, 0.11], [0.26, 0.095], [0.2, 0.095], [0.18, 0.11], [0, 0.11],
  ].map(([r, y]) => new THREE.Vector2(r, y));
  const geometry = new THREE.LatheGeometry(profile, 48);
  geometry.rotateX(Math.PI / 2);
  return geometry;
}

function buildFour() {
  const materials = createMaterials();
  const group = new THREE.Group();
  const shape = new THREE.Shape();
  const width = 7 * SLOT + 0.7;
  const height = 6 * SLOT + 0.55;
  shape.moveTo(-width / 2, 0.2);
  shape.lineTo(width / 2, 0.2);
  shape.lineTo(width / 2, 0.2 + height);
  shape.lineTo(-width / 2, 0.2 + height);
  for (let index = 0; index < 42; index += 1) {
    const place = slotPlace(index);
    const hole = new THREE.Path();
    hole.absarc(place.x, place.y, 0.41, 0, Math.PI * 2, true);
    shape.holes.push(hole);
  }
  const plate = new THREE.ExtrudeGeometry(shape, {
    depth: 0.12, bevelEnabled: true, bevelSize: 0.03, bevelThickness: 0.03, bevelSegments: 3, curveSegments: 20,
  });
  for (const z of [0.16, -0.28]) {
    const mesh = new THREE.Mesh(plate, materials.frame);
    mesh.position.z = z;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);
  }
  // Светящиеся кольца вокруг ячеек на лицевой стороне.
  const rim = new THREE.TorusGeometry(0.43, 0.008, 6, 48);
  const rims = new THREE.InstancedMesh(rim, materials.rim, 42);
  for (let index = 0; index < 42; index += 1) {
    const place = slotPlace(index);
    rims.setMatrixAt(index, new THREE.Matrix4().makeTranslation(place.x, place.y, 0.31));
  }
  group.add(rims);
  const base = new THREE.Mesh(new RoundedBoxGeometry(width + 1.2, 0.3, 1.7, 3, 0.1), materials.frame);
  base.position.set(0, 0.05, -0.05);
  base.receiveShadow = true;
  base.castShadow = true;
  group.add(base);
  // Невидимые столбцы, на которые нажимают мышью.
  const pickMaterial = new THREE.MeshBasicMaterial({ visible: false });
  for (let column = 0; column < 7; column += 1) {
    const box = new THREE.Mesh(new THREE.BoxGeometry(SLOT, height + 1.5, 1), pickMaterial);
    box.position.set((column - 3) * SLOT, height / 2 + 0.6, 0);
    box.userData.pick = { cell: column, key: column };
    scene.pickables.push(box);
    group.add(box);
  }
  const ghost = new THREE.Mesh(createDiscGeometry(), materials.ghost);
  ghost.visible = false;
  group.add(ghost);
  scene.scene.add(group);
  scene.onTheme((theme) => {
    materials.frame.color.set(theme.armour).multiplyScalar(0.3);
    materials.line.emissive.set(theme.light);
    materials.rim.emissive.set(theme.light);
    materials.playerGlow.emissive.set(theme.light);
    materials.ghost.color.set(theme.light);
  });
  return { group, materials, ghost, disc: createDiscGeometry(), glowRing: new THREE.TorusGeometry(0.24, 0.014, 6, 40) };
}

function createFourPiece(side) {
  const piece = new THREE.Group();
  const body = new THREE.Mesh(world.disc, side === PLAYER ? world.materials.player : world.materials.jarvis);
  body.castShadow = true;
  const ring = new THREE.Mesh(world.glowRing, side === PLAYER ? world.materials.playerGlow : world.materials.jarvisGlow);
  ring.position.z = 0.1;
  piece.add(body, ring);
  return piece;
}

// ---------- Крестики-нолики ----------

const cellPlace = (index) => {
  const size = rules.columns;
  return new THREE.Vector3((index % size) - (size - 1) / 2, 0, Math.floor(index / size) - (size - 1) / 2)
    .multiplyScalar(1.08);
};

function buildTicTacToe() {
  const materials = createMaterials();
  const group = new THREE.Group();
  const size = rules.columns;
  const span = size * 1.08 + 0.5;
  const slab = new THREE.Mesh(new RoundedBoxGeometry(span, 0.4, span, 4, 0.14), materials.frame);
  slab.position.y = -0.2;
  slab.receiveShadow = true;
  slab.castShadow = true;
  group.add(slab);
  const well = new RoundedBoxGeometry(0.98, 0.06, 0.98, 2, 0.05);
  for (let index = 0; index < size * size; index += 1) {
    const mesh = new THREE.Mesh(well, materials.well);
    mesh.position.copy(cellPlace(index)).setY(0.005);
    mesh.receiveShadow = true;
    mesh.userData.pick = { cell: index, key: index };
    scene.pickables.push(mesh);
    group.add(mesh);
  }
  const ghost = new THREE.Group();
  group.add(ghost);
  scene.scene.add(group);
  scene.onTheme((theme) => {
    materials.frame.color.set(theme.armour).multiplyScalar(0.3);
    materials.well.color.set(theme.air).multiplyScalar(0.8);
    materials.line.emissive.set(theme.light);
    materials.playerGlow.emissive.set(theme.light);
    materials.ghost.color.set(theme.light);
  });
  const bar = new RoundedBoxGeometry(0.82, 0.16, 0.17, 3, 0.06);
  const ring = new THREE.TorusGeometry(0.29, 0.085, 20, 48);
  ring.rotateX(Math.PI / 2);
  return { group, materials, ghost, bar, ring, edge: new THREE.TorusGeometry(0.29, 0.012, 6, 48).rotateX(Math.PI / 2) };
}

function createMark(side, materials = world.materials) {
  const piece = new THREE.Group();
  if (side === PLAYER) {
    for (const angle of [Math.PI / 4, -Math.PI / 4]) {
      const arm = new THREE.Mesh(world.bar, materials === world.materials ? materials.player : materials.ghost);
      arm.rotation.y = angle;
      arm.position.y = 0.09;
      arm.castShadow = true;
      piece.add(arm);
    }
  } else {
    const ring = new THREE.Mesh(world.ring, materials === world.materials ? materials.jarvis : materials.ghost);
    ring.position.y = 0.09;
    ring.castShadow = true;
    piece.add(ring);
    if (materials === world.materials) {
      const edge = new THREE.Mesh(world.edge, materials.jarvisGlow);
      edge.position.y = 0.18;
      piece.add(edge);
    }
  }
  return piece;
}

// ---------- Поле ----------

function buildWorld() {
  if (world) {
    scene.scene.remove(world.group);
    scene.pickables.length = 0;
  }
  world = isFour ? buildFour() : buildTicTacToe();
  if (!isFour) {
    scene.home.radius = rules.columns === 3 ? 2.6 : 3.9;
    scene.view.radius = scene.home.radius;
  }
}

function placePieces() {
  for (const piece of pieces.values()) world.group.remove(piece);
  pieces.clear();
  board.forEach((side, index) => {
    if (!side) return;
    const piece = isFour ? createFourPiece(side) : createMark(side);
    piece.position.copy(isFour ? slotPlace(index) : cellPlace(index));
    pieces.set(index, piece);
    world.group.add(piece);
  });
  scene.invalidate();
}

async function dropPiece(index, side) {
  if (!scene) return;
  const piece = isFour ? createFourPiece(side) : createMark(side);
  const target = isFour ? slotPlace(index) : cellPlace(index);
  pieces.set(index, piece);
  world.group.add(piece);
  const startY = isFour ? 7.4 : 1.6;
  const fall = isFour ? 0.25 + (startY - target.y) * 0.055 : 0.45;
  piece.position.set(target.x, startY, target.z);
  if (!isFour) piece.rotation.y = side === PLAYER ? 0.9 : 0;
  await scene.animate(fall, (t) => {
    piece.position.y = startY + (target.y - startY) * t;
    if (!isFour) piece.rotation.y = (side === PLAYER ? 0.9 : 0) * (1 - t);
  }, isFour ? ease.bounce : ease.back);
  kit.sounds.play("drop", isFour ? 1 : 0.8);
}

// Победная линия светится, а её фишки пульсируют.
function showWin(line) {
  if (!scene) return;
  const places = line.map((index) => (isFour ? slotPlace(index) : cellPlace(index)));
  const from = places[0].clone();
  const to = places[places.length - 1].clone();
  const lift = isFour ? new THREE.Vector3(0, 0, 0.32) : new THREE.Vector3(0, 0.32, 0);
  from.add(lift);
  to.add(lift);
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.045, 1, 12), world.materials.line);
  beam.position.copy(from).lerp(to, 0.5);
  beam.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), to.clone().sub(from).normalize());
  world.group.add(beam);
  const length = from.distanceTo(to) + 0.5;
  scene.animate(0.6, (t) => beam.scale.set(1, length * t, 1), ease.out);
  const winners = line.map((index) => pieces.get(index)).filter(Boolean);
  scene.animate(1.6, (t) => {
    const pulse = 1 + Math.sin(t * Math.PI * 4) * 0.08 * (1 - t);
    for (const piece of winners) piece.scale.setScalar(pulse);
  });
}

// ---------- Игра ----------

const cellBox = document.createElement("div");
cellBox.className = "cells";
cellBox.setAttribute("role", "grid");
cellBox.setAttribute("aria-label", "Поле");
kit.field.append(cellBox);

function buildCells() {
  const columns = rules.columns;
  cellBox.style.setProperty("--columns", columns);
  const count = isFour ? columns : columns * rules.rows;
  cellBox.replaceChildren(...Array.from({ length: count }, (_, index) => {
    const cell = document.createElement("button");
    cell.type = "button";
    cell.addEventListener("click", () => clickCell(index));
    cell.addEventListener("focus", () => showHover(index));
    return cell;
  }));
}

function describeCells() {
  [...cellBox.children].forEach((cell, index) => {
    const label = isFour ? `Столбец ${index + 1}${Lines.findPlace(name, board, index) < 0 ? ", заполнен" : ""}`
      : `Строка ${Math.floor(index / rules.columns) + 1}, столбец ${(index % rules.columns) + 1}, `
        + ({ 0: "пусто", 1: "ваш крестик", 2: "нолик соперника" }[board[index]]);
    cell.setAttribute("aria-label", label);
    if (kit.field.classList.contains("flat") && !isFour) cell.textContent = { 0: "", 1: "✕", 2: "○" }[board[index]];
  });
}

function showHover(cell) {
  if (!world) return;
  const place = cell === null || isBusy || finished() ? -1 : Lines.findPlace(name, board, cell);
  if (isFour) {
    world.ghost.visible = place >= 0;
    if (place >= 0) world.ghost.position.copy(slotPlace(cell % 7)).setY(7.05);
  } else {
    world.ghost.clear();
    if (place >= 0) {
      const mark = createMark(PLAYER, { ...world.materials, player: world.materials.ghost });
      mark.position.copy(cellPlace(place));
      world.ghost.add(mark);
    }
  }
  scene.invalidate();
}

function markHint() {
  if (world?.hint) {
    world.group.remove(world.hint);
    world.hint = null;
  }
  if (!world || hintCell < 0) return;
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.4, 0.46, 40),
    new THREE.MeshBasicMaterial({ color: 0x5ee6ff, transparent: true, opacity: 0.9, toneMapped: false }));
  if (isFour) ring.position.copy(slotPlace(hintCell)).setZ(0.33);
  else {
    ring.rotation.x = -Math.PI / 2;
    ring.position.copy(cellPlace(hintCell)).setY(0.05);
  }
  world.group.add(ring);
  world.hint = ring;
  scene.invalidate();
}

const finished = () => Boolean(Lines.findWin(name, board)) || !Lines.getMoves(name, board).length;

function showStatus() {
  if (finished()) return;
  kit.setStatus(isBusy ? "Думает…" : "Ваш ход");
  kit.buttons.hint.disabled = isBusy;
}

async function put(index, side) {
  board[index] = side;
  hintCell = -1;
  markHint();
  showHover(null);
  await dropPiece(index, side);
  describeCells();
  kit.keep({ board: [...board], name, next: side === PLAYER ? JARVIS : PLAYER });
  const win = Lines.findWin(name, board);
  if (win) {
    showWin(win);
    kit.finish({ outcome: side === PLAYER ? "win" : "loss", text: side === PLAYER ? "Линия собрана." : "Соперник собрал линию." });
    return true;
  }
  if (!Lines.getMoves(name, board).length) {
    kit.finish({ outcome: "draw", text: "Свободных клеток не осталось." });
    return true;
  }
  return false;
}

async function clickCell(cell) {
  if (isBusy || finished()) return;
  const place = Lines.findPlace(name, board, cell);
  if (place < 0) {
    kit.sounds.play("error");
    return;
  }
  isBusy = true;
  kit.begin();
  const number = gameNumber;
  if (await put(place, PLAYER)) return;
  if (number === gameNumber) await jarvisTurn(number);
}

async function jarvisTurn(number) {
  isBusy = true;
  showStatus();
  kit.setThinking(true);
  const started = performance.now();
  const move = await engine({ engine: "lines", name, board: [...board], level, side: JARVIS });
  await wait(Math.max(0, MIN_THINKING - (performance.now() - started)));
  if (number !== gameNumber) return;
  kit.setThinking(false);
  const over = await put(move, JARVIS);
  if (number !== gameNumber) return;
  isBusy = false;
  if (!over) showStatus();
}

async function showHint() {
  if (isBusy || finished()) return;
  const number = gameNumber;
  const move = await engine({ engine: "lines", name, board: [...board], level: 3, side: PLAYER });
  if (number !== gameNumber || move < 0) return;
  hintCell = move;
  kit.say("hint");
  markHint();
}

function start() {
  gameNumber += 1;
  const options = kit.options;
  const saved = kit.saved;
  name = isFour ? "four_in_row" : (options.size === "5" ? "tic_tac_toe_big" : "tic_tac_toe");
  if (saved?.name && saved.name !== name) kit.keep(null);
  rules = Lines.GAMES[name];
  level = Number(options.level);
  board = Array.isArray(kit.saved?.board) && kit.saved.board.length === rules.columns * rules.rows
    ? kit.saved.board.map(Number) : Lines.create(name);
  hintCell = -1;
  isBusy = false;
  if (scene) {
    buildWorld();
    placePieces();
    scene.resetView();
  }
  buildCells();
  describeCells();
  kit.setThinking(false);
  const moves = board.filter(Boolean).length;
  if (moves) {
    kit.begin();
    kit.say("Продолжим.");
    if (kit.saved?.next === JARVIS) jarvisTurn(gameNumber);
    else showStatus();
    return;
  }
  playerStarts = options.first === "player" || (options.first === "turns" && lastStarter === JARVIS);
  lastStarter = playerStarts ? PLAYER : JARVIS;
  kit.say("start");
  if (playerStarts) showStatus();
  else {
    kit.begin();
    jarvisTurn(gameNumber);
  }
}

if (scene) {
  scene.isClickable = (hit) => !isBusy && !finished() && Lines.findPlace(name, board, hit.cell) >= 0;
  scene.onPick = (hit) => clickCell(hit.cell);
  scene.onHover = (hit) => showHover(hit ? hit.cell : null);
}
start();
