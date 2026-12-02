// Итоги игр и занятий для главного экрана, дел и галереи игр. Только настоящие данные:
// если играть или заниматься ещё не начинали, блоки предлагают начать.

import { createAppIcon } from "./icons.js";

const DAY_NAMES = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];

export const dayKey = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-`
  + String(date.getDate()).padStart(2, "0");

function element(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

// data — то, что вернул get_game_data, titles — названия игр по их id.
export function summarize(data, titles) {
  const log = data?.pomodoro?.extra?.log ?? [];
  const today = new Date();
  const monday = new Date(today);
  monday.setDate(today.getDate() - ((today.getDay() + 6) % 7));
  const week = DAY_NAMES.map((name, index) => {
    const date = new Date(monday);
    date.setDate(monday.getDate() + index);
    const key = dayKey(date);
    return {
      name, isToday: key === dayKey(today),
      minutes: log.filter((item) => item.day === key).reduce((sum, item) => sum + item.minutes, 0),
    };
  });
  let wins = 0;
  let played = 0;
  for (const [id, game] of Object.entries(data ?? {})) {
    if (!titles[id] || id === "pomodoro") continue;
    for (const score of Object.values(game.scores ?? {})) {
      wins += score.wins ?? 0;
      played += (score.wins ?? 0) + (score.losses ?? 0) + (score.draws ?? 0);
    }
  }
  const unfinished = Object.keys(titles).filter((id) => id !== "pomodoro" && data?.[id]?.saved);
  return {
    week, wins, played, unfinished,
    today: week.find((day) => day.isToday)?.minutes ?? 0,
    weekTotal: week.reduce((sum, day) => sum + day.minutes, 0),
  };
}

// Форма слова после числа: 1 партия, 2 партии, 5 партий.
function plural(count, [one, few, many]) {
  const tens = count % 100;
  const last = count % 10;
  if (tens >= 11 && tens <= 14) return many;
  if (last === 1) return one;
  return last >= 2 && last <= 4 ? few : many;
}

const formatMinutes = (minutes) => (minutes >= 60
  ? `${Math.floor(minutes / 60)} ч ${minutes % 60} мин` : `${minutes} мин`);

function createWeek(week) {
  const most = Math.max(30, ...week.map((day) => day.minutes));
  const chart = element("div", "week-chart");
  chart.setAttribute("aria-label", week.map((day) => `${day.name}: ${day.minutes} минут`).join(", "));
  for (const day of week) {
    const bar = element("span", day.isToday ? "today" : "");
    const fill = element("i");
    fill.style.height = `${Math.round((day.minutes / most) * 100)}%`;
    bar.append(fill, element("small", "", day.name));
    chart.append(bar);
  }
  return chart;
}

function createButton(text, onClick, className = "quiet-button") {
  const button = element("button", className, text);
  button.type = "button";
  button.addEventListener("click", onClick);
  return button;
}

// Строки под «Ближайшим» на главном экране.
export function showTodayExtras(container, summary, titles, openGame) {
  const rows = [];
  if (summary.unfinished.length) {
    const id = summary.unfinished[0];
    const row = element("button", "today-row");
    row.type = "button";
    row.append(createAppIcon(id), element("span", "", `Незаконченная партия: ${titles[id]}`), element("small", "", "Открыть"));
    row.addEventListener("click", () => openGame(id));
    rows.push(row);
  }
  const study = element("button", "today-row");
  study.type = "button";
  study.append(createAppIcon("pomodoro"), element("span", "", summary.today
    ? `Учёба сегодня: ${formatMinutes(summary.today)}` : "Учёба сегодня: ещё не начинали"),
  element("small", "", summary.today ? "Ещё" : "Начать"));
  study.addEventListener("click", () => openGame("pomodoro"));
  rows.push(study);
  container.replaceChildren(...rows);
}

// Полоса под колонками дел: занятия за неделю и запуск таймера.
export function showFocus(container, summary, openGame) {
  const text = element("div", "focus-text");
  text.append(
    element("h2", "", "Учёба на этой неделе"),
    element("p", "", summary.weekTotal
      ? `${formatMinutes(summary.weekTotal)} за неделю, сегодня ${formatMinutes(summary.today)}.`
      : "Занятий пока нет. Таймер чередует 25 минут работы и 5 минут отдыха и записывает, сколько вы занимались."),
  );
  container.replaceChildren(createAppIcon("pomodoro"), text, createWeek(summary.week),
    createButton("Открыть таймер", () => openGame("pomodoro"), "solid-button"));
}

// Карточка итогов в конце галереи игр.
export function showGameSummary(container, summary, titles, openGame) {
  container.replaceChildren(element("h2", "", "Ваши результаты"));
  const numbers = element("div", "summary-numbers");
  for (const [value, name] of [[summary.wins, plural(summary.wins, ["победа", "победы", "побед"])],
    [summary.played, plural(summary.played, ["партия", "партии", "партий"])],
    [formatMinutes(summary.weekTotal), "учёба за неделю"]]) {
    const cell = element("p");
    cell.append(element("strong", "", String(value)), element("small", "", name));
    numbers.append(cell);
  }
  container.append(numbers);
  if (summary.unfinished.length) {
    container.append(createButton(`Продолжить ${titles[summary.unfinished[0]].toLowerCase()}`, () => openGame(summary.unfinished[0])));
  } else if (!summary.played) {
    container.append(element("p", "summary-hint", "Сыграйте первую партию, и здесь появятся победы и рекорды."));
  }
}
