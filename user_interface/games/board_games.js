// Шахматы и русские шашки на объёмной доске. Правила лежат в chess_rules.js и checkers_rules.js.

/* global Chess, Checkers */
import { createEngine, createKit, wait, watchTheme } from "./kit.js";
import { createCommentator } from "./chess_talk.js";
import { createChecker, createChessPiece, createMaterials } from "./pieces.js";
import { THREE, TableScene, createGrooves, ease } from "./table_scene.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { getAgent } from "../js/agents.js";

const isChess = document.body.dataset.game === "chess";
const rules = isChess ? Chess : Checkers;
const LETTERS = { k: "Кр", q: "Ф", r: "Л", b: "С", n: "К", p: "" };
const NAMES = { p: "пешка", n: "конь", b: "слон", r: "ладья", q: "ферзь", k: "король" };
const VALUES = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
const START_COUNTS = isChess
  ? { P: 8, N: 2, B: 2, R: 2, Q: 1, p: 8, n: 2, b: 2, r: 2, q: 1 }
  : { w: 12, b: 12 };
const MIN_THINKING = 450;
const SIGNS = { p: "♟", n: "♞", b: "♝", r: "♜", q: "♛", k: "♚" };

const toName = (square) => "abcdefgh"[square % 8] + (8 - Math.floor(square / 8));
const toPlace = (square) => new THREE.Vector3((square % 8) - 3.5, 0, Math.floor(square / 8) - 3.5);
const getPath = (move) => (isChess ? [move.from, move.to] : move.path);
const startsWith = (path, beginning) => beginning.every((square, index) => path[index] === square);
const sideOf = (piece) => (isChess ? (piece === piece.toUpperCase() ? "white" : "black")
  : (piece.toLowerCase() === "w" ? "white" : "black"));

function describePiece(piece) {
  if (piece === ".") return "пусто";
  if (isChess) return `${NAMES[piece.toLowerCase()]}, ${sideOf(piece) === "white" ? "белые" : "чёрные"}`;
  return `${piece === piece.toUpperCase() ? "дамка" : "шашка"}, ${sideOf(piece) === "white" ? "белая" : "чёрная"}`;
}

// Запись хода по-русски: «Кf3», «exd5», «0-0», «c3:e5».
function writeMove(before, move, after, history) {
  if (!isChess) return getPath(move).map(toName).join(move.taken.length ? ":" : "-");
  const piece = before.board[move.from].toLowerCase();
  let text;
  if (move.castle) text = move.to > move.from ? "0-0" : "0-0-0";
  else {
    const capture = before.board[move.to] !== "." || move.enPassant;
    text = LETTERS[piece] + (piece === "p" && capture ? toName(move.from)[0] : "")
      + (capture ? "x" : "") + toName(move.to) + (move.promotion ? `=${LETTERS[move.promotion]}` : "");
  }
  const result = Chess.getResult(after, history);
  if (result.over && result.winner) return `${text}#`;
  return Chess.isCheck(after) ? `${text}+` : text;
}

// ---------- Доска ----------

class Board {
  constructor(scene, agentLight) {
    this.scene = scene;
    this.group = new THREE.Group();
    scene.scene.add(this.group);
    this.materials = createMaterials();
    this.agentLight = agentLight;
    this.meshes = new Map();
    this.trays = new THREE.Group();
    this.markers = new THREE.Group();
    // Все фигуры на доске лежат здесь. При перестройке группа очищается целиком,
    // поэтому фигура, которая только что летела, не остаётся копией на старом месте.
    this.pieces = new THREE.Group();
    this.group.add(this.trays, this.markers, this.pieces);
    this.build();
    scene.onTheme((theme) => this.paint(theme));
  }

