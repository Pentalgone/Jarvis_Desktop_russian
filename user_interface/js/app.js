// Управление окном: разговор, разделы, настройки и события от Python.

import { VoicePicker } from "./voice_picker.js";
import { getAgent, getJarvisAppearance } from "./agents.js";
import { renderChatList, renderMessage, renderQuestion, setUpTools } from "./chat_view.js";
import { createChoices, showChoices } from "./choices.js";
import { setUpCustomProviders, showCustomProviders } from "./custom_providers.js";
import { CommandPalette } from "./command_palette.js";
import { startDashboard } from "./dashboard.js";
import { showFocus, showGameSummary, showTodayExtras, summarize } from "./game_summary.js";
import { setUpHome, showCounts, showToday } from "./home.js";
import { createAppIcon, createIcon } from "./icons.js";
import { Intro } from "./intro.js";
import { LiveAgent } from "./live_agent.js";
import { MemoryMap } from "./memory_map.js";
import { setUpMemorySearch, showMemory } from "./memory_view.js";
import { Orb } from "./orb.js";
import { OrbPlace } from "./orb_place.js";
import { Planner } from "./planner.js";
import { showPortrait } from "./portraits.js";
import { applyTheme, DEFAULT_THEME, getTheme, THEMES } from "./themes.js";
import { Welcome } from "./welcome.js";
import { setUpWindowFrame } from "./window_frame.js";

const LEVELS_PER_SECOND = 30;
const NOTICE_MILLISECONDS = 6000;
const MAX_PICTURES = 4;
const MAX_PICTURE_BYTES = 15 * 1024 * 1024;
const MAX_FRAME_SECONDS = 0.05;
const JARVIS_VISUAL_ID = "jarvis";
const JARVIS_PORTRAIT_ID = "recordings";
const START_SUGGESTIONS = [
  "Сделай презентацию про космос с картинками", "Что ты умеешь?", "Проверь систему",
];
const REQUEST_EXAMPLES = [
  "Сделай презентацию про вулканы с картинками", "Нарисуй город будущего",
  "Сделай тест из 5 вопросов про космос", "Построй график x^2 - 4",
  "Какая сейчас погода в Липецке?", "Напомни через 10 минут сделать перерыв",
];
const WELCOME_EXAMPLES = [
  { title: REQUEST_EXAMPLES[0], icon: "slides" }, { title: REQUEST_EXAMPLES[1], icon: "picture" },
  { title: REQUEST_EXAMPLES[2], icon: "tasks" }, { title: REQUEST_EXAMPLES[3], icon: "graph" },
];
// Чей портрет стоит на двери каждой темы в знакомстве.
const THEME_AGENTS = { graphite: "ruslan", crimson: "recordings", plum: "irina" };
const PROVIDER_TITLES = {
  gigachat: "GigaChat", deepseek: "DeepSeek", groq: "Groq",
  yandex: "Алисы AI", tokenrouter: "TokenRouter", coarena: "CoArena",
};
const STATUS_TEXTS = {
  starting: "Запускаюсь",
  ready: "Готов помочь",
  waiting_for_name: "Скажите слово для вызова",
  listening: "Слушаю вас",
  thinking: "Выполняю",
  speaking: "Говорю",
};

const getElement = (id) => document.getElementById(id);
const elements = {
  status: getElement("status"),
  heardText: getElement("heard-text"),
  stopSpeaking: getElement("stop-speaking"),
  cancelTask: getElement("cancel-task"),
  recording: getElement("recording"),
  stopRecording: getElement("stop-recording"),
  messages: getElement("messages"),
  form: getElement("message-form"),
  input: getElement("message-input"),
  send: getElement("send"),
  attach: getElement("attach"),
  pictureInput: getElement("picture-input"),
  attachments: getElement("attachments"),
  attachmentHint: getElement("attachment-hint"),
  microphone: getElement("microphone"),
  keyInput: getElement("api-key"),
  keyLabel: getElement("key-label"),
  brainStatus: getElement("brain-status"),
  provider: getElement("provider"),
  folderField: getElement("folder-field"),
  folderInput: getElement("yandex-folder"),
  checkBrain: getElement("check-brain"),
  deleteKey: getElement("delete-key"),
  eraseDialog: getElement("confirm-dialog"),
  storageDialog: getElement("storage-dialog"),
  notice: getElement("notice"),
};

const orb = new Orb(getElement("orb"), getTheme(DEFAULT_THEME));
const orbPlace = new OrbPlace(orb);
const liveAgent = new LiveAgent(getElement("live-agent"));
const intro = new Intro(getElement("intro"));
const memoryMap = new MemoryMap(getElement("memory-map"), showMemoryItem);

// Отдельные признаки вместо одного режима: Джарвис может одновременно говорить
// и ждать ответа. Что показать на экране, решает updateMode.
const activity = { isReady: false, requests: 0, isListening: false, isSpeaking: false };
let settings = {};
let voicePicker;
let speech = null;
let microphoneLevel = 0;
let noticeTimer = 0;
// Картинки, которые добавлены, но ещё не отправлены.
let attachedPictures = [];
let loadingPictures = 0;
let games = [];
// Голоса { id, title }, из которых можно выбирать.
let voices = [];
let recordingsVoice = "";
let shownTheme = DEFAULT_THEME;
// Открытая игра. Её страница остаётся загруженной, поэтому партия не пропадает.
let currentGame = "";
// Незаконченные дела. Таймер для учёбы предлагает выбрать одно из них.
let openTasks = [];

// ---------- Состояние ----------

function getMode() {
  if (!activity.isReady) return "starting";
  if (activity.isSpeaking) return "speaking";
  if (activity.requests > 0) return "thinking";
  if (activity.isListening) return "listening";
  return "ready";
}

function updateMode() {
  const mode = getMode();
  const isWaitingForName = mode === "ready" && settings.microphone_enabled;
  document.body.dataset.mode = mode;
  elements.status.textContent = isWaitingForName
    ? `Скажите «${capitalize(settings.wake_word ?? "джарвис")}»` : STATUS_TEXTS[mode];
  elements.stopSpeaking.hidden = !activity.isSpeaking;
  elements.cancelTask.hidden = activity.requests === 0;
  if (activity.requests === 0) elements.cancelTask.disabled = false;
  orb.setMode(mode);
}

function showNotice(text) {
  elements.notice.textContent = text;
  elements.notice.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { elements.notice.hidden = true; }, NOTICE_MILLISECONDS);
}

