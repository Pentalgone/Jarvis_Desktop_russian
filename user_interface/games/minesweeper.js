// «Сапёр». Первое нажатие всегда безопасно, мины расставляются после него.

import { createKit, formatTime } from "./kit.js";

const LEVELS = {
  1: { columns: 9, rows: 9, mines: 10, title: "Новичок" },
  2: { columns: 12, rows: 12, mines: 24, title: "Любитель" },
  3: { columns: 16, rows: 16, mines: 40, title: "Профи" },
};
const LONG_PRESS = 420;

const kit = await createKit({
  id: "minesweeper",
  title: "Сапёр",
  rival: false,
  rules: "Откройте все клетки без мин. Число показывает, сколько мин вокруг клетки.\nПравая кнопка мыши или долгое нажатие ставит флажок. Нажатие на открытое число, вокруг которого уже стоят все флажки, открывает остальных соседей. С клавиатуры флажок ставит клавиша F.\nСканер показывает одну безопасную клетку, но партия со сканером не идёт в рекорды.",
  options: [{
    id: "level", title: "Поле", value: "1",
    choices: Object.entries(LEVELS).map(([id, level]) => [id, `${level.title}, ${level.columns}×${level.rows}`]),
  }],
  variant: (options) => options.level,
  describeVariant: (options) => `Рекорды на поле «${LEVELS[options.level].title}»`,
  best: { title: "Лучшее время", format: formatTime, lower: true },
  actions: [{ id: "flag", title: "Флажки" }, { id: "scan", title: "Сканер" }],
  onAction: (id) => (id === "flag" ? toggleFlagMode() : scan()),
  start: () => start(),
  resultDelay: 1100,
});

const grid = document.createElement("div");
grid.className = "mines";
grid.setAttribute("role", "grid");
grid.setAttribute("aria-label", "Минное поле");
kit.field.append(grid);
const readout = document.createElement("section");
readout.className = "card readout";
kit.extra.append(readout);

let level = LEVELS[1];
let tiles = [];
let bombs = null;
let opened = new Set();
let flags = new Set();
let isOver = false;
let isFlagMode = false;
let usedScanner = false;
let startedAt = 0;
let timer = 0;

const nameOf = (index) => `Строка ${Math.floor(index / level.columns) + 1}, столбец ${(index % level.columns) + 1}`;

function getNeighbors(index) {
  const x = index % level.columns;
  const y = Math.floor(index / level.columns);
  const result = [];
  for (let dy = -1; dy <= 1; dy += 1) {
    for (let dx = -1; dx <= 1; dx += 1) {
      const nx = x + dx;
      const ny = y + dy;
      if ((dx || dy) && nx >= 0 && nx < level.columns && ny >= 0 && ny < level.rows) result.push(ny * level.columns + nx);
    }
  }
  return result;
}

const countNear = (index) => getNeighbors(index).filter((item) => bombs.has(item)).length;

function showReadout() {
  const seconds = startedAt ? (performance.now() - startedAt) / 1000 : 0;
  const cells = [["Мин осталось", level.mines - flags.size], ["Время", formatTime(seconds)],
    ["Открыто", `${Math.round((opened.size / (tiles.length - level.mines)) * 100)}%`]];
  readout.innerHTML = cells.map(([name, value]) => `<div class="number"><b>${value}</b><small>${name}</small></div>`).join("");
}

function fit() {
  const box = kit.field.getBoundingClientRect();
  // Отступы поля, рамка и промежутки между клетками.
  const spare = 40 + level.columns * 2;
  const size = Math.floor(Math.min((box.width - spare) / level.columns, (box.height - spare) / level.rows));
  grid.style.setProperty("--tile", `${Math.max(18, Math.min(size, 58))}px`);
  grid.style.setProperty("--columns", level.columns);
}
new ResizeObserver(fit).observe(kit.field);

function placeBombs(safe) {
  const near = new Set([safe, ...getNeighbors(safe)]);
  const places = tiles.map((_, index) => index).filter((index) => !near.has(index));
  for (let index = places.length - 1; index > 0; index -= 1) {
    const other = Math.floor(Math.random() * (index + 1));
    [places[index], places[other]] = [places[other], places[index]];
  }
  bombs = new Set(places.slice(0, level.mines));
}

// Открывает клетку и пустую область вокруг неё волной от места нажатия.
function open(start) {
  const queue = [start];
  const origin = { x: start % level.columns, y: Math.floor(start / level.columns) };
  let count = 0;
  while (queue.length) {
    const index = queue.shift();
    if (opened.has(index) || flags.has(index)) continue;
    opened.add(index);
    count += 1;
    const number = countNear(index);
    const tile = tiles[index];
    const distance = Math.hypot(index % level.columns - origin.x, Math.floor(index / level.columns) - origin.y);
    tile.style.setProperty("--delay", `${Math.min(distance * 26, 500)}ms`);
    tile.classList.add("open");
    tile.dataset.number = number || "";
    tile.textContent = number || "";
    tile.setAttribute("aria-label", `${nameOf(index)}, мин рядом: ${number}`);
    if (number === 0) queue.push(...getNeighbors(index));
  }
  if (count) kit.sounds.play("open", Math.min(3, count / 6));
}