  build() {
    const grooves = createGrooves(256);
    grooves.repeat.set(0.5, 0.5);
    this.frameMaterial = new THREE.MeshPhysicalMaterial({
      color: 0x15161a, roughness: 0.4, metalness: 0.7, clearcoat: 0.5, roughnessMap: grooves,
    });
    const frame = new THREE.Mesh(new RoundedBoxGeometry(9.4, 0.46, 9.4, 4, 0.14), this.frameMaterial);
    frame.position.y = -0.26;
    frame.castShadow = true;
    frame.receiveShadow = true;
    this.group.add(frame);
    const make = (roughness, metalness) => new THREE.MeshPhysicalMaterial({
      roughness, metalness, roughnessMap: grooves, clearcoat: 0.7, clearcoatRoughness: 0.12,
    });
    this.lightMaterial = make(0.38, 0.75);
    this.darkMaterial = make(0.42, 0.5);
    const tile = new RoundedBoxGeometry(0.97, 0.06, 0.97, 2, 0.015);
    for (const isDark of [false, true]) {
      const squares = new THREE.InstancedMesh(tile, isDark ? this.darkMaterial : this.lightMaterial, 32);
      let count = 0;
      for (let square = 0; square < 64; square += 1) {
        if (((square + Math.floor(square / 8)) % 2 === 1) !== isDark) continue;
        const place = toPlace(square);
        squares.setMatrixAt(count, new THREE.Matrix4().makeTranslation(place.x, -0.03, place.z));
        count += 1;
      }
      squares.receiveShadow = true;
      squares.userData.pick = (hit) => {
        const point = hit.point;
        return { square: Math.round(point.z + 3.5) * 8 + Math.round(point.x + 3.5) };
      };
      this.scene.pickables.push(squares);
      this.group.add(squares);
    }
    // Светящаяся кромка вокруг клеток.
    this.inlayMaterial = new THREE.MeshStandardMaterial({ color: 0, emissive: 0xffffff, emissiveIntensity: 0.9 });
    for (const [x, z, width, depth] of [[0, -4.06, 8.18, 0.04], [0, 4.06, 8.18, 0.04], [-4.06, 0, 0.04, 8.18], [4.06, 0, 0.04, 8.18]]) {
      const strip = new THREE.Mesh(new THREE.BoxGeometry(width, 0.02, depth), this.inlayMaterial);
      strip.position.set(x, -0.025, z);
      this.group.add(strip);
    }
    this.group.add(this.createLabels());
  }

  // Буквы и цифры по краям доски.
  createLabels() {
    const canvas = document.createElement("canvas");
    canvas.width = 1024;
    canvas.height = 1024;
    const context = canvas.getContext("2d");
    context.fillStyle = "#fff";
    context.font = "600 30px Segoe UI";
    context.textAlign = "center";
    context.textBaseline = "middle";
    const step = 1024 / 9.4;
    for (let index = 0; index < 8; index += 1) {
      const middle = 512 + (index - 3.5) * step;
      context.fillText("abcdefgh"[index], middle, 1024 - step * 0.33);
      context.fillText("abcdefgh"[index], middle, step * 0.33);
      context.fillText(String(8 - index), step * 0.33, middle);
      context.fillText(String(8 - index), 1024 - step * 0.33, middle);
    }
    const texture = new THREE.CanvasTexture(canvas);
    texture.anisotropy = 8;
    this.labelMaterial = new THREE.MeshBasicMaterial({ map: texture, transparent: true, opacity: 0.55, depthWrite: false });
    const labels = new THREE.Mesh(new THREE.PlaneGeometry(9.4, 9.4), this.labelMaterial);
    labels.rotation.x = -Math.PI / 2;
    labels.position.y = -0.028;
    return labels;
  }

  paint(theme) {
    this.lightMaterial.color.set(theme.plate).multiplyScalar(0.62);
    this.darkMaterial.color.set(theme.armour).multiplyScalar(0.32);
    this.frameMaterial.color.set(theme.air).multiplyScalar(1.6);
    this.inlayMaterial.emissive.set(theme.light);
    this.materials.whiteGlow.emissive.set(theme.light);
    this.materials.blackGlow.emissive.set(this.agentLight);
    this.markerColors = {
      selected: new THREE.Color(theme.light), target: new THREE.Color(theme.spark),
      last: new THREE.Color(theme.light), hint: new THREE.Color(0x5ee6ff),
      check: new THREE.Color(0xff3b3b), hover: new THREE.Color(0xffffff),
    };
    this.scene.invalidate();
  }

