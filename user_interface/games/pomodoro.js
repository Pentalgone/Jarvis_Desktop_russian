// Таймер для учёбы: чередует работу и отдых, а законченные занятия записывает в журнал.

import { createKit } from "./kit.js";

const MODES = {
  classic: { work: 25, rest: 5, longRest: 15, title: "25 и 5" },
  deep: { work: 50, rest: 10, longRest: 20, title: "50 и 10" },
  short: { work: 15, rest: 3, longRest: 10, title: "15 и 3" },
};
const TITLES = { work: "Работа", rest: "Отдых", longRest: "Длинный отдых" };
const WORKS_BEFORE_LONG_REST = 4;
const LOG_LENGTH = 400;
const DAY_NAMES = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
const SVG = "http://www.w3.org/2000/svg";

const kit = await createKit({
  id: "pomodoro",
  title: "Таймер для учёбы",
  rival: false,
  noScore: true,
  rulesTitle: "Как пользоваться",
  newGameTitle: null,
  rules: "Работайте, пока идёт таймер, а потом отдохните. После четырёх рабочих отрезков отдых длиннее.\nЕсли выбрать дело из списка Джарвиса, оно попадёт в журнал вместе со временем.\nЗаконченные отрезки работы видны внизу панели: сегодня и за неделю.",
  options: [{
    id: "mode", title: "Работа и отдых, минуты", value: "classic",
    choices: Object.entries(MODES).map(([id, mode]) => [id, mode.title]),
  }],
  actions: [
    { id: "skip", title: "Дальше" }, { id: "reset", title: "Сбросить" },
    { id: "toggle", title: "Начать", main: true, icon: "play" },
  ],
  pendingNote: "Включится, когда нажмёте «Сбросить».",
  onAction: (id) => ({ toggle, skip: () => goNext(false), reset: () => kit.newGame() })[id](),
  start: () => reset(),
});

// ---------- Поле ----------

const clock = document.createElement("div");
clock.className = "clock";
const ring = document.createElementNS(SVG, "svg");
ring.setAttribute("viewBox", "0 0 240 240");
ring.setAttribute("aria-hidden", "true");
ring.innerHTML = `${Array.from({ length: 60 }, (_, index) => `<line x1="120" y1="${index % 5 ? 12 : 8}" x2="120" y2="20" transform="rotate(${index * 6} 120 120)"/>`).join("")}`
  + '<circle class="track" cx="120" cy="120" r="96"/><circle class="progress" cx="120" cy="120" r="96"/>';
const face = document.createElement("div");
face.className = "clock-face";
const stageLabel = document.createElement("p");
const timeLabel = document.createElement("strong");
timeLabel.setAttribute("role", "timer");
const taskLabel = document.createElement("p");
taskLabel.className = "clock-task";
const dots = document.createElement("div");
dots.className = "clock-dots";
face.append(stageLabel, timeLabel, taskLabel, dots);
clock.append(ring, face);
kit.field.append(clock);
const progress = ring.querySelector(".progress");
const LENGTH = 2 * Math.PI * 96;
progress.style.strokeDasharray = LENGTH;

// ---------- Панель ----------

const taskCard = document.createElement("section");
taskCard.className = "card task-card";
taskCard.innerHTML = '<h2>Над чем работаете</h2>';
const taskSelect = document.createElement("select");
taskSelect.setAttribute("aria-label", "Дело для этого занятия");
const taskInput = document.createElement("input");
taskInput.placeholder = "Или впишите своё";
taskInput.maxLength = 80;
taskInput.setAttribute("aria-label", "Своё дело");
taskCard.append(taskSelect, taskInput);
const logCard = document.createElement("section");
logCard.className = "card log-card";
kit.extra.append(taskCard, logCard);

function fillTasks() {
  const tasks = kit.host?.tasks?.() ?? [];
  const options = [["", tasks.length ? "Без дела из списка" : "В списке дел пусто"], ...tasks.map((task) => [task, task])];
  taskSelect.replaceChildren(...options.map(([value, text]) => new Option(text, value)));
}
fillTasks();
addEventListener("focus", fillTasks);
const currentTask = () => taskInput.value.trim() || taskSelect.value;
taskSelect.addEventListener("change", draw);
taskInput.addEventListener("input", draw);

// ---------- Состояние ----------

let stage = "work";
let finishedWorks = 0;
let remaining = 0;
let endsAt = 0;
let mode = MODES.classic;

const minutesOf = (name) => mode[name] * 60 * 1000;
const dayKey = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

