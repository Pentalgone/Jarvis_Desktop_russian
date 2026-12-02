// Главный экран и быстрые действия: приветствие, начала просьб и ближайшие дела.

import { createAppIcon } from "./icons.js";

const MAX_TODAY_ITEMS = 3;
// Просьбу остаётся дописать, поэтому Джарвис сделает именно то, что нужно.
const REQUESTS = [
  { title: "Презентация", icon: "slides", template: "Сделай презентацию с картинками про " },
  { title: "Рисунок", icon: "picture", template: "Нарисуй " },
  { title: "Тест", icon: "tasks", template: "Сделай тест из 5 вопросов про " },
  { title: "График", icon: "graph", template: "Построй график " },
  { title: "Погода", icon: "weather", template: "Какая сейчас погода в городе " },
  { title: "Напоминание", icon: "pomodoro", template: "Напомни через 10 минут " },
];

function getGreeting(hour) {
  if (hour < 5) return "Доброй ночи";
  if (hour < 12) return "Доброе утро";
  return hour < 18 ? "Добрый день" : "Добрый вечер";
}

const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1);

// Подбирает форму слова для числа: 1 дело, 2 дела, 5 дел.
function countWords(number, [one, few, many]) {
  const rest = number % 100;
  if (rest > 10 && rest < 20) return `${number} ${many}`;
  if (number % 10 === 1) return `${number} ${one}`;
  return `${number} ${number % 10 > 1 && number % 10 < 5 ? few : many}`;
}

// complete ставит начало просьбы в строку команд. Alt и цифра делают то же самое.
export function setUpHome(complete) {
  document.getElementById("greeting").textContent = getGreeting(new Date().getHours());
  const buttons = REQUESTS.map(({ title, icon, template }, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.title = `Alt+${index + 1}`;
    const name = document.createElement("span");
    name.textContent = title;
    const key = document.createElement("kbd");
    key.textContent = `Alt ${index + 1}`;
    button.append(createAppIcon(icon), name, key);
    button.addEventListener("click", () => complete(template));
    return button;
  });
  document.getElementById("shortcuts").replaceChildren(...buttons);
  document.addEventListener("keydown", (event) => {
    const request = REQUESTS[Number(event.code.replace("Digit", "")) - 1];
    const isFree = !document.querySelector("dialog[open], .intro:not([hidden])");
    if (!event.altKey || event.ctrlKey || !request || !isFree) return;
    event.preventDefault();
    complete(request.template);
  });
}

function createRow({ text, note, icon }) {
  const row = document.createElement("li");
  const title = document.createElement("span");
  title.textContent = capitalize(text);
  row.append(createAppIcon(icon), title);
  if (note) {
    const time = document.createElement("small");
    time.textContent = note;
    row.append(time);
  }
  return row;
}

// Показывает ближайшие напоминания, а потом невыполненные дела.
export function showToday({ reminders, tasks }) {
  const open = tasks.filter(({ done }) => !done);
  const items = [
    ...reminders.map(({ text, time }) => ({ text, note: time, icon: "pomodoro" })),
    ...open.map(({ text }) => ({ text, icon: "tasks" })),
  ];
  const rows = items.slice(0, MAX_TODAY_ITEMS).map(createRow);
  if (!rows.length) {
    const row = document.createElement("li");
    row.className = "empty";
    row.textContent = "Свободно. Скажите, о чём напомнить.";
    rows.push(row);
  }
  document.getElementById("today").replaceChildren(...rows);
  const parts = [];
  if (open.length) parts.push(countWords(open.length, ["дело", "дела", "дел"]));
  if (reminders.length) {
    parts.push(countWords(reminders.length, ["напоминание", "напоминания", "напоминаний"]));
  }
  document.getElementById("day-summary").textContent = parts.length
    ? `Впереди ${parts.join(" и ")}.` : "Дел пока нет, можно заняться чем-то новым.";
}

// Пишет рядом с разделами, сколько в них записей. Ноль не показываем, а счётчики,
// которых нет в counts, не меняем.
export function showCounts(counts) {
  for (const badge of document.querySelectorAll("[data-count]")) {
    const count = counts[badge.dataset.count];
    if (count !== undefined) badge.textContent = count || "";
  }
}