  createPiece(piece) {
    const side = sideOf(piece);
    return isChess ? createChessPiece(piece.toLowerCase(), side, this.materials)
      : createChecker(piece === piece.toUpperCase(), side, this.materials);
  }

  // Взятые фигуры стоят у края доски со стороны того, кто их взял.
  trayPlaces(board) {
    const counts = {};
    for (const piece of board) if (piece !== ".") counts[isChess ? piece : piece.toLowerCase()] = (counts[isChess ? piece : piece.toLowerCase()] ?? 0) + 1;
    const places = [];
    const order = isChess ? ["q", "r", "b", "n", "p"] : ["w"];
    for (const side of ["white", "black"]) {
      // Белые фигуры лежат у чёрных, то есть их взял соперник белых.
      let index = 0;
      const kinds = isChess ? order.map((kind) => (side === "white" ? kind.toUpperCase() : kind))
        : [side === "white" ? "w" : "b"];
      for (const kind of kinds) {
        const missing = Math.max(0, START_COUNTS[kind] - (counts[kind] ?? 0));
        for (let copy = 0; copy < missing; copy += 1) {
          const column = index % 2;
          const row = Math.floor(index / 2);
          const sign = side === "white" ? -1 : 1;
          const gap = isChess ? 0.66 : 0.8;
          places.push({
            piece: kind, place: new THREE.Vector3(sign * (5.25 + column * 0.72), -0.03, sign * (-3.6 + row * gap)),
          });
          index += 1;
        }
      }
    }
    return places;
  }

  sync(board) {
    this.pieces.clear();
    this.meshes.clear();
    board.forEach((piece, square) => {
      if (piece === ".") return;
      const mesh = this.createPiece(piece);
      mesh.position.copy(toPlace(square));
      mesh.userData.pick = { square };
      this.meshes.set(square, mesh);
      this.pieces.add(mesh);
    });
    this.scene.pickables.splice(2);
    this.scene.pickables.push(...this.meshes.values());
    this.trays.clear();
    for (const { piece, place } of this.trayPlaces(board)) {
      const mesh = this.createPiece(piece);
      mesh.position.copy(place);
      mesh.scale.setScalar(0.8);
      this.trays.add(mesh);
    }
    this.scene.invalidate();
  }

