// Разговор: сообщения, карточки с вопросами Джарвиса, список сохранённых чатов и меню функций
// в строке ввода. Весь текст выводится через textContent, поэтому HTML из ответа не выполнится.

import { createAppIcon, createIcon } from "./icons.js";

const WEEKDAYS = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"];
const MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
  "сентября", "октября", "ноября", "декабря"];

// Функции, которые можно вызвать прямо из строки ввода. Просьбу остаётся дописать.
export const TOOLS = [
  { title: "Презентация", hint: "Слайды с картинками на любую тему", icon: "slides", template: "Сделай презентацию с картинками про " },
  { title: "Рисунок", hint: "Нарисует картинку по описанию", icon: "picture", template: "Нарисуй " },
  { title: "Тест", hint: "Вопросы с вариантами для проверки знаний", icon: "tasks", template: "Сделай тест из 5 вопросов про " },
  { title: "График", hint: "Построит график функции", icon: "graph", template: "Построй график " },
  { title: "Погода", hint: "Погода сейчас и прогноз", icon: "weather", template: "Какая сейчас погода в городе " },
  { title: "Напоминание", hint: "Напомнит в нужное время", icon: "pomodoro", template: "Напомни через 10 минут " },
  { title: "Дело", hint: "Запишет в список дел", icon: "tasks", template: "Добавь дело " },
  { title: "Заметка", hint: "Запишет мысль, чтобы не забыть", icon: "note", template: "Запиши заметку " },
  { title: "Объясни", hint: "Простыми словами про сложное", icon: "spark", template: "Объясни простыми словами, что такое " },
  { title: "Перевод", hint: "Переведёт текст на другой язык", icon: "chat", template: "Переведи на английский: " },
  { title: "Открыть программу", hint: "Запустит приложение на компьютере", icon: "folder", template: "Открой " },
  { title: "Сыграть", hint: "Шахматы, шашки, сапёр и другие игры", icon: "games", template: "Давай сыграем в " },
];

const timeOf = (iso) => {
  const date = iso ? new Date(iso) : new Date();
  return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
};

// Простая разметка ответа: абзацы, списки и **жирный**. Всё через textContent.
function fillText(container, text) {
  const blocks = text.split(/\n{2,}/);
  for (const block of blocks) {
    const lines = block.split("\n");
    const isList = lines.length > 1 && lines.every((line) => /^\s*(?:[-•*]|\d+[.)])\s+/.test(line));
    const target = document.createElement(isList ? (/^\s*\d/.test(lines[0]) ? "ol" : "ul") : "p");
    for (const line of isList ? lines : [block]) {
      const holder = isList ? document.createElement("li") : target;
      const clean = isList ? line.replace(/^\s*(?:[-•*]|\d+[.)])\s+/, "") : line;
      clean.split(/(\*\*[^*]+\*\*)/).forEach((part) => {
        if (/^\*\*[^*]+\*\*$/.test(part)) {
          const strong = document.createElement("strong");
          strong.textContent = part.slice(2, -2);
          holder.append(strong);
        } else if (part) {
          holder.append(document.createTextNode(part));
        }
      });
      if (isList) target.append(holder);
    }
    container.append(target);
  }
}

// Слова ответа появляются по очереди, как будто Джарвис печатает.
function revealWords(container) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  let index = 0;
  for (const node of nodes) {
    const parts = node.textContent.split(/(\s+)/);
    const pieces = parts.map((part) => {
      if (!part.trim()) return document.createTextNode(part);
      const word = document.createElement("span");
      word.className = "reveal-word";
      word.textContent = part;
      // Длинный ответ проявляется не дольше двух секунд.
      word.style.animationDelay = `${Math.min(index * 22, 2000)}ms`;
      index += 1;
      return word;
    });
    node.replaceWith(...pieces);
  }
}

const ACTION_ICONS = {
  voice: "M4 9h4l5-4v14l-5-4H4zM16.5 8.5a5 5 0 0 1 0 7",
  again: "M20 12a8 8 0 1 1-2.3-5.6M20 4v4h-4",
};

function createAction(icon, label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "message-action";
  button.title = label;
  button.setAttribute("aria-label", label);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ACTION_ICONS[icon]);
  svg.append(path);
  button.append(svg);
  button.addEventListener("click", onClick);
  return button;
}

