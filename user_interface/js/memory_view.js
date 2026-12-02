// Вкладка «Память» — менеджер всего, что знает Джарвис: разделы со счётчиками, досье
// о пользователе, лента записей с поиском, правкой и удалением.

import { createAppIcon, createIcon } from "./icons.js";

const MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
  "сентября", "октября", "ноября", "декабря"];
const SECTIONS = [
  { id: "all", title: "Всё", icon: "memory" },
  { id: "fact", title: "О вас", icon: "agent" },
  { id: "topic", title: "Частые темы", icon: "chat" },
  { id: "command", title: "Свои команды", icon: "spark" },
  { id: "chat", title: "Чаты", icon: "note" },
];
const KINDS = {
  fact: { icon: "agent", label: "О вас" },
  topic: { icon: "chat", label: "Тема" },
  command: { icon: "spark", label: "Команда" },
  chat: { icon: "note", label: "Чат" },
};
// Досье: что Джарвис знает о человеке. single — значение одно, новое заменяет старое.
const PROFILE = [
  { kind: "name", title: "Имя", single: true, placeholder: "Например, Алексей" },
  { kind: "address", title: "Обращение", single: true, placeholder: "Например, сэр" },
  { kind: "city", title: "Город", single: true, placeholder: "Например, Липецк" },
  { kind: "like", title: "Нравится", placeholder: "Например, шахматы" },
  { kind: "dislike", title: "Не нравится", placeholder: "Например, шум" },
];

let section = "all";
let lastState = null;
let lastHandlers = null;

const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1);

function dayTitle(iso) {
  const date = new Date(iso);
  const days = Math.floor((new Date(new Date().toDateString()) - new Date(date.toDateString())) / 86400000);
  if (days <= 0) return "Сегодня";
  if (days === 1) return "Вчера";
  if (days < 7) return "На этой неделе";
  return `${date.getDate()} ${MONTHS[date.getMonth()]}`;
}

function collect(state) {
  return [
    ...state.facts.map((fact) => ({
      kind: "fact", key: `fact:${fact.text}`, title: capitalize(fact.text), date: fact.date,
      raw: fact.raw, id: fact.id,
    })),
    ...(state.chats ?? []).map((chat) => ({
      kind: "chat", key: `chat:${chat.id}`, title: chat.title, date: chat.updated,
      details: `${chat.count} сообщ., последнее: ${chat.preview}`, id: chat.id,
    })),
    ...state.interests.map((interest) => ({
      kind: "topic", key: `interest:${interest.title}`, title: capitalize(interest.title),
      details: `Обсуждали ${interest.count} раз`, id: interest.title,
    })),
    ...state.commands.map((command) => ({
      kind: "command", key: `command:${command.title}`, title: `«${command.title}»`,
      details: command.actions, id: command.title,
    })),
  ].sort((first, second) => (second.date ?? "").localeCompare(first.date ?? ""));
}