// Вызывает функцию Python. При ошибке показывает её и возвращает null.
async function callPython(name, ...values) {
  try {
    const result = await window.pywebview.api[name](...values);
    if (result?.error) {
      showNotice(result.error);
      return null;
    }
    return result ?? {};
  } catch (error) {
    console.error(`Ошибка в ${name}:`, error);
    const reason = error instanceof Error ? error.message : String(error);
    showNotice(`Программа не выполнила действие (${name}). Причина: ${reason}`);
    return null;
  }
}

// ---------- Разговор ----------

function createPicture(picture) {
  const figure = document.createElement("figure");
  const button = document.createElement("button");
  button.type = "button";
  button.title = "Открыть картинку";
  button.addEventListener("click", () => callPython("open_picture", picture.id));
  const image = document.createElement("img");
  image.src = picture.image;
  image.alt = picture.title;
  // Высота известна только после загрузки, и лишь тогда можно прокрутить до конца.
  image.addEventListener("load", () => {
    elements.messages.scrollTop = elements.messages.scrollHeight;
  });
  button.append(image);
  figure.append(button);
  if (picture.credit) {
    const caption = document.createElement("figcaption");
    caption.textContent = picture.credit;
    figure.append(caption);
  }
  return figure;
}

// Сообщение в разговоре. Вопрос Джарвиса становится карточкой с ответами под ним.
function addMessage(author, text, pictures = [], extra = {}) {
  // Подсказки нужны, пока разговор не начался.
  if (author === "user") getElement("chat-ideas").hidden = true;
  if (!text && !pictures.length && !extra.details) return null;
  const element = renderMessage({ author, text, pictures, ...extra }, {
    portrait: (image) => showPortrait(image, JARVIS_PORTRAIT_ID), createPicture,
    speak: (words) => callPython("speak_text", words),
    retry: () => lastQuestion && sendMessage(lastQuestion),
  });
  elements.messages.append(element);
  elements.messages.scrollTop = elements.messages.scrollHeight;
  return element;
}

// Старые карточки с вопросами закрываются, когда пользователь отвечает как-то иначе.
function closeQuestions() {
  for (const card of elements.messages.querySelectorAll(".question-card:not(.answered)")) {
    card.classList.add("answered");
    for (const control of card.querySelectorAll("button, input")) control.disabled = true;
  }
}

// ---------- Чаты ----------

let chats = [];
let currentChat = null;

async function refreshChats() {
  const result = await callPython("get_chats");
  if (!result) return;
  chats = result.chats ?? [];
  currentChat = result.current ?? null;
  const chat = chats.find((item) => item.id === currentChat);
  getElement("chat-title").textContent = chat?.title ?? "Новый чат";
  renderChatList(getElement("chat-list"), chats, currentChat, getElement("chat-search").value, {
    open: openChat, rename: renameChat, remove: removeChat,
  });
}

function showChatDrawer(isOpen) {
  document.body.classList.toggle("chats-open", isOpen);
  getElement("show-chats").setAttribute("aria-expanded", String(isOpen));
  if (isOpen) getElement("chat-search").focus();
}

// Индикатор «печатает»: портрет JARVIS и три точки, пока ждём ответ.
function showTyping(isShown) {
  elements.messages.querySelector(".message-typing")?.remove();
  if (!isShown) return;
  const typing = document.createElement("div");
  typing.className = "message message-assistant message-typing";
  const face = document.createElement("img");
  face.className = "message-face";
  face.alt = "";
  showPortrait(face, JARVIS_PORTRAIT_ID);
  const dots = document.createElement("span");
  dots.className = "typing-dots";
  dots.setAttribute("aria-label", "Джарвис думает");
  dots.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));
  typing.append(face, dots);
  elements.messages.append(typing);
  elements.messages.scrollTop = elements.messages.scrollHeight;
}

// Разделитель дня между сообщениями: «Сегодня», «Вчера» или дата.
function addDaySeparator(iso, previousIso) {
  const day = (value) => new Date(value).toDateString();
  if (previousIso && day(iso) === day(previousIso)) return;
  const separator = document.createElement("p");
  separator.className = "day-separator";
  const date = new Date(iso);
  const days = Math.round((new Date(new Date().toDateString()) - new Date(date.toDateString())) / 86400000);
  separator.textContent = days === 0 ? "Сегодня" : days === 1 ? "Вчера"
    : date.toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
  elements.messages.append(separator);
}

// Предыдущий вопрос пользователя: «Повторить» отправляет его ещё раз.
let lastQuestion = "";

// isShown: переключиться ли на разговор. При запуске окно остаётся на главной.
async function openChat(chatId, isShown = true) {
  if (activity.requests > 0) return;
  const chat = await callPython("open_chat", chatId);
  if (!chat) return;
  elements.messages.replaceChildren();
  getElement("chat-ideas").hidden = chat.messages.length > 0;
  chat.messages.forEach((message, index) => {
    addDaySeparator(message.time, chat.messages[index - 1]?.time);
    if (message.author === "user") lastQuestion = message.text;
    const element = addMessage(message.author, message.text, message.pictures, message);
    if (message.author !== "assistant" || !element) return;
    // Ответить можно только на последний вопрос: на старые Джарвис уже не ждёт ответа.
    const isLast = index === chat.messages.length - 1;
    const card = renderQuestion(message, { answer: sendMessage, setup: openAiSettings, isActive: isLast });
    if (card) element.querySelector(".message-body").insertBefore(card, element.querySelector(".message-meta"));
  });
  showChatDrawer(false);
  if (isShown) showView("chat");
  await refreshChats();
}

async function startNewChat() {
  if (activity.requests > 0) return;
  await callPython("new_chat");
  elements.messages.replaceChildren();
  getElement("chat-ideas").hidden = false;
  showChatDrawer(false);
  showView("chat");
  await refreshChats();
  elements.input.focus();
}

async function renameChat(chatId, title) {
  await callPython("rename_chat", chatId, title);
  await refreshChats();
}

async function removeChat(chatId) {
  const wasCurrent = chatId === currentChat;
  await callPython("delete_chat", chatId);
  if (wasCurrent) {
    elements.messages.replaceChildren();
    getElement("chat-ideas").hidden = false;
  }
  await refreshChats();
}

// Поле ввода растёт вместе с текстом, но не выше шести строк.
function resizeInput() {
  elements.input.style.height = "auto";
  elements.input.style.height = `${Math.min(elements.input.scrollHeight, 168)}px`;
}