  // marks: { selected, targets, captures, last, hint, check, hover } — номера клеток.
  mark(marks) {
    // Старые отметки освобождаем, иначе за партию они копились бы в видеокарте.
    for (const item of this.markers.children) {
      item.geometry.dispose();
      item.material.dispose();
    }
    this.markers.clear();
    if (!this.markerColors) return;
    const plane = (square, color, opacity, size = 0.94) => {
      const mesh = new THREE.Mesh(
        new THREE.PlaneGeometry(size, size),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, toneMapped: false }));
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.copy(toPlace(square)).setY(0.004);
      this.markers.add(mesh);
    };
    const ring = (square, color, inner, outer, opacity = 0.9) => {
      const mesh = new THREE.Mesh(
        new THREE.RingGeometry(inner, outer, 40),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, toneMapped: false }));
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.copy(toPlace(square)).setY(0.006);
      this.markers.add(mesh);
    };
    const colors = this.markerColors;
    for (const square of marks.last ?? []) plane(square, colors.last, 0.2);
    for (const square of marks.hint ?? []) plane(square, colors.hint, 0.45);
    if (marks.check !== undefined) plane(marks.check, colors.check, 0.55);
    if (marks.selected !== undefined) plane(marks.selected, colors.selected, 0.5);
    for (const square of marks.targets ?? []) {
      if (marks.captures?.includes(square)) ring(square, colors.target, 0.36, 0.45);
      else ring(square, colors.target, 0, 0.11, 0.85);
    }
    if (marks.hover !== undefined) ring(marks.hover, colors.hover, 0.44, 0.47, 0.6);
    this.scene.invalidate();
  }

  // Фигура летит дугой. Конь прыгает выше остальных.
  fly(mesh, to, { height = 0.45, delay = 0, seconds } = {}) {
    const from = mesh.position.clone();
    const length = from.distanceTo(to);
    const time = seconds ?? 0.3 + Math.min(length, 6) * 0.05;
    return this.scene.animate(time, (t) => {
      mesh.position.lerpVectors(from, to, t);
      mesh.position.y = from.y + (to.y - from.y) * t + Math.sin(Math.PI * t) * (height + length * 0.06);
    }, ease.inOut, delay);
  }

  // Фигура слетает с доски к краю, где лежат взятые.
  async remove(square, after) {
    const mesh = this.meshes.get(square);
    if (!mesh) return;
    this.meshes.delete(square);
    const places = this.trayPlaces(after);
    const piece = mesh.userData.piece;
    const spot = [...places].reverse().find((item) => item.piece === piece)?.place ?? mesh.position;
    await Promise.all([
      this.fly(mesh, spot, { height: 1.1, seconds: 0.55 }),
      this.scene.animate(0.55, (t) => mesh.scale.setScalar(1 - 0.2 * t)),
    ]);
  }
}

// ---------- Игра ----------

const kit = await createKit({
  id: isChess ? "chess" : "checkers",
  title: isChess ? "Шахматы" : "Русские шашки",
  rival: true,
  rules: isChess
    ? "Нажмите на фигуру, а потом на светящуюся клетку. Кольцо отмечает взятие.\nДоску можно повернуть, потянув мышью, и приблизить колесом. Двойное нажатие возвращает вид.\nПартия сохраняется: её можно продолжить и после перезапуска Джарвиса."
    : "Бить обязательно, в том числе назад. За один ход можно побить несколько шашек: нажимайте клетки по очереди.\nШашка, дошедшая до последнего ряда, становится дамкой и ходит на любое расстояние.\nДоску можно повернуть мышью, а двойное нажатие возвращает вид.",
  options: [
    {
      id: "level", title: "Сложность", value: "2",
      choices: isChess ? [["1", "Легко"], ["2", "Обычно"], ["3", "Сложно"], ["4", "Мастер"]]
        : [["1", "Легко"], ["2", "Обычно"], ["3", "Сложно"]],
    },
    { id: "color", title: "Вы играете", value: "white", choices: [["white", "Белыми"], ["black", "Чёрными"]] },
    { id: "view", title: "Вид", value: "3d", live: true, choices: [["3d", "Объём"], ["top", "Сверху"]] },
    ...(isChess ? [{
      id: "talk", title: "Комментарии соперника", value: "on", live: true,
      choices: [["on", "Включены"], ["off", "Выключены"]],
    }] : []),
  ],
  variant: (options) => options.level,
  describeVariant: (options) => `Счёт на уровне «${{ 1: "Легко", 2: "Обычно", 3: "Сложно", 4: "Мастер" }[options.level]}»`,
  actions: [{ id: "hint", title: "Подсказка" }, { id: "undo", title: "Вернуть ход" }, { id: "resign", title: "Сдаться" }],
  onAction: (id) => ({ hint: showHint, undo, resign }[id]()),
  onLive: (id, value) => { if (id === "view") turnCamera(value); },
  start: () => start(),
});

// Соперник комментирует шахматную партию, но не каждый ход.
const commentator = isChess ? createCommentator(kit.say, () => kit.options.talk !== "off") : null;
const engine = createEngine(({ state, level }) => rules.chooseMove(state, Number(level)));
const field = kit.field;
let scene = null;
let board = null;
try {
  scene = new TableScene(field, { yaw: 0, pitch: 0.78, radius: 5.5, fov: 30, target: [0, 0, 0.3] });
  board = new Board(scene, getAgent(kit.agent.id).palette.light);
  watchTheme((name) => scene.setTheme(name));
} catch (error) {
  console.warn("3D недоступно, доска будет плоской", error);
  field.classList.add("flat");
}