// options: portrait(img) — показать портрет, createPicture(picture) — элемент картинки,
// speak(text) — озвучить ответ, retry() — спросить ещё раз.
export function renderMessage(message, options) {
  const article = document.createElement("article");
  article.className = `message message-${message.author}`;
  const body = document.createElement("div");
  body.className = "message-body";
  if (message.author === "assistant") {
    const face = document.createElement("img");
    face.className = "message-face";
    face.alt = "";
    options.portrait(face);
    article.append(face);
  }
  if (message.text) {
    const bubble = document.createElement("div");
    bubble.className = "message-bubble";
    if (message.author === "assistant") fillText(bubble, message.text);
    else bubble.textContent = message.text;
    if (message.animate) revealWords(bubble);
    body.append(bubble);
  }
  if (message.details) {
    const code = document.createElement("pre");
    code.className = "message-code";
    code.tabIndex = 0;
    code.setAttribute("aria-label", "Код скрипта");
    code.textContent = message.details;
    body.append(code);
  }
  if (message.pictures?.length) {
    const gallery = document.createElement("div");
    gallery.className = "message-pictures";
    gallery.append(...message.pictures.map(options.createPicture));
    body.append(gallery);
  }
  const meta = document.createElement("footer");
  meta.className = "message-meta";
  const time = document.createElement("time");
  time.textContent = timeOf(message.time);
  meta.append(time);
  if (message.author === "assistant" && message.text) {
    const copy = document.createElement("button");
    copy.type = "button";
    copy.className = "message-action";
    copy.title = "Скопировать ответ";
    copy.setAttribute("aria-label", "Скопировать ответ");
    copy.append(createIcon("note"));
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(message.text);
        copy.classList.add("done");
        setTimeout(() => copy.classList.remove("done"), 1200);
      } catch {
        copy.title = "Скопировать не получилось";
      }
    });
    meta.append(copy);
    if (options.speak) meta.append(createAction("voice", "Озвучить ответ", () => options.speak(message.text)));
    if (options.retry) meta.append(createAction("again", "Спросить ещё раз", options.retry));
  }
  body.append(meta);
  article.append(body);
  return article;
}

// Вопрос Джарвиса превращается в карточку: подтверждение с кнопками или выбор с полем
// для своего ответа. answer(text) отправляет ответ, setup() открывает настройки ИИ.
export function renderQuestion(reply, { answer, setup, isActive = true }) {
  const suggestions = reply.suggestions ?? [];
  const asks = /\?\s*$/.test(reply.text ?? "");
  if (!suggestions.length && !reply.needsAiSetup && !(reply.needsConfirmation || asks)) return null;
  const card = document.createElement("section");
  const kind = reply.needsConfirmation ? "confirm" : asks ? "question" : "chips";
  card.className = `question-card ${kind}`;
  if (kind !== "chips") {
    const title = document.createElement("p");
    title.className = "question-title";
    title.append(createAppIcon(kind === "confirm" ? "agent" : "chat"),
      document.createTextNode(kind === "confirm" ? "Нужно ваше подтверждение" : "Джарвис ждёт ответа"));
    card.append(title);
  }
  const options = document.createElement("div");
  options.className = "question-options";
  const finish = (text) => {
    card.classList.add("answered");
    for (const control of card.querySelectorAll("button, input")) control.disabled = true;
    const chosen = document.createElement("p");
    chosen.className = "question-chosen";
    chosen.textContent = `Ответ: ${text}`;
    card.append(chosen);
    answer(text);
  };
  if (reply.needsAiSetup) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "solid-button";
    button.textContent = "Подключить ИИ";
    button.addEventListener("click", setup);
    options.append(button);
  }
  suggestions.forEach((suggestion, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = index === 0 && kind === "confirm" ? "solid-button" : "quiet-button";
    button.textContent = suggestion;
    button.addEventListener("click", () => finish(suggestion));
    options.append(button);
  });
  card.append(options);
  // На открытый вопрос можно ответить своими словами прямо в карточке.
  if (kind === "question") {
    const form = document.createElement("form");
    form.className = "question-own";
    const input = document.createElement("input");
    input.type = "text";
    input.maxLength = 2000;
    input.placeholder = "Свой ответ";
    input.setAttribute("aria-label", "Свой ответ");
    const send = document.createElement("button");
    send.type = "submit";
    send.className = "icon-button";
    send.setAttribute("aria-label", "Ответить");
    send.append(createIcon("send"));
    form.append(input, send);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (input.value.trim()) finish(input.value.trim());
    });
    card.append(form);
  }
  if (!isActive) {
    // Старый вопрос из сохранённого чата: ответить на него уже нельзя.
    card.classList.add("answered");
    for (const control of card.querySelectorAll("button, input")) control.disabled = true;
  }
  return card;
}

// ---------- Список чатов ----------

function groupTitle(iso) {
  const date = new Date(iso);
  const today = new Date();
  const days = Math.floor((new Date(today.toDateString()) - new Date(date.toDateString())) / 86400000);
  if (days <= 0) return "Сегодня";
  if (days === 1) return "Вчера";
  if (days < 7) return WEEKDAYS[date.getDay()].replace(/^./, (letter) => letter.toUpperCase());
  return `${date.getDate()} ${MONTHS[date.getMonth()]}`;
}