function setUpChats() {
  elements.input.addEventListener("input", resizeInput);
  elements.input.addEventListener("keydown", (event) => {
    // Enter отправляет, Shift+Enter переносит строку. Меню функций обрабатывает Enter само.
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    if (!getElement("tools-menu").hidden) return;
    event.preventDefault();
    elements.form.requestSubmit();
  });
  elements.messages.addEventListener("scroll", () => {
    const { scrollTop, scrollHeight, clientHeight } = elements.messages;
    getElement("to-bottom").hidden = scrollHeight - scrollTop - clientHeight < 240;
  });
  getElement("to-bottom").addEventListener("click", () => {
    elements.messages.scrollTo({ top: elements.messages.scrollHeight, behavior: "smooth" });
  });
  getElement("chat-title").addEventListener("click", () => {
    if (currentChat === null) return;
    const title = getElement("chat-title");
    const field = document.createElement("input");
    field.className = "chat-title-edit";
    field.value = title.textContent;
    field.maxLength = 60;
    field.setAttribute("aria-label", "Название чата");
    title.replaceWith(field);
    field.focus();
    field.select();
    let isDone = false;
    const finish = async (isSaved) => {
      if (isDone) return;
      isDone = true;
      field.replaceWith(title);
      if (isSaved && field.value.trim() && field.value.trim() !== title.textContent) {
        await renameChat(currentChat, field.value.trim());
      }
    };
    field.addEventListener("keydown", (event) => {
      if (event.key === "Enter") finish(true);
      if (event.key === "Escape") finish(false);
    });
    field.addEventListener("blur", () => finish(true));
  });
  getElement("new-chat").addEventListener("click", startNewChat);
  getElement("show-chats").addEventListener("click",
    () => showChatDrawer(!document.body.classList.contains("chats-open")));
  getElement("chat-search").addEventListener("input", () => renderChatList(
    getElement("chat-list"), chats, currentChat, getElement("chat-search").value,
    { open: openChat, rename: renameChat, remove: removeChat }));
  getElement("chat-drawer").addEventListener("keydown", (event) => {
    if (event.key === "Escape") showChatDrawer(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey && event.code === "KeyN" && !document.querySelector("dialog[open]")) {
      event.preventDefault();
      startNewChat();
    }
  });
  setUpTools(elements.input, getElement("tools-menu"), getElement("tools-button"), completeRequest);
}

// ---------- Картинки к сообщению ----------

function showAttachments() {
  const items = attachedPictures.map((picture) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "attachment";
    button.title = "Убрать картинку";
    button.setAttribute("aria-label", `Убрать картинку: ${picture.title}`);
    const image = document.createElement("img");
    image.src = picture.image;
    image.alt = "";
    button.append(image);
    button.addEventListener("click", () => {
      attachedPictures = attachedPictures.filter((item) => item !== picture);
      showAttachments();
    });
    return button;
  });
  elements.attachments.replaceChildren(...items);
  elements.attachments.hidden = !items.length;
  elements.attachmentHint.hidden = !items.length;
}

function readAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(",") + 1));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

async function attachFiles(files) {
  const pictures = [...files].filter((file) => file.type.startsWith("image/"));
  if (!activity.isReady) return;
  if (!pictures.length) {
    if (files.length) showNotice("Сюда можно добавить только картинки.");
    return;
  }
  for (const file of pictures) {
    if (attachedPictures.length + loadingPictures >= MAX_PICTURES) {
      showNotice(`К сообщению можно добавить до ${MAX_PICTURES} картинок.`);
      break;
    }
    if (file.size > MAX_PICTURE_BYTES) {
      showNotice("Картинка больше 15 МБ.");
      continue;
    }
    loadingPictures += 1;
    elements.send.disabled = true;
    try {
      const picture = await callPython("attach_picture", file.name, await readAsBase64(file));
      if (picture) attachedPictures.push(picture);
    } catch {
      showNotice(`Файл «${file.name}» не прочитан. Возможно, его переместили, удалили или он занят.`);
    }
    loadingPictures -= 1;
    elements.send.disabled = loadingPictures > 0 || activity.requests > 0;
    showAttachments();
  }
  elements.input.focus();
}

function setUpAttachments() {
  elements.attach.addEventListener("click", () => elements.pictureInput.click());
  elements.pictureInput.addEventListener("change", async () => {
    const files = [...elements.pictureInput.files];
    // Иначе одну и ту же картинку нельзя будет выбрать второй раз.
    elements.pictureInput.value = "";
    await attachFiles(files);
  });
  document.addEventListener("paste", (event) => {
    const files = event.clipboardData?.files ?? [];
    if (!files.length) return;
    event.preventDefault();
    attachFiles(files);
  });
  // Без этого окно открыло бы перетащенный файл вместо Джарвиса.
  document.addEventListener("dragover", (event) => event.preventDefault());
  document.addEventListener("drop", (event) => {
    event.preventDefault();
    attachFiles(event.dataTransfer?.files ?? []);
  });
}

function showReply(reply) {
  closeQuestions();
  showTyping(false);
  const element = addMessage("assistant", reply.text, reply.pictures, { details: reply.details, animate: true });
  const card = renderQuestion(reply, { answer: sendMessage, setup: openAiSettings });
  if (element && card) {
    element.querySelector(".message-body").insertBefore(card, element.querySelector(".message-meta"));
  }
  elements.messages.scrollTop = elements.messages.scrollHeight;
}

async function sendMessage(text) {
  const message = text.trim();
  const pictures = attachedPictures;
  if (!message && !pictures.length) return;
  if (!activity.isReady || loadingPictures > 0) return;
  if (activity.requests > 0) {
    // Текст остаётся в строке: его можно отправить, когда придёт ответ.
    showNotice("Джарвис ещё отвечает на прошлую просьбу. Отправьте эту, когда появится ответ.");
    return;
  }
  // Просьбу можно отправить из любого раздела, а ответ появится в разговоре.
  showView("chat");
  elements.input.value = "";
  attachedPictures = [];
  showAttachments();
  closeQuestions();
  if (!elements.messages.querySelector(".message")) addDaySeparator(new Date().toISOString());
  addMessage("user", message, pictures);
  lastQuestion = message;
  resizeInput();
  showTyping(true);

  activity.requests += 1;
  elements.send.disabled = true;
  updateMode();
  const reply = await callPython("send_message", message, pictures.map(({ id }) => id));
  activity.requests -= 1;
  elements.send.disabled = false;
  updateMode();

  showTyping(false);
  if (reply) {
    showReply(reply);
  } else if (!elements.input.value) {
    // Возвращаем текст и картинки, чтобы их не пришлось добавлять заново.
    elements.input.value = message;
    if (!attachedPictures.length) attachedPictures = pictures;
    showAttachments();
  }
  await Promise.all([refreshState(), refreshChats()]);
}

// ---------- Разделы ----------