function toggleFlag(index) {
  if (isOver || opened.has(index)) return;
  const isSet = !flags.delete(index);
  if (isSet) flags.add(index);
  tiles[index].classList.toggle("flag", isSet);
  tiles[index].setAttribute("aria-label", `${nameOf(index)}, ${isSet ? "флажок" : "закрыта"}`);
  kit.sounds.play(isSet ? "flag" : "tick");
  showReadout();
}

function lose(index) {
  isOver = true;
  clearInterval(timer);
  tiles[index].classList.add("boom");
  kit.field.classList.add("shake");
  setTimeout(() => kit.field.classList.remove("shake"), 600);
  kit.sounds.play("boom");
  // Остальные мины проявляются одна за другой, ошибочные флажки зачёркиваются.
  [...bombs].filter((item) => item !== index).forEach((item, order) => {
    setTimeout(() => tiles[item].classList.add("mine"), 80 + order * 25);
  });
  for (const flag of flags) if (!bombs.has(flag)) tiles[flag].classList.add("wrong");
  kit.finish({ outcome: "loss", title: "Мина", text: `Открыто ${Math.round((opened.size / (tiles.length - level.mines)) * 100)}% поля. Попробуйте ещё.` });
}

function win() {
  isOver = true;
  clearInterval(timer);
  const seconds = Math.round((performance.now() - startedAt) / 1000);
  for (const item of bombs) tiles[item].classList.add("flag", "cleared");
  flags = new Set(bombs);
  showReadout();
  kit.finish({
    outcome: "win", text: `Все мины найдены за ${formatTime(seconds)}${usedScanner ? ". Со сканером рекорд не считается" : ""}.`,
    value: seconds, isRecordAllowed: !usedScanner,
  });
}

function press(index) {
  if (isOver) return;
  if (isFlagMode && !opened.has(index)) {
    toggleFlag(index);
    return;
  }
  if (flags.has(index)) return;
  if (!bombs) {
    placeBombs(index);
    startedAt = performance.now();
    kit.begin();
    timer = setInterval(showReadout, 500);
  }
  // Нажатие на число открывает соседей, если флажков вокруг столько же, сколько мин.
  if (opened.has(index)) {
    const near = getNeighbors(index);
    if (near.filter((item) => flags.has(item)).length !== countNear(index)) return;
    const hidden = near.filter((item) => !opened.has(item) && !flags.has(item));
    const mine = hidden.find((item) => bombs.has(item));
    if (mine !== undefined) {
      lose(mine);
      return;
    }
    hidden.forEach(open);
  } else if (bombs.has(index)) {
    lose(index);
    return;
  } else {
    open(index);
  }
  showReadout();
  if (opened.size === tiles.length - level.mines) win();
}

function toggleFlagMode() {
  isFlagMode = !isFlagMode;
  kit.buttons.flag.setAttribute("aria-pressed", String(isFlagMode));
  grid.classList.toggle("flagging", isFlagMode);
}

// Сканер подсвечивает безопасную клетку рядом с уже открытыми.
function scan() {
  if (isOver) return;
  if (!bombs) {
    kit.setStatus("Сначала откройте любую клетку.");
    return;
  }
  const closed = tiles.map((_, index) => index).filter((index) => !opened.has(index) && !bombs.has(index) && !flags.has(index));
  const border = closed.filter((index) => getNeighbors(index).some((item) => opened.has(item)));
  const choices = border.length ? border : closed;
  if (!choices.length) return;
  const index = choices[Math.floor(Math.random() * choices.length)];
  usedScanner = true;
  tiles[index].classList.add("scanned");
  tiles[index].focus();
  kit.setStatus(`Безопасно: ${nameOf(index).toLowerCase()}.`);
  kit.sounds.play("good");
}

function createTile(index) {
  const tile = document.createElement("button");
  tile.type = "button";
  tile.className = "tile";
  tile.setAttribute("aria-label", `${nameOf(index)}, закрыта`);
  let pressTimer = 0;
  let wasLong = false;
  tile.addEventListener("click", () => {
    if (wasLong) {
      wasLong = false;
      return;
    }
    press(index);
  });
  tile.addEventListener("contextmenu", (event) => {
    event.preventDefault();
    toggleFlag(index);
  });
  tile.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "touch") return;
    pressTimer = setTimeout(() => {
      wasLong = true;
      toggleFlag(index);
    }, LONG_PRESS);
  });
  for (const name of ["pointerup", "pointerleave", "pointercancel"]) {
    tile.addEventListener(name, () => clearTimeout(pressTimer));
  }
  tile.addEventListener("keydown", (event) => {
    if (event.key === "f" || event.key === "а" || event.key === "F") {
      event.preventDefault();
      toggleFlag(index);
      return;
    }
    const shift = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -level.columns, ArrowDown: level.columns }[event.key];
    if (!shift) return;
    event.preventDefault();
    const isOutside = Math.abs(shift) === 1 && Math.floor((index + shift) / level.columns) !== Math.floor(index / level.columns);
    if (!isOutside) tiles[index + shift]?.focus();
  });
  return tile;
}

function start() {
  clearInterval(timer);
  level = LEVELS[kit.options.level];
  tiles = Array.from({ length: level.columns * level.rows }, (_, index) => createTile(index));
  grid.replaceChildren(...tiles);
  bombs = null;
  opened = new Set();
  flags = new Set();
  isOver = false;
  usedScanner = false;
  startedAt = 0;
  if (isFlagMode) toggleFlagMode();
  fit();
  showReadout();
  kit.setStatus("Первое нажатие всегда безопасно");
}

start();