function showLog() {
  const log = kit.extraData.log ?? [];
  const today = new Date();
  const monday = new Date(today);
  monday.setDate(today.getDate() - ((today.getDay() + 6) % 7));
  const week = DAY_NAMES.map((name, index) => {
    const date = new Date(monday);
    date.setDate(monday.getDate() + index);
    const key = dayKey(date);
    return { name, key, minutes: log.filter((item) => item.day === key).reduce((sum, item) => sum + item.minutes, 0) };
  });
  const todayKey = dayKey(today);
  const todayItems = log.filter((item) => item.day === todayKey);
  const todayMinutes = todayItems.reduce((sum, item) => sum + item.minutes, 0);
  const most = Math.max(30, ...week.map((day) => day.minutes));
  const total = week.reduce((sum, day) => sum + day.minutes, 0);
  const bars = week.map((day) => `<div class="bar${day.key === todayKey ? " today" : ""}" title="${day.minutes} мин">`
    + `<i style="height:${Math.round((day.minutes / most) * 100)}%"></i><small>${day.name}</small></div>`).join("");
  const last = todayItems.slice(-3).reverse().map((item) => `<li>${item.minutes} мин${item.task ? `: ${escapeText(item.task)}` : ""}</li>`).join("");
  logCard.innerHTML = `<h2>Журнал занятий</h2><div class="readout">`
    + `<div class="number"><b>${todayMinutes}</b><small>Минут сегодня</small></div>`
    + `<div class="number"><b>${todayItems.length}</b><small>Отрезков сегодня</small></div>`
    + `<div class="number"><b>${Math.round(total / 6) / 10}</b><small>Часов за неделю</small></div></div>`
    + `<div class="week">${bars}</div>`
    + (last ? `<ul class="log">${last}</ul>` : '<p class="moves-empty">Сегодня занятий ещё не было. Нажмите «Начать».</p>');
}

function escapeText(text) {
  const box = document.createElement("span");
  box.textContent = text;
  return box.innerHTML;
}

function draw() {
  const left = endsAt ? Math.max(0, endsAt - Date.now()) : remaining;
  const seconds = Math.ceil(left / 1000);
  const text = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  if (timeLabel.textContent !== text) timeLabel.textContent = text;
  stageLabel.textContent = TITLES[stage];
  taskLabel.textContent = stage === "work" ? currentTask() || "Без выбранного дела" : "Встаньте, разомнитесь, отдохните глазами";
  progress.style.strokeDashoffset = LENGTH * (1 - left / minutesOf(stage));
  clock.dataset.stage = stage;
  clock.classList.toggle("running", Boolean(endsAt));
  dots.replaceChildren(...Array.from({ length: WORKS_BEFORE_LONG_REST }, (_, index) => {
    const dot = document.createElement("i");
    if (index < finishedWorks % WORKS_BEFORE_LONG_REST) dot.className = "done";
    return dot;
  }));
  kit.buttons.toggle.lastChild.textContent = endsAt ? "Пауза" : remaining < minutesOf(stage) ? "Продолжить" : "Начать";
  kit.setStatus(endsAt ? `${TITLES[stage]} идёт` : "Таймер стоит");
  document.title = endsAt ? `${text} — ${TITLES[stage]}` : "Таймер для учёбы — Джарвис";
}

function setStage(name) {
  stage = name;
  remaining = minutesOf(name);
  endsAt = 0;
  draw();
}

function goNext(isFinished) {
  if (stage !== "work") {
    setStage("work");
    return;
  }
  if (isFinished) {
    finishedWorks += 1;
    const log = [...(kit.extraData.log ?? []), { day: dayKey(new Date()), minutes: mode.work, task: currentTask() }];
    kit.storeExtra({ ...kit.extraData, log: log.slice(-LOG_LENGTH) });
    showLog();
  }
  const isLong = isFinished && finishedWorks % WORKS_BEFORE_LONG_REST === 0;
  setStage(isLong ? "longRest" : "rest");
}

function toggle() {
  if (endsAt) {
    remaining = Math.max(0, endsAt - Date.now());
    endsAt = 0;
  } else {
    endsAt = Date.now() + remaining;
    kit.begin();
  }
  kit.sounds.play("tick");
  draw();
}

function reset() {
  mode = MODES[kit.options.mode];
  finishedWorks = 0;
  setStage("work");
}

// Считаем по часам, поэтому таймер не отстаёт, даже если окно свёрнуто.
setInterval(() => {
  if (endsAt && Date.now() >= endsAt) {
    kit.sounds.play("alarm");
    goNext(true);
  }
  draw();
}, 250);

reset();
showLog();