// Начало просьбы появляется в строке команд, и её остаётся дописать.
function completeRequest(template) {
  elements.input.value = template;
  elements.input.focus();
  elements.input.setSelectionRange(template.length, template.length);
}

function showSettingsPage(name) {
  for (const button of document.querySelectorAll("[data-page]")) {
    button.setAttribute("aria-pressed", String(button.dataset.page === name));
  }
  for (const page of document.querySelectorAll("[data-page-content]")) {
    page.hidden = page.dataset.pageContent !== name;
  }
}

function showView(name) {
  for (const button of document.querySelectorAll("[data-view]")) {
    const isCurrent = button.dataset.view === name;
    if (isCurrent) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
    getElement(`view-${button.dataset.view}`).hidden = !isCurrent;
  }
  const isPlaying = name === "games" && !getElement("game-screen").hidden;
  document.body.classList.toggle("playing", isPlaying);
  memoryMap.showLabels = name === "memory";
  if (name === "chat") elements.messages.scrollTop = elements.messages.scrollHeight;
  if (name === "chat" || name === "home") elements.input.focus();
}

// ---------- Игры ----------

function openGame(name) {
  const game = games.find((item) => item.id === name);
  // В адрес попадают только названия из списка Python.
  if (!game) return;
  const screen = getElement("game-screen");
  if (currentGame !== name) {
    screen.querySelector("iframe")?.remove();
    const frame = document.createElement("iframe");
    frame.title = game.title;
    frame.src = `games/${game.id}.html`;
    // Иначе нажатия клавиш попадут не в игру, а в окно Джарвиса.
    frame.addEventListener("load", () => {
      frame.contentDocument.documentElement.dataset.theme = shownTheme;
      frame.contentWindow.focus();
    });
    screen.append(frame);
    currentGame = name;
  }
  getElement("game-list").hidden = true;
  screen.hidden = false;
  showView("games");
}

function closeGame() {
  getElement("game-screen").hidden = true;
  getElement("game-list").hidden = false;
  showView("games");
  document.querySelector(`[data-game="${currentGame}"]`)?.focus();
  showCurrentGame();
}

// Подсказывает, какую партию можно продолжить.
function showCurrentGame() {
  for (const card of document.querySelectorAll("[data-game]")) {
    const isCurrent = card.dataset.game === currentGame;
    card.classList.toggle("current", isCurrent);
    card.querySelector("small").textContent = isCurrent ? "Продолжить"
      : card.dataset.record || card.dataset.description;
  }
}

// Короткая строка о результатах игры. Пустая, если в игру ещё не играли.
function describeRecord(id, data) {
  if (!data || typeof data !== "object") return "";
  if (data.saved) return "Есть незаконченная партия";
  if (id === "pomodoro") {
    const today = new Date();
    const key = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
    const minutes = (data.extra?.log ?? []).filter((item) => item.day === key)
      .reduce((sum, item) => sum + item.minutes, 0);
    return minutes ? `Сегодня занимались ${minutes} мин` : "";
  }
  const scores = Object.values(data.scores ?? {});
  const wins = scores.reduce((sum, score) => sum + (score.wins ?? 0), 0);
  const played = scores.reduce((sum, score) => sum + (score.wins ?? 0) + (score.losses ?? 0) + (score.draws ?? 0), 0);
  if (!played) return "";
  const streak = Math.max(...scores.map((score) => score.bestStreak ?? 0));
  return `Побед: ${wins} из ${played}${streak > 1 ? `, лучшая серия ${streak}` : ""}`;
}

async function showGameRecords() {
  const data = await callPython("get_game_data");
  if (!data) return;
  for (const card of document.querySelectorAll("#game-cards [data-game]")) {
    card.dataset.record = describeRecord(card.dataset.game, data[card.dataset.game]);
    card.classList.toggle("unfinished", Boolean(data[card.dataset.game]?.saved));
  }
  showCurrentGame();
  const titles = Object.fromEntries(games.map((game) => [game.id, game.title]));
  const summary = summarize(data, titles);
  showTodayExtras(getElement("today-extra"), summary, titles, openGame);
  showFocus(getElement("focus-strip"), summary, openGame);
  // Карточка итогов создаётся здесь и стоит последней среди афиш игр.
  let card = getElement("game-cards").querySelector(".game-summary");
  if (!card) {
    card = document.createElement("section");
    card.className = "game-summary glass";
    getElement("game-cards").append(card);
  }
  showGameSummary(card, summary, titles, openGame);
}

// Страницы игр обращаются к Джарвису через этот объект: рекорды хранит Python.
window.jarvisGames = {
  load: () => callPython("get_game_data"),
  save: (name, value) => callPython("save_game_data", name, value),
  agent: () => ({ id: settings.voice ?? "recordings", name: getAgent(settings.voice).name }),
  tasks: () => [...openTasks],
  changed: () => {
    clearTimeout(gameRecordsTimer);
    gameRecordsTimer = setTimeout(showGameRecords, 600);
  },
};
let gameRecordsTimer = 0;

// Примеры просьб в пустом разговоре. Нажатие ставит просьбу в строку, её можно поправить.
function showChatIdeas() {
  const icons = ["slides", "picture", "tasks", "graph", "weather", "pomodoro"];
  getElement("chat-idea-list").replaceChildren(...REQUEST_EXAMPLES.map((text, index) => {
    const button = document.createElement("button");
    button.type = "button";
    const title = document.createElement("span");
    title.textContent = text;
    button.append(createAppIcon(icons[index]), title);
    button.addEventListener("click", () => {
      elements.input.value = text;
      elements.input.focus();
    });
    return button;
  }));
}

async function setUpGames() {
  getElement("close-game").addEventListener("click", closeGame);
  const pages = await callPython("get_games");
  if (!Array.isArray(pages)) return;
  games = pages;
  showCounts({ games: games.length });
  getElement("game-cards").replaceChildren(...games.map((game) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "game-card";
    card.dataset.game = game.id;
    card.dataset.description = game.description;
    const title = document.createElement("strong");
    title.textContent = game.title;
    const description = document.createElement("small");
    description.textContent = game.description;
    // Афиша — настоящий кадр из игры. Его делают снимком самой игры.
    const poster = document.createElement("img");
    poster.className = "game-poster";
    poster.src = `images/games/${game.id}.webp`;
    poster.alt = "";
    poster.addEventListener("error", () => { poster.hidden = true; });
    const text = document.createElement("span");
    text.className = "game-text";
    text.append(title, description);
    card.append(poster, createAppIcon(game.id), text);
    card.addEventListener("click", () => openGame(game.id));
    return card;
  }));
  await showGameRecords();
}

