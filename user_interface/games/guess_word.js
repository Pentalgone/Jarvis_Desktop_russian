// «Угадай слово». Вокруг портрета агента — щиты: каждая ошибка гасит один.

import { createKit } from "./kit.js";
import { LENGTHS, TOPICS } from "./words.js";

const SHIELDS = 7;
const ROWS = ["ЙЦУКЕНГШЩЗХЪ", "ФЫВАПРОЛДЖЭ", "ЯЧСМИТЬБЮ"];
const SVG = "http://www.w3.org/2000/svg";

const kit = await createKit({
  id: "guess_word",
  title: "Угадай слово",
  rival: false,
  rules: "Называйте буквы: мышью или с клавиатуры. Тема слова написана над ним.\nЗа каждую ошибку гаснет один из семи щитов. Подсказка открывает букву, но тоже стоит щит.\nСерия — сколько слов подряд вы угадали.",
  options: [
    { id: "level", title: "Длина слова", value: "2", choices: [["1", "Короткие"], ["2", "Средние"], ["3", "Длинные"]] },
    {
      id: "topic", title: "Тема", value: "any",
      choices: [["any", "Любая"], ...Object.entries(TOPICS).map(([id, topic]) => [id, topic.title])],
    },
  ],
  variant: (options) => options.level,
  describeVariant: () => "Ваш счёт на этой длине слов",
  best: { title: "Меньше всего ошибок", format: (value) => String(value), lower: true },
  actions: [{ id: "hint", title: "Открыть букву" }],

  onAction: () => openLetter(),
  start: () => start(),
  resultDelay: 900,
});

// Тем много, поэтому их переключатели идут в две колонки.
kit.field.ownerDocument.querySelector('fieldset:has(input[name="topic"])')?.classList.add("wrap");

// Поле: тема, портрет со щитами, слово и клавиатура.
const board = document.createElement("div");
board.className = "word-game";
const topicLabel = document.createElement("p");
topicLabel.className = "topic";
const shield = document.createElementNS(SVG, "svg");
shield.setAttribute("viewBox", "0 0 200 200");
shield.classList.add("shields");
shield.setAttribute("aria-hidden", "true");
const portraitBox = document.createElement("div");
portraitBox.className = "shield-box";
const portrait = document.createElement("img");
portrait.src = `../images/agents/${encodeURIComponent(kit.agent.id)}.webp`;
portrait.alt = "";
portraitBox.append(portrait, shield);
const wordBox = document.createElement("div");
wordBox.className = "word";
wordBox.setAttribute("aria-live", "polite");
const keyboard = document.createElement("div");
keyboard.className = "keyboard";
keyboard.setAttribute("role", "group");
keyboard.setAttribute("aria-label", "Буквы");
board.append(topicLabel, portraitBox, wordBox, keyboard);
kit.field.append(board);

const arcs = Array.from({ length: SHIELDS }, (_, index) => {
  const gap = 0.07;
  const from = (index / SHIELDS) * Math.PI * 2 - Math.PI / 2 + gap;
  const to = ((index + 1) / SHIELDS) * Math.PI * 2 - Math.PI / 2 - gap;
  const point = (angle, radius) => `${100 + radius * Math.cos(angle)} ${100 + radius * Math.sin(angle)}`;
  const path = document.createElementNS(SVG, "path");
  path.setAttribute("d", `M${point(from, 92)}A92 92 0 0 1 ${point(to, 92)}L${point(to, 80)}A80 80 0 0 0 ${point(from, 80)}Z`);
  shield.append(path);
  return path;
});

const keys = new Map();
for (const row of ROWS) {
  const line = document.createElement("div");
  for (const letter of row) {
    const key = document.createElement("button");
    key.type = "button";
    key.className = "key";
    key.textContent = letter;
    key.addEventListener("click", () => guess(letter));
    keys.set(letter, key);
    line.append(key);
  }
  keyboard.append(line);
}