// Клетки-кнопки для клавиатуры. В плоском виде они и есть доска.
const cellBox = document.createElement("div");
cellBox.className = "cells";
cellBox.style.setProperty("--columns", 8);
cellBox.setAttribute("role", "grid");
cellBox.setAttribute("aria-label", "Доска");
field.append(cellBox);
const cells = [];

// История ходов и перевес.
const movesBox = document.createElement("section");
movesBox.className = "card";
movesBox.innerHTML = `<h2>${isChess ? "Ходы и перевес" : "Ходы"}</h2>`;
const balance = document.createElement("div");
balance.className = "balance";
const moveList = document.createElement("ol");
moveList.className = "moves";
movesBox.append(balance, moveList);
kit.extra.append(movesBox);

let states = [];
let records = [];
let playerWhite = true;
let level = "2";
let selected = [];
let hint = [];
let hovered;
let isBusy = false;
let gameNumber = 0;

const current = () => states[states.length - 1];
const isPlayerTurn = () => current().white === playerWhite;
const keys = () => states.map(rules.getKey);
const playerMoves = () => (isBusy || !isPlayerTurn() || rules.getResult(current(), keys()).over
  ? [] : rules.getMoves(current()));

function turnCamera(view) {
  if (!scene) return;
  const yaw = playerWhite ? 0 : Math.PI;
  scene.home.yaw = yaw;
  scene.turnTo(view === "top" ? { yaw, pitch: 1.42, zoom: 0.92 } : { yaw, pitch: 0.78, zoom: 1 });
}

function buildCells() {
  cells.length = 0;
  cellBox.replaceChildren();
  for (let index = 0; index < 64; index += 1) {
    const square = playerWhite ? index : 63 - index;
    const cell = document.createElement("button");
    cell.type = "button";
    const isDark = (square + Math.floor(square / 8)) % 2 === 1;
    cell.className = isDark ? "dark" : "light";
    cell.addEventListener("click", () => clickSquare(square));
    cell.addEventListener("focus", () => { hovered = square; drawMarks(); });
    cell.addEventListener("blur", () => { hovered = undefined; drawMarks(); });
    cells.push({ cell, square });
    cellBox.append(cell);
  }
}

cellBox.addEventListener("keydown", (event) => {
  const shift = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -8, ArrowDown: 8 }[event.key];
  const index = cells.findIndex(({ cell }) => cell === document.activeElement);
  if (!shift || index < 0) return;
  event.preventDefault();
  const isOutside = Math.abs(shift) === 1 && Math.floor((index + shift) / 8) !== Math.floor(index / 8);
  if (!isOutside) cells[index + shift]?.cell.focus();
});

function getTargets() {
  if (!selected.length) return { targets: [], captures: [] };
  const paths = playerMoves().filter((move) => getPath(move).length > selected.length
    && startsWith(getPath(move), selected));
  const targets = paths.map((move) => getPath(move)[selected.length]);
  const captures = paths.filter((move) => (isChess
    ? current().board[move.to] !== "." || move.enPassant : move.taken.length)).map((move) => getPath(move)[selected.length]);
  return { targets, captures };
}