function openAiSettings() {
  showView("settings");
  showSettingsPage("brain");
  getElement("brain-details").open = true;
  elements.provider.focus({ preventScroll: true });
}

function showMemoryItem(key) {
  showView("memory");
  for (const item of document.querySelectorAll("#view-memory li")) {
    const isSelected = item.dataset.key === key;
    item.classList.toggle("highlighted", isSelected);
    if (isSelected) item.scrollIntoView({ block: "center" });
  }
}

// items — записи { key, title, details, remove, done, toggle }. remove удаляет запись,
// а toggle отмечает дело выполненным. У остальных записей done и toggle нет.
function renderList(id, items, emptyText) {
  const rows = items.map(({ key, title, details, remove, done, toggle }) => {
    const row = document.createElement("li");
    row.dataset.key = key;
    if (toggle) {
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = done;
      checkbox.setAttribute("aria-label", `Выполнено: ${title}`);
      checkbox.addEventListener("change", async () => {
        checkbox.disabled = true;
        await toggle(checkbox.checked);
        await refreshState();
      });
      row.classList.toggle("done", done);
      row.append(checkbox);
    }
    const text = document.createElement("span");
    text.textContent = title;
    if (details) {
      const small = document.createElement("small");
      small.textContent = details;
      text.append(small);
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = "delete-button";
    button.title = "Удалить";
    button.append(createIcon("delete"));
    button.setAttribute("aria-label", `Удалить: ${title}`);
    button.addEventListener("click", async () => {
      button.disabled = true;
      await remove();
      await refreshState();
    });
    row.append(text, button);
    return row;
  });

  if (!rows.length) {
    const row = document.createElement("li");
    row.className = "empty";
    row.textContent = emptyText;
    rows.push(row);
  }
  getElement(id).replaceChildren(...rows);
}

function capitalize(text) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

async function refreshState() {
  const state = await callPython("get_state");
  if (!state?.settings) return;

  const facts = state.facts.map((fact) => ({
    key: `fact:${fact.text}`,
    title: capitalize(fact.text),
    remove: () => callPython("delete_fact", fact.id),
  }));
  const interests = state.interests.map((interest) => ({
    key: `interest:${interest.title}`,
    title: capitalize(interest.title),
    details: `Сколько раз обсуждали: ${interest.count}`,
    remove: () => callPython("delete_interest", interest.title),
  }));
  const commands = state.commands.map((command) => ({
    key: `command:${command.title}`,
    title: `«${command.title}»`,
    details: command.actions,
    remove: () => callPython("delete_command", command.title),
  }));

  showMemory(state, {
    edit: async (factId, text) => {
      await callPython("edit_fact", factId, text);
      await refreshState();
    },
    remove: async (item) => {
      const actions = {
        fact: () => callPython("delete_fact", item.id), topic: () => callPython("delete_interest", item.id),
        command: () => callPython("delete_command", item.id), chat: () => callPython("delete_chat", item.id),
      };
      await actions[item.kind]();
      await Promise.all([refreshState(), refreshChats()]);
    },
    openChat: (chatId) => openChat(chatId),
    addKind: async (kind, text) => {
      await callPython("add_fact_of_kind", kind, text);
      await refreshState();
    },
  });
  openTasks = state.tasks.filter((task) => !task.done).map((task) => task.text);
  const tasks = state.tasks.map((task) => ({
    key: `task:${task.id}`,
    title: capitalize(task.text),
    done: task.done,
    toggle: (isDone) => callPython("set_task_done", task.id, isDone),
    remove: () => callPython("delete_task", task.id),
  }));
  const doneTasks = tasks.filter(({ done }) => done);
  renderList(
    "tasks", tasks.filter(({ done }) => !done),
    doneTasks.length ? "Всё сделано!" : "Список пуст. Добавьте первое дело выше.",
  );
  renderList("tasks-done", doneTasks, "");
  getElement("done-tasks").hidden = !doneTasks.length;
  renderList("reminders", state.reminders.map((reminder) => ({
    key: `reminder:${reminder.id}`,
    title: capitalize(reminder.text),
    details: capitalize(reminder.time),
    remove: () => callPython("delete_reminder", reminder.id),
  })), "Напоминаний нет. Напишите, о чём напомнить, и выберите время.");
  renderList("notes", state.notes.map((note) => ({
    key: `note:${note.id}`,
    title: capitalize(note.text),
    remove: () => callPython("delete_note", note.id),
  })), "Заметок нет. Запишите первую выше.");

  showToday(state);
  showCounts({
    memory: facts.length + interests.length + commands.length,
    tasks: state.tasks.filter(({ done }) => !done).length + state.reminders.length,
    "tasks-open": state.tasks.length - doneTasks.length, "tasks-done": doneTasks.length,
    reminders: state.reminders.length, notes: state.notes.length, facts: facts.length,
    interests: interests.length, commands: commands.length,
  });
  memoryMap.setItems(
    [...facts, ...interests, ...commands].map(({ key, title }) => ({ key, text: title })),
  );
  saveVoices(state.voices, state.recordingsVoice);
  applySettings(state.settings);
}

// ---------- Настройки ----------

function saveVoices(newVoices, newRecordingsVoice) {
  recordingsVoice = newRecordingsVoice;
  voices = newVoices.map(({ id, title, description }) => (
    { id, title: `${title}: ${description.toLowerCase()}` }));
}

// Для ответов без записи подходит любой голос или тишина.
function getVoiceChoices(setting) {
  return setting === "voice"
    ? [{ id: recordingsVoice, title: "Голос Джарвиса из Fish Audio" }, ...voices]
    : [...voices, { id: "none", title: "Показывать только текст" }];
}

function showChosenAgents() {
  for (const [setting, prefix] of [["voice", "voice"], ["other_voice", "other-voice"]]) {
    const voiceId = settings[setting];
    const voice = getVoiceChoices(setting).find(({ id }) => id === voiceId);
    for (const name of document.querySelectorAll(`[data-agent-name="${setting}"]`)) {
      name.textContent = getJarvisAppearance().name;
    }
    for (const image of document.querySelectorAll(`[data-portrait="${setting}"]`)) {
      if (image.dataset.agentId !== JARVIS_PORTRAIT_ID) {
        showPortrait(image, JARVIS_PORTRAIT_ID);
      }
    }
    getElement(`${prefix}-title`).textContent = voice?.title ?? "";
  }
}

// Во время заставки видеокарта занята ею, поэтому агента готовим до или после неё.
function showLiveAgent() {
  if (settings.voice && !isIntroPlaying) return loadLiveAgent();
  return null;
}

// Всё, что появится сразу после заставки, готовим до неё. Тогда окно откроется плавно.
async function prepareHome() {
  await loadLiveAgent();
  orbPlace.update();
  orb.warmUp();
}

function loadLiveAgent() {
  return liveAgent.show(JARVIS_VISUAL_ID, getTheme(shownTheme));
}

function openAgents(setting) {
  if (!voicePicker) {
    voicePicker = new VoicePicker(getElement("agents"), {
      preview: (id) => callPython("preview_voice", id),
      stop: () => callPython("stop_speaking"),
    });
  }
  let chosen = settings[setting];
  voicePicker.open({
    title: setting === "voice"
      ? "Выберите голос Джарвиса"
      : "Выберите голос для ответов без записи",
    voices: getVoiceChoices(setting),
    selected: settings[setting],
    select: async (id) => {
      const updated = await callPython("change_setting", setting, id);
      if (updated) {
        chosen = id;
        applySettings(updated);
      }
      return chosen === id;
    },
  });
}

async function changeTheme(name) {
  showTheme(name);
  await changeSetting("theme", name);
}

function showTheme(name) {
  applyTheme(name);
  for (const card of document.querySelectorAll("[data-theme-choice]")) {
    card.setAttribute("aria-checked", String(card.dataset.themeChoice === name));
  }
  if (name === shownTheme) return;
  shownTheme = name;
  orb.setTheme(getTheme(name));
  // Открытая игра меняет цвета вместе с окном, и партия не прерывается.
  const game = document.querySelector("#game-screen iframe")?.contentDocument;
  if (game) game.documentElement.dataset.theme = name;
}

// Карточки тем нужны и в настройках, и в знакомстве.
function createThemeCards() {
  for (const container of document.querySelectorAll("[data-themes]")) {
    container.replaceChildren(...Object.entries(THEMES).map(([name, theme]) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "theme-card";
      // Карточка показывает цвета своей темы, даже если выбрана другая.
      card.dataset.theme = name;
      card.dataset.themeChoice = name;
      card.setAttribute("role", "radio");
      card.setAttribute("aria-checked", "false");
      const sample = document.createElement("span");
      sample.className = "theme-sample";
      if (container.classList.contains("theme-doors")) {
        const image = document.createElement("img");
        image.alt = "";
        showPortrait(image, THEME_AGENTS[name]);
        sample.append(image);
      }
      const title = document.createElement("strong");
      title.textContent = theme.title;
      const description = document.createElement("small");
      description.textContent = theme.description;
      card.append(sample, title, description);
      card.addEventListener("click", () => changeTheme(name));
      return card;
    }));
  }
}