let word = "";
let topic = "";
let guessed = new Set();
let mistakes = 0;
let isOver = true;
let recent = [];

function pickWord() {
  const [shortest, longest] = LENGTHS[kit.options.level];
  const topics = kit.options.topic === "any" ? Object.keys(TOPICS) : [kit.options.topic];
  const pool = topics.flatMap((id) => TOPICS[id].words.filter((item) => item.length >= shortest
    && item.length <= longest && !recent.includes(item)).map((item) => [id, item]));
  // Если в теме не осталось подходящих слов, берём любые слова темы.
  const fallback = topics.flatMap((id) => TOPICS[id].words.map((item) => [id, item]));
  const list = pool.length ? pool : fallback;
  const [id, chosen] = list[Math.floor(Math.random() * list.length)];
  recent = [chosen, ...recent].slice(0, 40);
  return [TOPICS[id].title, chosen];
}

function drawWord(reveal = false) {
  wordBox.replaceChildren(...[...word].map((letter) => {
    const cell = document.createElement("span");
    const isOpen = guessed.has(letter);
    cell.className = isOpen ? "letter open" : reveal ? "letter missed" : "letter";
    cell.textContent = isOpen || reveal ? letter : "";
    return cell;
  }));
  wordBox.setAttribute("aria-label", [...word].map((letter) => (guessed.has(letter) ? letter : "пропуск")).join(", "));
  wordBox.style.setProperty("--length", word.length);
}

function drawShields() {
  arcs.forEach((arc, index) => arc.classList.toggle("off", index >= SHIELDS - mistakes));
  portraitBox.style.setProperty("--damage", mistakes / SHIELDS);
  if (!isOver) kit.setStatus(`Щитов осталось: ${SHIELDS - mistakes}`);
}

function guess(letter) {
  if (isOver || guessed.has(letter) || !keys.has(letter)) return;
  kit.begin();
  guessed.add(letter);
  const key = keys.get(letter);
  key.disabled = true;
  if (word.includes(letter)) {
    key.classList.add("right");
    kit.sounds.play("good");
  } else {
    key.classList.add("wrong");
    mistakes += 1;
    kit.sounds.play("error");
    portraitBox.classList.remove("hit");
    void portraitBox.offsetWidth;
    portraitBox.classList.add("hit");
  }
  drawWord();
  drawShields();
  check();
}

function check() {
  if ([...word].every((letter) => guessed.has(letter))) {
    isOver = true;
    kit.finish({ outcome: "win", title: "Угадали!", text: `«${word}». Ошибок: ${mistakes}.`, value: mistakes });
  } else if (mistakes >= SHIELDS) {
    isOver = true;
    drawWord(true);
    kit.finish({ outcome: "loss", title: "Щиты погасли", text: `Это было слово «${word}».` });
  }
}

function openLetter() {
  if (isOver) return;
  if (mistakes >= SHIELDS - 1) {
    kit.setStatus("Последний щит на подсказку не тратится.");
    kit.sounds.play("error");
    return;
  }
  const hidden = [...new Set(word)].filter((letter) => !guessed.has(letter));
  const letter = hidden[Math.floor(Math.random() * hidden.length)];
  mistakes += 1;
  guessed.add(letter);
  keys.get(letter).disabled = true;
  keys.get(letter).classList.add("right");
  kit.sounds.play("flag");
  drawWord();
  drawShields();
  check();
}

function start() {
  [topic, word] = pickWord();
  guessed = new Set();
  mistakes = 0;
  isOver = false;
  topicLabel.textContent = `${topic}, ${word.length} ${word.length < 5 ? "буквы" : "букв"}`;
  for (const key of keys.values()) {
    key.disabled = false;
    key.classList.remove("right", "wrong");
  }
  drawWord();
  drawShields();
}

addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.altKey || event.metaKey) return;
  const letter = event.key.toUpperCase().replace("Ё", "Е");
  if (keys.has(letter)) {
    event.preventDefault();
    guess(letter);
  }
});

start();
