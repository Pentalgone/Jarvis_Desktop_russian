// «Найди пары»: карточки с роботами-агентами. Можно играть одному на время или против соперника,
// который запоминает открытые карточки тем лучше, чем выше сложность.

import { createKit, formatTime, wait } from "./kit.js";
import { AGENTS } from "../js/agents.js";

// Все роботы из зала агентов. «Тишина» — не робот, у неё нет портрета.
const ROBOTS = Object.keys(AGENTS).filter((id) => id !== "none");
// Сколько карточек в группе, сколько групп и сколько столбцов.
const SIZES = {
  small: { group: 2, kinds: 6, columns: 4 },
  large: { group: 2, kinds: 7, columns: 7 },
  triples: { group: 3, kinds: 7, columns: 7 },
};
const MEMORY = { 1: 0.3, 2: 0.62, 3: 0.93 };
const SHOW_MILLISECONDS = 900;

const colorOf = (id) => [16, 8, 0].map((shift) => (AGENTS[id].palette.armour >> shift) & 255).join(" ");

const kit = await createKit({
  id: "memory",
  title: "Найди пары",
  rival: true,
  rules: "Открывайте по две карточки. Одинаковые роботы остаются открытыми.\nВ режиме «Тройки» нужно найти трёх одинаковых подряд.\nПротив соперника: нашли пару — ходите ещё раз. Соперник запоминает карточки, и на сложном уровне почти ничего не забывает.",
  options: [
    { id: "mode", title: "Режим", value: "solo", choices: [["solo", "Один на время"], ["versus", "Против соперника"]] },
    { id: "size", title: "Карточки", value: "small", choices: [["small", "12"], ["large", "14"], ["triples", "Тройки, 21"]] },
    { id: "level", title: "Память соперника", value: "2", choices: [["1", "Слабая"], ["2", "Хорошая"], ["3", "Отличная"]] },
  ],
  variant: (options) => (options.mode === "solo" ? `solo-${options.size}` : `versus-${options.size}-${options.level}`),
  describeVariant: (options) => (options.mode === "solo" ? "Ваши рекорды на этом поле" : "Счёт против соперника на этом поле"),
  isSolo: (options) => options.mode === "solo",
  best: { title: "Лучшее время", format: formatTime, lower: true },
  start: () => start(),
});

const grid = document.createElement("div");
grid.className = "pairs";
grid.setAttribute("role", "grid");
grid.setAttribute("aria-label", "Карточки");
kit.field.append(grid);

const counter = document.createElement("section");
counter.className = "card readout";
kit.extra.append(counter);

let cards = [];
let opened = [];
let found = 0;
let attempts = 0;
let startedAt = 0;
let timer = 0;
let turn = "player";
let points = { player: 0, jarvis: 0 };
let memory = new Map();
let size = SIZES.small;
let isVersus = false;
let gameNumber = 0;
// Пока карточки показываются, новые открывать нельзя.
let isWaiting = false;

function shuffle(items) {
  const result = [...items];
  for (let index = result.length - 1; index > 0; index -= 1) {
    const other = Math.floor(Math.random() * (index + 1));
    [result[index], result[other]] = [result[other], result[index]];
  }
  return result;
}

function showCounter() {
  const seconds = startedAt ? (performance.now() - startedAt) / 1000 : 0;
  const cells = isVersus
    ? [["Ваши пары", points.player], ["У соперника", points.jarvis], ["Осталось", size.kinds - found]]
    : [["Время", formatTime(seconds)], ["Попытки", attempts], ["Найдено", `${found} из ${size.kinds}`]];
  counter.innerHTML = cells.map(([name, value]) => `<div class="number"><b>${value}</b><small>${name}</small></div>`).join("");
}

// Подбирает размер карточек, чтобы поле поместилось целиком.
function fit() {
  const rows = Math.ceil(cards.length / size.columns);
  const box = kit.field.getBoundingClientRect();
  const gap = Math.max(6, Math.min(14, box.width / 70));
  const width = Math.min((box.width - 40 - gap * (size.columns - 1)) / size.columns,
    ((box.height - 40 - gap * (rows - 1)) / rows) * 0.76);
  grid.style.setProperty("--card", `${Math.max(40, Math.floor(width))}px`);
  grid.style.setProperty("--gap", `${gap}px`);
  grid.style.setProperty("--columns", size.columns);
}
new ResizeObserver(fit).observe(kit.field);

function createCard(robot, index) {
  const card = document.createElement("button");
  card.type = "button";
  card.className = "pair";
  card.style.setProperty("--agent", colorOf(robot));
  card.style.setProperty("--delay", `${index * 28}ms`);
  card.setAttribute("aria-label", `Карточка ${index + 1}, закрыта`);
  card.innerHTML = `<span class="pair-inner"><span class="pair-back"><img src="../images/icon.png" alt=""></span>`
    + `<span class="pair-face"><img src="../images/agents/${robot}.webp" alt=""><b>${AGENTS[robot].name}</b></span></span>`;
  card.addEventListener("click", () => {
    if (turn === "player") flip(index);
  });
  return card;
}