async function replayIntro() {
  await callPython("stop_speaking");
  await intro.play(getTheme(settings.theme), { hasSound: settings.sounds_enabled });
  orb.assemble();
}

async function saveFishVoice() {
  const keyInput = getElement("fish-key");
  const updated = await callPython(
    "save_fish_voice", keyInput.value.trim(), getElement("fish-voice").value.trim());
  if (!updated) return;
  keyInput.value = "";
  applySettings(updated);
  showNotice("Голос сохранён. Теперь проверьте и выберите голос «Волна».");
}

async function checkFishVoice() {
  const button = getElement("check-fish");
  button.disabled = true;
  button.textContent = "Проверяю…";
  const report = await callPython("check_fish_voice");
  if (report) showNotice(report.text);
  button.textContent = "Проверить голос";
  button.disabled = false;
}

// Коротко показывает, какой ИИ отвечает и слушает ли Джарвис.
function showConnections() {
  const brain = settings.brain_enabled
    ? elements.provider.querySelector(`option[value="${settings.brain_provider}"]`) : null;
  const title = brain?.dataset.title ?? brain?.textContent ?? "Без облачного ИИ";
  const name = title.split(" (")[0];
  for (const id of ["brain-name", "stage-brain", "talk-brain"]) getElement(id).textContent = name;
  const isListening = settings.microphone_enabled;
  const microphone = getElement("stage-microphone");
  microphone.textContent = isListening ? "Микрофон включён" : "Микрофон выключен";
  microphone.closest(".chip").dataset.light = isListening ? "on" : "off";
}

function applySettings(newSettings) {
  settings = newSettings;
  for (const input of document.querySelectorAll("[data-setting]")) {
    input.checked = settings[input.dataset.setting];
  }
  for (const select of document.querySelectorAll("[data-choice]")) {
    select.value = settings[select.dataset.choice];
  }
  showChoices();
  for (const element of document.querySelectorAll("[data-recordings]")) {
    element.hidden = settings.voice !== "recordings";
  }
  showTheme(settings.theme);
  showChosenAgents();
  showLiveAgent();
  const fishInput = getElement("fish-voice");
  if (document.activeElement !== fishInput) {
    fishInput.value = settings.fish_voice ? `https://fish.audio/m/${settings.fish_voice}` : "";
  }
  getElement("fish-key").placeholder = settings.has_fish_key ? "Ключ сохранён" : "Свой ключ, если нужен";
  const wakeInput = getElement("wake-word");
  if (document.activeElement !== wakeInput) wakeInput.value = capitalize(settings.wake_word ?? "");
  getElement("delete-fish").hidden = !settings.has_fish_key;
  getElement("gigachat-hint").hidden = settings.brain_provider !== "gigachat";
  const isMicrophoneOn = settings.microphone_enabled;
  const microphoneLabel = isMicrophoneOn ? "Выключить микрофон" : "Включить микрофон";
  elements.microphone.setAttribute("aria-pressed", String(isMicrophoneOn));
  elements.microphone.setAttribute("aria-label", microphoneLabel);
  elements.microphone.title = microphoneLabel;
  if (!isMicrophoneOn) {
    activity.isListening = false;
    microphoneLevel = 0;
    elements.heardText.textContent = "";
  }
  elements.brainStatus.textContent = settings.brain_status;
  // В готовой программе есть не все сервисы.
  const serviceIds = settings.services.map(({ id }) => id);
  for (const option of elements.provider.querySelectorAll("option")) {
    if (!serviceIds.includes(option.value)) option.remove();
  }
  for (const { id, status } of settings.services) {
    // Название берём из HTML один раз, чтобы пояснение не повторялось.
    const option = elements.provider.querySelector(`option[value="${id}"]`);
    option.dataset.title ??= option.textContent;
    option.textContent = `${option.dataset.title}: ${status}`;
  }
  showCustomProviders(settings);
  showConnections();
  const hasKey = settings.api_keys[settings.brain_provider];
  elements.keyLabel.textContent = `Ключ ${PROVIDER_TITLES[settings.brain_provider]}`;
  elements.keyInput.placeholder = hasKey ? "Ключ сохранён" : "Вставьте ключ";
  elements.deleteKey.hidden = !hasKey;
  elements.folderField.hidden = settings.brain_provider !== "yandex";
  // Не меняем поле, пока пользователь в нём печатает.
  if (document.activeElement !== elements.folderInput) {
    elements.folderInput.value = settings.yandex_folder;
  }
  updateMode();
}