// handlers: open(id), rename(id, title), remove(id).
export function renderChatList(container, chats, current, query, handlers) {
  const needle = query.trim().toLowerCase();
  const shown = chats.filter((chat) => !needle
    || `${chat.title} ${chat.preview}`.toLowerCase().includes(needle));
  container.replaceChildren();
  if (!shown.length) {
    const empty = document.createElement("p");
    empty.className = "chat-empty";
    empty.textContent = chats.length ? "Ничего не нашлось." : "Здесь появятся ваши чаты. Они сохраняются и после перезапуска.";
    container.append(empty);
    return;
  }
  let lastGroup = "";
  for (const chat of shown) {
    const group = groupTitle(chat.updated);
    if (group !== lastGroup) {
      const heading = document.createElement("h3");
      heading.textContent = group;
      container.append(heading);
      lastGroup = group;
    }
    const item = document.createElement("div");
    item.className = "chat-item";
    item.classList.toggle("current", chat.id === current);
    const open = document.createElement("button");
    open.type = "button";
    open.className = "chat-open";
    const title = document.createElement("strong");
    title.textContent = chat.title;
    const preview = document.createElement("small");
    preview.textContent = `${timeOf(chat.updated)}  ${chat.preview}`;
    open.append(title, preview);
    open.addEventListener("click", () => handlers.open(chat.id));
    const rename = document.createElement("button");
    rename.type = "button";
    rename.className = "chat-action";
    rename.title = "Переименовать";
    rename.setAttribute("aria-label", `Переименовать чат «${chat.title}»`);
    rename.append(createIcon("note"));
    rename.addEventListener("click", () => {
      const field = document.createElement("input");
      field.className = "chat-rename";
      field.value = chat.title;
      field.maxLength = 60;
      field.setAttribute("aria-label", "Новое название чата");
      title.replaceWith(field);
      field.focus();
      field.select();
      const save = () => {
        if (field.value.trim() && field.value.trim() !== chat.title) handlers.rename(chat.id, field.value);
        else field.replaceWith(title);
      };
      field.addEventListener("keydown", (event) => {
        if (event.key === "Enter") save();
        if (event.key === "Escape") field.replaceWith(title);
      });
      field.addEventListener("blur", save, { once: true });
    });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "chat-action danger";
    remove.title = "Удалить чат";
    remove.setAttribute("aria-label", `Удалить чат «${chat.title}»`);
    remove.append(createIcon("delete"));
    remove.addEventListener("click", () => {
      // Второе нажатие подтверждает удаление: случайно чат не пропадёт.
      if (remove.classList.contains("armed")) handlers.remove(chat.id);
      else {
        remove.classList.add("armed");
        remove.title = "Нажмите ещё раз, чтобы удалить";
        setTimeout(() => remove.classList.remove("armed"), 2500);
      }
    });
    item.append(open, rename, remove);
    container.append(item);
  }
}

// ---------- Меню функций в строке ввода ----------

// input — строка ввода, menu — список, button — кнопка меню, choose(template) — вставить просьбу.
export function setUpTools(input, menu, button, choose) {
  let active = 0;
  let shown = [];
  const close = () => {
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
  };
  const show = (filter = "") => {
    const needle = filter.toLowerCase();
    shown = TOOLS.filter((tool) => !needle || `${tool.title} ${tool.hint}`.toLowerCase().includes(needle));
    active = 0;
    menu.replaceChildren(...shown.map((tool, index) => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "tool-item";
      item.setAttribute("role", "option");
      item.classList.toggle("active", index === 0);
      const text = document.createElement("span");
      const title = document.createElement("strong");
      title.textContent = tool.title;
      const hint = document.createElement("small");
      hint.textContent = tool.hint;
      text.append(title, hint);
      item.append(createAppIcon(tool.icon), text);
      // mousedown, а не click: иначе строка ввода потеряет фокус раньше времени.
      item.addEventListener("mousedown", (event) => {
        event.preventDefault();
        close();
        choose(tool.template);
      });
      return item;
    }));
    menu.hidden = !shown.length;
    button.setAttribute("aria-expanded", String(!menu.hidden));
  };
  button.addEventListener("click", () => (menu.hidden ? show() : close()));
  input.addEventListener("input", () => {
    // «/» в начале строки открывает меню, дальше по буквам идёт поиск.
    if (input.value.startsWith("/")) show(input.value.slice(1));
    else if (!menu.hidden) close();
  });
  input.addEventListener("keydown", (event) => {
    if (menu.hidden || !shown.length) return;
    const items = [...menu.children];
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      items[active]?.classList.remove("active");
      active = (active + (event.key === "ArrowDown" ? 1 : shown.length - 1)) % shown.length;
      items[active].classList.add("active");
      items[active].scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter" && input.value.startsWith("/")) {
      event.preventDefault();
      close();
      choose(shown[active].template);
    } else if (event.key === "Escape") {
      close();
    }
  });
  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target) && event.target !== button && !button.contains(event.target)) close();
  });
}