function drawMarks() {
  const { targets, captures } = getTargets();
  const state = current();
  const last = records.length ? records[records.length - 1].path : [];
  let check;
  if (isChess && Chess.isCheck(state)) check = state.board.indexOf(state.white ? "K" : "k");
  board?.mark({
    selected: selected[selected.length - 1], targets, captures, last, hint, check, hover: hovered,
  });
  for (const { cell, square } of cells) {
    const piece = state.board[square];
    const note = targets.includes(square) ? ", сюда можно пойти" : "";
    cell.setAttribute("aria-label", `${toName(square)}, ${describePiece(piece)}${note}`);
    if (field.classList.contains("flat")) {
      cell.textContent = piece === "." ? "" : isChess ? `${SIGNS[piece.toLowerCase()]}︎` : (piece === piece.toUpperCase() ? "◉" : "●");
      cell.classList.toggle("white", piece !== "." && sideOf(piece) === "white");
      cell.classList.toggle("black", piece !== "." && sideOf(piece) === "black");
      cell.classList.toggle("marked", selected.includes(square) || targets.includes(square) || last.includes(square));
    }
  }
}

function showMoves() {
  moveList.replaceChildren();
  if (!records.length) {
    const empty = document.createElement("p");
    empty.className = "moves-empty";
    empty.style.gridColumn = "1 / -1";
    empty.textContent = playerWhite ? "Ваш первый ход." : "Первым ходит Джарвис.";
    moveList.append(empty);
  }
  for (let index = 0; index < records.length; index += 2) {
    const row = document.createElement("li");
    const number = document.createElement("span");
    number.textContent = `${index / 2 + 1}.`;
    row.append(number);
    for (const record of records.slice(index, index + 2)) {
      const item = document.createElement("span");
      item.textContent = record.text;
      if (record === records[records.length - 1]) item.className = "last";
      row.append(item);
    }
    moveList.append(row);
  }
  moveList.scrollTop = moveList.scrollHeight;
  // Перевес: разница в стоимости фигур или в числе шашек.
  const state = current();
  let mine = 0;
  let theirs = 0;
  for (const piece of state.board) {
    if (piece === ".") continue;
    const value = isChess ? VALUES[piece.toLowerCase()] : (piece === piece.toUpperCase() ? 3 : 1);
    if ((sideOf(piece) === "white") === playerWhite) mine += value;
    else theirs += value;
  }
  const difference = mine - theirs;
  const share = Math.max(5, Math.min(95, 50 + difference * 4));
  balance.innerHTML = `<span>${difference === 0 ? "Поровну" : difference > 0 ? `+${difference} у вас` : `+${-difference} у соперника`}</span><span class="balance-bar"><i style="right:${100 - share}%"></i></span>`;
}

function showStatus() {
  const result = rules.getResult(current(), keys());
  if (result.over) kit.setStatus(result.text);
  else if (isPlayerTurn()) kit.setStatus(result.text ? `${result.text}! Ваш ход` : "Ваш ход");
  else kit.setStatus("Думает…");
  kit.buttons.undo.disabled = isBusy || !records.some((record) => record.white === playerWhite);
  kit.buttons.hint.disabled = isBusy || !isPlayerTurn() || result.over;
  kit.buttons.resign.disabled = isBusy || result.over || records.length < 2;
}

function refresh() {
  showStatus();
  showMoves();
  drawMarks();
}

function keep() {
  kit.keep({
    color: playerWhite ? "white" : "black", level,
    moves: records.map((record) => (isChess ? { from: record.move.from, to: record.move.to, promotion: record.move.promotion } : record.path)),
  });
}