async function changeSetting(name, value) {
  const updatedSettings = await callPython("change_setting", name, value);
  // Если сохранить не удалось, возвращаем переключатель в прежнее положение.
  applySettings(updatedSettings ?? settings);
}

async function saveApiKey(apiKey) {
  const updatedSettings = await callPython("save_api_key", settings.brain_provider, apiKey);
  if (!updatedSettings) return;
  elements.keyInput.value = "";
  applySettings(updatedSettings);
  showNotice(apiKey ? "Ключ сохранён." : "Ключ удалён.");
}

async function importApiKey() {
  const result = await callPython("import_api_key", settings.brain_provider);
  if (!result || result.cancelled) return;
  elements.keyInput.value = "";
  applySettings(result);
  showNotice("Ключ сохранён. Теперь удалите файл с ключом и проверьте связь.");
}

async function checkBrain() {
  elements.checkBrain.disabled = true;
  elements.checkBrain.textContent = "Проверяю…";
  const report = await callPython("check_brain");
  if (report) {
    showNotice(report.text);
    elements.brainStatus.textContent = report.text;
  }
  elements.checkBrain.textContent = "Проверить связь";
  elements.checkBrain.disabled = false;
}

// ---------- События от Python ----------

const eventHandlers = {
  speech_start({ levels }) {
    speech = { levels, startedAt: performance.now() };
    activity.isSpeaking = true;
    updateMode();
  },
  speech_end() {
    speech = null;
    activity.isSpeaking = false;
    updateMode();
  },
  open_page({ name }) {
    openGame(name);
  },
  recording({ kind }) {
    const titles = { screen: "● Идёт запись экрана", voice: "● Идёт запись голоса" };
    elements.recording.textContent = titles[kind] ?? "";
    elements.recording.hidden = !kind;
    elements.stopRecording.hidden = !kind;
    elements.stopRecording.disabled = false;
  },
  microphone_level({ level }) {
    microphoneLevel = level;
  },
  hearing({ text, waiting }) {
    // Событие могло прийти уже после выключения микрофона.
    if (!settings.microphone_enabled) return;
    activity.isListening = waiting || Boolean(text);
    elements.heardText.textContent = text;
    updateMode();
  },
  thinking({ question }) {
    if (question) addMessage("user", question);
    showTyping(true);
    activity.requests += 1;
    activity.isListening = false;
    elements.heardText.textContent = "";
    updateMode();
  },
  async voice_message({ question, reply }) {
    activity.requests = Math.max(0, activity.requests - 1);
    showReply(reply);
    updateMode();
    if (!getElement("view-home").hidden) showView("chat");
    await Promise.all([refreshState(), refreshChats()]);
  },
  async reminder({ text }) {
    addMessage("assistant", text);
    showNotice(text);
    await refreshState();
  },
  microphone_error({ text }) {
    applySettings({ ...settings, microphone_enabled: false });
    showNotice(text);
  },
};

window.receiveEvent = (event) => eventHandlers[event.type]?.(event);

// ---------- Анимация ----------

function getSoundLevel(now) {
  if (speech) {
    const position = Math.floor(((now - speech.startedAt) / 1000) * LEVELS_PER_SECOND);
    return speech.levels[position] ?? 0;
  }
  return activity.isListening ? microphoneLevel : 0;
}

let previousFrameTime = performance.now();
// Пока идёт заставка, сферу не видно, и видеокарта занята только шлемом.
let isIntroPlaying = true;

function drawFrame(now) {
  // После паузы кадр может длиться минуты. Ограничиваем его, чтобы сфера не дёргалась.
  const deltaSeconds = Math.min((now - previousFrameTime) / 1000, MAX_FRAME_SECONDS);
  previousFrameTime = now;
  requestAnimationFrame(drawFrame);
  // Во время заставки и диалога выбора голоса сферу не видно.
  if (isIntroPlaying || getElement("agents").open) return;
  orbPlace.update();
  orb.setLevel(getSoundLevel(now));
  orb.update(deltaSeconds);
  orb.draw();
  memoryMap.draw(orb, deltaSeconds);
  liveAgent.update(deltaSeconds, getSoundLevel(now), getMode());
}

// ---------- Быстрые команды ----------

function getPaletteItems() {
  const sections = [...document.querySelectorAll(".navigation [data-view]")].map((button) => ({
    group: "Разделы", title: button.querySelector("span").textContent, icon: button.dataset.view,
    words: "открыть раздел", run: () => showView(button.dataset.view),
  }));
  const requests = REQUEST_EXAMPLES.map((title) => ({
    group: "Попросить Джарвиса", title, icon: "spark", run: () => askJarvis(title),
  }));
  const themes = Object.entries(THEMES).map(([name, theme]) => ({
    group: "Темы", title: theme.title, icon: "theme", words: "тема цвет оформление",
    hint: name === settings.theme ? "выбрана" : "", run: () => changeTheme(name),
  }));
  const actions = [
    { title: "Настроить голос JARVIS", icon: "agent", words: "голос озвучивание", run: () => openAgents("voice") },
    { title: "Показать заставку", icon: "helmet", words: "шлем маска", run: replayIntro },
    {
      title: settings.microphone_enabled ? "Выключить микрофон" : "Включить микрофон",
      icon: "microphone", words: "слушать голос",
      run: () => changeSetting("microphone_enabled", !settings.microphone_enabled),
    },
    {
      title: "Открыть папку с файлами", icon: "folder", words: "документы",
      run: () => callPython("open_documents"),
    },
  ].map((item) => ({ group: "Действия", ...item }));
  const gameItems = games.map((game) => ({
    group: "Игры", title: game.title, hint: game.description, icon: game.id,
    words: "играть", run: () => openGame(game.id),
  }));
  return [...sections, ...actions, ...requests, ...themes, ...gameItems];
}

function askJarvis(text) {
  showView("chat");
  sendMessage(text);
}

// ---------- Запуск ----------

const palette = new CommandPalette(getElement("palette"), {
  getItems: getPaletteItems, ask: askJarvis,
});
const welcome = new Welcome(getElement("welcome"), {
  examples: WELCOME_EXAMPLES,
  ask: askJarvis,
  openAgents: () => openAgents("voice"),
  onFinish: () => changeSetting("welcome_shown", true),
});