function element(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

function iconButton(icon, label, onClick, className = "memory-action") {
  const button = element("button", className);
  button.type = "button";
  button.title = label;
  button.setAttribute("aria-label", label);
  button.append(createIcon(icon));
  button.addEventListener("click", onClick);
  return button;
}

// Разделы слева: значок, название и сколько в нём записей.
function showSections(items) {
  const counts = { all: items.length };
  for (const item of items) counts[item.kind] = (counts[item.kind] ?? 0) + 1;
  document.getElementById("memory-filters").replaceChildren(...SECTIONS.map((entry) => {
    const button = element("button", "memory-section");
    button.type = "button";
    button.setAttribute("aria-pressed", String(section === entry.id));
    button.append(createAppIcon(entry.icon), element("span", "", entry.title),
      element("b", "", String(counts[entry.id] ?? 0)));
    button.addEventListener("click", () => {
      section = entry.id;
      showMemory(lastState, lastHandlers);
    });
    return button;
  }));
}

// Досье: метки по каждому полю. Крестик удаляет, «+» добавляет прямо здесь.
function showProfile(state, handlers) {
  const box = document.getElementById("memory-profile");
  box.hidden = !(section === "all" || section === "fact");
  const rows = PROFILE.map((field) => {
    const row = element("div", "profile-row");
    row.append(element("span", "profile-title", field.title));
    const values = element("div", "profile-values");
    const facts = state.facts.filter((fact) => fact.kind === field.kind);
    for (const fact of facts) {
      const chip = element("span", "profile-chip", capitalize(fact.raw));
      chip.append(iconButton("delete", `Забыть: ${fact.raw}`, () => handlers.remove({ kind: "fact", id: fact.id }), "chip-remove"));
      values.append(chip);
    }
    if (!field.single || !facts.length) {
      const add = element("button", "profile-add", facts.length ? "+" : "+ добавить");
      add.type = "button";
      add.title = `Добавить: ${field.title.toLowerCase()}`;
      add.addEventListener("click", () => {
        const input = element("input", "profile-input");
        input.placeholder = field.placeholder;
        input.maxLength = 120;
        input.setAttribute("aria-label", field.title);
        add.replaceWith(input);
        input.focus();
        let isDone = false;
        const finish = async (isSaved) => {
          if (isDone) return;
          isDone = true;
          if (isSaved && input.value.trim()) await handlers.addKind(field.kind, input.value.trim());
          else input.replaceWith(add);
        };
        input.addEventListener("keydown", (event) => {
          if (event.key === "Enter") finish(true);
          if (event.key === "Escape") finish(false);
        });
        input.addEventListener("blur", () => finish(true));
      });
      values.append(add);
    }
    row.append(values);
    return row;
  });
  const head = element("div", "profile-head");
  head.append(element("h2", "", "Досье"), element("p", "", "Главное о вас. Джарвис учитывает это в каждом ответе."));
  box.replaceChildren(head, ...rows);
}

function startEditing(item, text, handlers) {
  const field = element("input", "memory-edit");
  field.value = item.raw;
  field.maxLength = 300;
  field.setAttribute("aria-label", "Исправить запись");
  text.replaceWith(field);
  field.focus();
  field.select();
  let isDone = false;
  const finish = async (isSaved) => {
    if (isDone) return;
    isDone = true;
    if (isSaved && field.value.trim() && field.value.trim() !== item.raw) await handlers.edit(item.id, field.value.trim());
    else field.replaceWith(text);
  };
  field.addEventListener("keydown", (event) => {
    if (event.key === "Enter") finish(true);
    if (event.key === "Escape") finish(false);
  });
  field.addEventListener("blur", () => finish(true));
}

function createRow(item, handlers) {
  const row = element("li", `memory-item ${item.kind}`);
  row.dataset.key = item.key;
  const text = element("span", "memory-text");
  text.append(element("strong", "", item.title));
  const meta = element("small");
  meta.append(element("i", "memory-kind", KINDS[item.kind].label));
  if (item.details) meta.append(document.createTextNode(item.details));
  text.append(meta);
  row.append(createAppIcon(KINDS[item.kind].icon), text);
  if (item.kind === "chat") row.append(iconButton("chat", "Открыть чат", () => handlers.openChat(item.id)));
  if (item.kind === "fact") row.append(iconButton("note", "Исправить", () => startEditing(item, text, handlers)));
  const remove = iconButton("delete", "Удалить", async () => {
    if (!remove.classList.contains("armed")) {
      remove.classList.add("armed");
      remove.title = "Нажмите ещё раз, чтобы удалить";
      setTimeout(() => remove.classList.remove("armed"), 2500);
      return;
    }
    remove.disabled = true;
    await handlers.remove(item);
  }, "memory-action danger");
  row.append(remove);
  return row;
}

function showStats(state, items) {
  const cells = [
    [state.facts.length, "фактов"], [(state.chats ?? []).length, "чатов"],
    [state.chatMessages ?? 0, "сообщений"], [items.filter((item) => item.kind === "topic").length, "тем"],
  ];
  document.getElementById("memory-stats").replaceChildren(...cells.map(([number, name]) => {
    const cell = element("p");
    cell.append(element("strong", "", String(number)), element("small", "", name));
    return cell;
  }));
}

// state — данные get_state. handlers: edit(id, text), remove(item), openChat(id), addKind(kind, text).
export function showMemory(state, handlers) {
  lastState = state;
  lastHandlers = handlers;
  const all = collect(state);
  showSections(all);
  showProfile(state, handlers);
  showStats(state, all);
  const query = document.getElementById("memory-search").value.trim().toLowerCase();
  const items = all.filter((item) => (section === "all" || item.kind === section)
    && (!query || `${item.title} ${item.details ?? ""}`.toLowerCase().includes(query)));
  const list = document.getElementById("memory-timeline");
  list.replaceChildren();
  if (!items.length) {
    const empty = element("li", "memory-empty", query ? "Ничего не нашлось. Попробуйте другое слово."
      : "Здесь пока пусто. Расскажите о себе справа или просто поговорите со мной: я запомню важное.");
    list.append(empty);
    return;
  }
  let lastDay = null;
  for (const item of items) {
    const day = item.date ? dayTitle(item.date) : (item.kind === "topic" ? "Частые темы" : "Свои команды");
    if (day !== lastDay) {
      list.append(element("li", "memory-day", day));
      lastDay = day;
    }
    list.append(createRow(item, handlers));
  }
}

export function setUpMemorySearch() {
  document.getElementById("memory-search").addEventListener("input", () => {
    if (lastState) showMemory(lastState, lastHandlers);
  });
}