async function animate(before, move, after) {
  if (!board) return;
  const path = getPath(move);
  const mover = board.meshes.get(path[0]);
  if (!mover) {
    board.sync(after.board);
    return;
  }
  board.meshes.delete(path[0]);
  kit.sounds.play("lift");
  let victims = [];
  if (isChess) {
    const victim = move.enPassant ? move.to + (before.white ? 8 : -8) : before.board[move.to] !== "." ? move.to : -1;
    if (victim >= 0) victims = [victim];
  } else {
    victims = move.taken;
  }
  for (const square of victims) {
    const mesh = board.meshes.get(square);
    if (mesh) mesh.userData.piece = isChess ? before.board[square] : before.board[square].toLowerCase();
  }
  const flights = [];
  if (isChess && move.castle) {
    const [rookFrom, rookTo] = move.to > move.from ? [move.to + 1, move.to - 1] : [move.to - 2, move.to + 1];
    const rook = board.meshes.get(rookFrom);
    if (rook) flights.push(board.fly(rook, toPlace(rookTo), { height: 0.6, delay: 0.12 }));
  }
  const knight = isChess && before.board[move.from].toLowerCase() === "n";
  for (let step = 1; step < path.length; step += 1) {
    const hop = board.fly(mover, toPlace(path[step]), { height: knight ? 0.9 : 0.42 });
    // Шашка, которую перепрыгнули, слетает с доски уже в полёте.
    if (isChess && step === 1 && victims.length) flights.push(wait(160).then(() => board.remove(victims[0], after.board)));
    await hop;
    kit.sounds.play(victims.length ? "capture" : "place", 0.8 + step * 0.1);
  }
  if (!isChess) {
    victims.forEach((square, index) => flights.push(wait(index * 110).then(() => board.remove(square, after.board))));
  }
  await Promise.all(flights);
  board.sync(after.board);
}

async function play(move) {
  isBusy = true;
  selected = [];
  hint = [];
  const before = current();
  const after = rules.apply(before, move);
  const wasPlayer = before.white === playerWhite;
  states.push(after);
  records.push({
    move, path: getPath(move), white: before.white, text: writeMove(before, move, after, keys()),
  });
  drawMarks();
  const number = gameNumber;
  await animate(before, move, after);
  if (number !== gameNumber) return;
  isBusy = false;
  kit.begin();
  keep();
  if (commentator) {
    commentator.afterMove({ before, move, after, wasPlayer, playerWhite, records });
  } else {
    react(before, move, after, wasPlayer);
  }
  if (isChess && Chess.isCheck(after) && !wasPlayer) kit.sounds.play("check");
  refresh();
  finishIfOver();
  if (!rules.getResult(current(), keys()).over && !isPlayerTurn()) jarvisTurn();
}

// Соперник иногда комментирует ход.
function react(before, move, after, wasPlayer) {
  const taken = isChess ? (before.board[move.to] !== "." ? VALUES[before.board[move.to].toLowerCase()] : 0)
    : move.taken.length;
  if (wasPlayer && taken >= (isChess ? 3 : 2)) kit.say("yourGood");
  else if (!wasPlayer && taken >= (isChess ? 3 : 2) && Math.random() < 0.6) kit.say("myGood");
}

function finishIfOver() {
  const result = rules.getResult(current(), keys());
  if (!result.over) return;
  const outcome = !result.winner ? "draw" : (result.winner === "white") === playerWhite ? "win" : "loss";
  kit.finish({ outcome, text: `${result.text}. Ходов: ${Math.ceil(records.length / 2)}.` });
}

async function jarvisTurn() {
  const number = gameNumber;
  isBusy = true;
  showStatus();
  kit.setThinking(true);
  const started = performance.now();
  const thinking = setTimeout(() => commentator?.longThink(), 1600);
  const move = await engine({ engine: isChess ? "chess" : "checkers", state: current(), level: Number(level) });
  clearTimeout(thinking);
  await wait(Math.max(0, MIN_THINKING - (performance.now() - started)));
  if (number !== gameNumber) return;
  kit.setThinking(false);
  await play(move);
}

function choosePromotion(options) {
  const box = document.createElement("div");
  box.className = "result";
  const card = document.createElement("div");
  card.className = "result-card";
  card.innerHTML = "<strong>Во что превратить пешку?</strong>";
  const row = document.createElement("div");
  row.className = "result-actions";
  for (const move of options) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = { q: "Ферзь", r: "Ладья", b: "Слон", n: "Конь" }[move.promotion];
    if (move.promotion === "q") button.className = "main";
    button.addEventListener("click", () => {
      box.remove();
      play(move);
    });
    row.append(button);
  }
  card.append(row);
  box.append(card);
  field.append(box);
  row.querySelector(".main").focus();
}