function addDesignListeners() {
  createThemeCards();
  setUpHome(completeRequest);
  showChatIdeas();
  createChoices();
  new Planner(async (name, ...values) => {
    const isSaved = Boolean(await callPython(name, ...values));
    if (isSaved) await refreshState();
    return isSaved;
  });
  for (const place of document.querySelectorAll("[data-app-icon]")) {
    place.replaceWith(createAppIcon(place.dataset.appIcon));
  }
  for (const button of document.querySelectorAll("[data-template]")) {
    button.addEventListener("click", () => completeRequest(button.dataset.template));
  }
  for (const button of document.querySelectorAll("[data-page]")) {
    button.addEventListener("click", () => showSettingsPage(button.dataset.page));
  }
  for (const button of document.querySelectorAll("[data-open-view]")) {
    button.addEventListener("click", () => showView(button.dataset.openView));
  }
  for (const card of document.querySelectorAll("[data-choose-agent]")) {
    card.addEventListener("click", () => openAgents(card.dataset.chooseAgent));
  }
  getElement("open-palette").addEventListener("click", () => palette.open());
  getElement("replay-intro").addEventListener("click", replayIntro);
  setUpCustomProviders(callPython, applySettings, showNotice);
  getElement("wake-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const word = getElement("wake-word").value.trim();
    const updated = await callPython("change_setting", "wake_word", word.toLowerCase());
    if (!updated) return;
    applySettings(updated);
    updateMode();
    showNotice(`Теперь я откликаюсь на «${capitalize(updated.wake_word)}».`);
  });
  getElement("fish-form").addEventListener("submit", (event) => {
    event.preventDefault();
    saveFishVoice();
  });
  getElement("check-fish").addEventListener("click", checkFishVoice);
  getElement("delete-fish").addEventListener("click", async () => {
    const updated = await callPython("delete_fish_key");
    if (!updated) return;
    applySettings(updated);
    showNotice("Ключ Fish Audio удалён.");
  });
}

function addEventListeners() {
  elements.form.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage(elements.input.value);
    resizeInput();
  });
  elements.microphone.addEventListener("click", () => {
    changeSetting("microphone_enabled", !settings.microphone_enabled);
  });
  elements.stopRecording.addEventListener("click", async () => {
    elements.stopRecording.disabled = true;
    const result = await callPython("stop_recording");
    elements.stopRecording.disabled = false;
    if (result) showNotice(`Запись сохранена: ${result.name}`);
  });
  elements.cancelTask.addEventListener("click", () => {
    elements.cancelTask.disabled = true;
    showNotice("Остановлюсь после текущего действия.");
    callPython("cancel_task");
  });
  elements.stopSpeaking.addEventListener("click", () => callPython("stop_speaking"));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && activity.isSpeaking) callPython("stop_speaking");
  });
  for (const button of document.querySelectorAll("[data-view]")) {
    button.addEventListener("click", () => showView(button.dataset.view));
  }
  for (const input of document.querySelectorAll("[data-setting]")) {
    input.addEventListener("change", () => changeSetting(input.dataset.setting, input.checked));
  }
  addDesignListeners();
  for (const select of document.querySelectorAll("[data-choice]")) {
    select.addEventListener("change", () => {
      // Иначе ключ одного сервиса можно случайно сохранить для другого.
      if (select.dataset.choice === "brain_provider") elements.keyInput.value = "";
      if (select.value === "coarena") {
        // Пока пользователь не согласится, остаётся прежний сервис.
        select.value = settings.brain_provider;
        elements.storageDialog.returnValue = "";
        elements.storageDialog.showModal();
        return;
      }
      changeSetting(select.dataset.choice, select.value);
    });
  }
  setUpAttachments();
  setUpChats();
  setUpMemorySearch();
  getElement("key-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const apiKey = elements.keyInput.value.trim();
    if (apiKey) saveApiKey(apiKey);
    else showNotice("Сначала вставьте ключ.");
  });
  elements.checkBrain.addEventListener("click", checkBrain);
  getElement("open-author").addEventListener("click", () => callPython("open_author_page"));
  getElement("import-key").addEventListener("click", importApiKey);
  elements.folderInput.addEventListener("change", () => {
    changeSetting("yandex_folder", elements.folderInput.value.trim());
  });
  elements.deleteKey.addEventListener("click", () => saveApiKey(""));
  getElement("open-documents").addEventListener("click", () => callPython("open_documents"));
  getElement("erase-memory").addEventListener("click", () => {
    // Иначе после Esc сохранится ответ с прошлого раза, и память сотрётся.
    elements.eraseDialog.returnValue = "";
    elements.eraseDialog.showModal();
  });
  elements.storageDialog.addEventListener("close", () => {
    if (elements.storageDialog.returnValue === "accept") {
      changeSetting("brain_provider", "coarena");
    }
  });
  elements.eraseDialog.addEventListener("close", async () => {
    if (elements.eraseDialog.returnValue !== "erase") return;
    if (await callPython("erase_memory")) {
      elements.messages.replaceChildren();
      await refreshChats();
      showNotice("Память стёрта.");
    }
    await refreshState();
  });
}

async function start() {
  if (activity.isReady) return;
  activity.isReady = true;
  await Promise.all([refreshState(), setUpGames()]);
  if (settings.intro_enabled && !orb.prefersLessMotion.matches) {
    // Сфера собирается, когда шлем уже раскрылся.
    await intro.play(getTheme(settings.theme), {
      hasSound: settings.sounds_enabled, prepare: prepareHome,
    });
    orb.assemble();
  } else {
    intro.hide();
  }
  isIntroPlaying = false;
  showLiveAgent();
  startDashboard(() => callPython("get_load"));
  if (settings.welcome_shown === false) await welcome.show();
  // Последний чат открывается сам: разговор продолжается после перезапуска.
  await refreshChats();
  if (currentChat !== null) await openChat(currentChat, false);
  const greeting = await callPython("get_greeting");
  if (greeting && currentChat === null) {
    const suggestions = [...greeting.suggestions, ...START_SUGGESTIONS].slice(0, 3);
    showReply({ ...greeting, suggestions });
  }
  updateMode();
  elements.input.focus();
  welcome.runChosen();
}

setUpWindowFrame();
addEventListeners();
requestAnimationFrame(drawFrame);
// Событие pywebviewready могло произойти раньше, чем загрузился этот файл.
if (window.pywebview?.api?.get_state) start();
else window.addEventListener("pywebviewready", start);