function remember(index) {
  if (Math.random() < MEMORY[kit.options.level]) memory.set(index, cards[index].robot);
}

async function flip(index) {
  const card = cards[index];
  if (isWaiting || card.isOpen || card.isFound || opened.length >= size.group) return false;
  if (!startedAt) {
    startedAt = performance.now();
    kit.begin();
  }
  card.isOpen = true;
  card.element.classList.add("open");
  card.element.setAttribute("aria-label", `Карточка ${index + 1}: ${AGENTS[card.robot].name}`);
  kit.sounds.play("flip");
  opened.push(index);
  remember(index);
  const robots = new Set(opened.map((item) => cards[item].robot));
  if (robots.size > 1) {
    await missed();
    return false;
  }
  if (opened.length === size.group) await matched();
  showCounter();
  return true;
}

async function matched() {
  const number = gameNumber;
  attempts += 1;
  found += 1;
  points[turn] += 1;
  isWaiting = true;
  await wait(250);
  isWaiting = false;
  if (number !== gameNumber) return;
  for (const item of opened) {
    cards[item].isFound = true;
    cards[item].element.classList.add("found", turn === "jarvis" ? "theirs" : "mine");
    cards[item].element.disabled = true;
    memory.delete(item);
  }
  opened = [];
  kit.sounds.play("good");
  if (found === size.kinds) finish();
}

async function missed() {
  const number = gameNumber;
  attempts += 1;
  showCounter();
  isWaiting = true;
  await wait(SHOW_MILLISECONDS);
  isWaiting = false;
  if (number !== gameNumber) return;
  for (const item of opened) {
    cards[item].isOpen = false;
    cards[item].element.classList.remove("open");
    cards[item].element.setAttribute("aria-label", `Карточка ${item + 1}, закрыта`);
  }
  opened = [];
  if (isVersus) {
    turn = turn === "player" ? "jarvis" : "player";
    showTurn();
    if (turn === "jarvis") jarvisTurn();
  }
}

function showTurn() {
  kit.setThinking(turn === "jarvis");
  kit.setStatus(turn === "jarvis" ? "Ходит соперник…" : isVersus ? "Ваш ход" : "Найдите все пары");
  grid.classList.toggle("waiting", turn === "jarvis");
}

// Соперник открывает то, что помнит, а остальное наугад.
function chooseCard() {
  const closed = cards.map((card, index) => index).filter((index) => !cards[index].isOpen && !cards[index].isFound);
  if (opened.length) {
    const robot = cards[opened[0]].robot;
    const known = [...memory].find(([index, value]) => value === robot && !opened.includes(index));
    if (known) return known[0];
  } else {
    const groups = new Map();
    for (const [index, robot] of memory) groups.set(robot, [...(groups.get(robot) ?? []), index]);
    const ready = [...groups.values()].find((items) => items.length >= size.group);
    if (ready) return ready[0];
    const partial = [...groups.values()].find((items) => items.length >= size.group - 1);
    if (partial && size.group === 2 && Math.random() < 0.5) return partial[0];
  }
  const unknown = closed.filter((index) => !memory.has(index));
  const choices = unknown.length ? unknown : closed;
  return choices[Math.floor(Math.random() * choices.length)];
}

async function jarvisTurn() {
  const number = gameNumber;
  while (turn === "jarvis" && found < size.kinds) {
    await wait(650);
    if (number !== gameNumber) return;
    const isGood = await flip(chooseCard());
    if (number !== gameNumber) return;
    if (!isGood && turn !== "jarvis") return;
    if (opened.length === 0 && isGood && Math.random() < 0.4) kit.say("myGood");
  }
}

function finish() {
  clearInterval(timer);
  const seconds = Math.round((performance.now() - startedAt) / 1000);
  showCounter();
  if (!isVersus) {
    kit.finish({ outcome: "win", text: `Время ${formatTime(seconds)}, попыток: ${attempts}.`, value: seconds });
    return;
  }
  const outcome = points.player > points.jarvis ? "win" : points.player < points.jarvis ? "loss" : "draw";
  kit.finish({ outcome, text: `Ваших пар: ${points.player}, у соперника: ${points.jarvis}.` });
}

function start() {
  gameNumber += 1;
  clearInterval(timer);
  const options = kit.options;
  size = SIZES[options.size];
  isVersus = options.mode === "versus";
  const robots = shuffle(ROBOTS).slice(0, size.kinds);
  const deck = shuffle(robots.flatMap((robot) => Array(size.group).fill(robot)));
  cards = deck.map((robot, index) => ({ robot, element: createCard(robot, index) }));
  grid.replaceChildren(...cards.map((card) => card.element));
  opened = [];
  isWaiting = false;
  found = 0;
  attempts = 0;
  startedAt = 0;
  points = { player: 0, jarvis: 0 };
  memory = new Map();
  turn = "player";
  fit();
  showCounter();
  showTurn();
  kit.say(isVersus ? "start" : "Запоминайте, где кто стоит.");
  timer = setInterval(() => { if (startedAt && !isVersus) showCounter(); }, 500);
}

start();