function clickSquare(square) {
  const moves = playerMoves();
  if (!moves.length) return;
  const path = [...selected, square];
  const matching = moves.filter((move) => startsWith(getPath(move), path));
  if (selected.length && matching.length) {
    selected = path;
    const finished = matching.filter((move) => getPath(move).length === path.length);
    if (isChess && finished.length > 1) choosePromotion(finished);
    else if (finished.length) play(finished[0]);
    else {
      kit.sounds.play("open", 1);
      drawMarks();
    }
    return;
  }
  if (!isChess && selected.length > 1) {
    kit.setStatus("Продолжайте бить: взятие не закончено");
    kit.sounds.play("error");
    return;
  }
  const canMove = moves.some((move) => getPath(move)[0] === square);
  if (!canMove && current().board[square] !== "." && sideOf(current().board[square]) === (playerWhite ? "white" : "black")) {
    kit.setStatus(!isChess && moves[0].taken.length ? "Нужно бить другой шашкой" : "Этой фигуре некуда пойти");
    kit.sounds.play("error");
  }
  selected = canMove && selected[0] !== square ? [square] : [];
  if (selected.length) kit.sounds.play("open", 0);
  drawMarks();
}

async function showHint() {
  if (!isPlayerTurn() || isBusy) return;
  const number = gameNumber;
  kit.buttons.hint.disabled = true;
  kit.setStatus("Ищу хороший ход…");
  const move = await engine({ engine: isChess ? "chess" : "checkers", state: current(), level: 3 });
  if (number !== gameNumber || !move) return;
  hint = getPath(move);
  selected = [];
  kit.say("hint");
  refresh();
}

function undo() {
  if (isBusy) return;
  let count = states.length - 1;
  while (count > 0 && states[count - 1].white !== playerWhite) count -= 1;
  if (count === 0) return;
  states = states.slice(0, count);
  records = records.slice(0, count - 1);
  selected = [];
  hint = [];
  board?.sync(current().board);
  keep();
  refresh();
  commentator?.undo();
}

function resign() {
  if (isBusy || records.length < 2) return;
  gameNumber += 1;
  kit.finish({ outcome: "loss", title: "Вы сдались", text: "Партия засчитана как поражение." });
  isBusy = false;
  refresh();
  kit.buttons.resign.disabled = true;
}

function replay(moves) {
  for (const saved of moves) {
    const legal = rules.getMoves(current());
    const move = isChess
      ? legal.find((item) => item.from === saved.from && item.to === saved.to && item.promotion === saved.promotion)
      : legal.find((item) => JSON.stringify(item.path) === JSON.stringify(saved));
    if (!move) return;
    const before = current();
    const after = rules.apply(before, move);
    states.push(after);
    records.push({ move, path: getPath(move), white: before.white, text: writeMove(before, move, after, keys()) });
  }
}

function start() {
  gameNumber += 1;
  isBusy = false;
  const saved = kit.saved;
  const options = kit.options;
  playerWhite = (saved?.color ?? options.color) === "white";
  level = String(saved?.level ?? options.level);
  states = [isChess ? Chess.parse() : Checkers.create()];
  records = [];
  selected = [];
  hint = [];
  commentator?.start();
  if (Array.isArray(saved?.moves)) {
    replay(saved.moves);
    kit.begin();
    kit.say("Продолжим партию.");
  } else {
    kit.say("start");
  }
  buildCells();
  board?.sync(current().board);
  turnCamera(options.view);
  kit.setThinking(false);
  refresh();
  if (!isPlayerTurn() && !rules.getResult(current(), keys()).over) jarvisTurn();
}

if (scene) {
  scene.isClickable = (hit) => playerMoves().some((move) => startsWith(getPath(move), [...selected, hit.square])
    || getPath(move)[0] === hit.square);
  scene.onPick = (hit) => clickSquare(hit.square);
  scene.onHover = (hit) => {
    hovered = hit && scene.isClickable(hit) ? hit.square : undefined;
    drawMarks();
  };
}
start();
