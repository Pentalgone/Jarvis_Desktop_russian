// Общая основа игр: поле слева, панель справа, соперник, счёт, рекорды, звук и итог партии.
//
// Рекорды и незаконченные партии хранит Джарвис через окно-родителя. Если страницу открыли
// отдельно, они лежат в памяти браузера.

const host = (() => {
  try {
    return window.parent !== window ? window.parent.jarvisGames ?? null : null;
  } catch {
    return null;
  }
})();
const LOCAL_KEY = "jarvis-games";
const SAVE_DELAY = 400;
const DEFAULT_AGENT = { id: "recordings", name: "Джарвис" };

// Что говорит соперник. Обращение «сэр» есть только у Джарвиса.
const PHRASES = {
  start: ["Начнём.", "Я готов.", "Удачи. Она вам понадобится.", "Посмотрим, кто кого."],
  thinking: ["Думаю…", "Считаю варианты…", "Интересно…", "Так-так…"],
  yourGood: ["Сильный ход.", "Неплохо.", "Этого я не ждал.", "Хороший удар."],
  myGood: ["Это моё.", "Забираю.", "Простите, но это было нужно.", "Мой ход удался."],
  check: ["Шах.", "Осторожнее с королём."],
  win: ["Победа за мной. Ещё партию?", "В этот раз я точнее.", "Хорошая партия. Попробуйте ещё."],
  lose: ["Вы победили. Отличная игра!", "Признаю, вы сильнее.", "Красиво. Поздравляю."],
  draw: ["Ничья. Достойно.", "Силы равны."],
  hint: ["Я бы пошёл так.", "Посмотрите сюда."],
};
const SIR = { recordings: true, jarvis_deep: true, jarvis_radio: true };

// Значки кнопок. Рисуются линиями, как остальные значки Джарвиса.
const ICONS = {
  settings: "M4 7h10M18 7h2M4 17h4M12 17h8M16 5v4M10 15v4",
  help: "M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17.5v.01",
  soundOn: "M4 9h4l5-4v14l-5-4H4zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12",
  soundOff: "M4 9h4l5-4v14l-5-4H4zM17 9l5 6M22 9l-5 6",
  close: "M6 6l12 12M18 6 6 18",
  hint: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z",
  undo: "M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3",
  resign: "M5 21V4M5 4h11l-2 4 2 4H5",
  flag: "M5 21V4M5 4h11l-2 4 2 4H5",
  scan: "M12 12m-8 0a8 8 0 1 0 16 0a8 8 0 1 0-16 0M12 12l5-3M12 4v2M12 18v2",
  play: "M8 5v14l11-7z",
  skip: "M6 5v14l9-7zM18 5v14",
  reset: "M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4",
  again: "M20 12a8 8 0 1 1-2.3-5.6M20 4v4h-4",
};

export function createIcon(name) {
  const box = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  box.setAttribute("viewBox", "0 0 24 24");
  box.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name] ?? ICONS.help);
  box.append(path);
  return box;
}

const pick = (items) => items[Math.floor(Math.random() * items.length)];
const element = (tag, className, text) => {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
};

// ---------- Хранение ----------

function readLocal() {
  try {
    return JSON.parse(localStorage.getItem(LOCAL_KEY)) ?? {};
  } catch {
    return {};
  }
}

async function loadAll() {
  if (host) {
    const data = await host.load();
    return data && typeof data === "object" ? data : {};
  }
  return readLocal();
}

function saveOne(name, value) {
  if (host) return host.save(name, value);
  const all = readLocal();
  all[name] = value;
  try {
    localStorage.setItem(LOCAL_KEY, JSON.stringify(all));
  } catch {
    // В закрытом режиме браузера хранить нельзя. Игра всё равно работает.
  }
  return null;
}

// ---------- Звуки ----------

// Звуки создаются формулами. Браузер разрешает звук только после первого нажатия.
class Sounds {
  constructor() {
    this.enabled = true;
    this.context = null;
  }

  ensure() {
    if (!this.context) {
      this.context = new AudioContext();
      const length = this.context.sampleRate;
      this.noise = this.context.createBuffer(1, length, length);
      const samples = this.noise.getChannelData(0);
      for (let index = 0; index < length; index += 1) samples[index] = Math.random() * 2 - 1;
      this.output = this.context.createGain();
      this.output.gain.value = 0.55;
      this.output.connect(this.context.destination);
    }
    if (this.context.state === "suspended") this.context.resume();
    return this.context;
  }

  tone(start, seconds, from, to, peak, type = "sine") {
    const context = this.context;
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(from, start);
    oscillator.frequency.exponentialRampToValueAtTime(Math.max(to, 1), start + seconds);
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(peak, start + 0.005);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + seconds);
    oscillator.connect(gain).connect(this.output);
    oscillator.start(start);
    oscillator.stop(start + seconds + 0.02);
  }

  hiss(start, seconds, frequency, peak, sharpness = 1) {
    const context = this.context;
    const source = context.createBufferSource();
    source.buffer = this.noise;
    const filter = context.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.value = frequency;
    filter.Q.value = sharpness;
    const gain = context.createGain();
    gain.gain.setValueAtTime(peak, start);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + seconds);
    source.connect(filter).connect(gain).connect(this.output);
    source.start(start, Math.random() * 0.5);
    source.stop(start + seconds + 0.02);
  }

  play(name, power = 1) {
    if (!this.enabled) return;
    let context;
    try {
      context = this.ensure();
    } catch {
      return;
    }
    const now = context.currentTime + 0.01;
    const notes = (list, gap, peak, seconds = 0.5) => list.forEach((note, index) => {
      this.tone(now + index * gap, seconds, note, note, peak);
      this.tone(now + index * gap, seconds * 0.6, note * 2, note * 2, peak * 0.3);
    });
    const SOUNDS = {
      // Металлическая фигура встаёт на клетку.
      place: () => {
        this.hiss(now, 0.05, 3200, 0.5 * power, 1.4);
        this.tone(now, 0.16, 520, 380, 0.16 * power, "triangle");
        this.tone(now, 0.09, 1900, 1500, 0.05 * power);
      },
      lift: () => this.hiss(now, 0.08, 1400, 0.12, 2),
      capture: () => {
        this.hiss(now, 0.12, 2400, 0.7, 0.8);
        this.tone(now, 0.3, 260, 110, 0.3, "triangle");
        this.tone(now + 0.02, 0.4, 1240, 1180, 0.06);
      },
      drop: () => {
        this.tone(now, 0.22, 300, 140, 0.3 * power, "triangle");
        this.hiss(now, 0.06, 2600, 0.35 * power, 1.2);
      },
      flip: () => this.hiss(now, 0.09, 1800 + Math.random() * 600, 0.3, 1.5),
      open: () => this.tone(now, 0.07, 900 + power * 300, 700 + power * 200, 0.05),
      flag: () => notes([880, 1320], 0.05, 0.05, 0.15),
      tick: () => this.tone(now, 0.05, 1600, 1500, 0.03),
      error: () => this.tone(now, 0.25, 180, 120, 0.18, "sawtooth"),
      good: () => notes([660, 990], 0.07, 0.08, 0.35),
      check: () => notes([740, 554], 0.1, 0.1, 0.4),
      win: () => notes([523, 659, 784, 1047], 0.1, 0.11, 0.9),
      lose: () => notes([392, 330, 262], 0.16, 0.1, 0.8),
      draw: () => notes([523, 523, 659], 0.14, 0.08, 0.6),
      boom: () => {
        this.hiss(now, 0.8, 300, 1, 0.5);
        this.tone(now, 0.9, 110, 30, 0.7, "triangle");
      },
      alarm: () => notes([880, 1175, 880, 1175, 1568], 0.22, 0.12, 0.5),
    };
    SOUNDS[name]?.();
  }
}

// ---------- Искры победы ----------

function celebrate(container, color) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const canvas = element("canvas", "sparks");
  container.append(canvas);
  const box = container.getBoundingClientRect();
  canvas.width = box.width * devicePixelRatio;
  canvas.height = box.height * devicePixelRatio;
  const context = canvas.getContext("2d");
  context.scale(devicePixelRatio, devicePixelRatio);
  const sparks = Array.from({ length: 140 }, () => ({
    x: box.width / 2 + (Math.random() - 0.5) * box.width * 0.4,
    y: box.height * 0.62,
    speedX: (Math.random() - 0.5) * 9,
    speedY: -6 - Math.random() * 10,
    size: 1.5 + Math.random() * 3.5,
    light: Math.random(),
  }));
  const started = performance.now();
  function frame(now) {
    const seconds = (now - started) / 1000;
    context.clearRect(0, 0, box.width, box.height);
    for (const spark of sparks) {
      spark.x += spark.speedX;
      spark.y += spark.speedY;
      spark.speedY += 0.32;
      spark.speedX *= 0.985;
      context.globalAlpha = Math.max(0, 1 - seconds / 2.2);
      context.fillStyle = spark.light > 0.7 ? "#fff" : color;
      context.fillRect(spark.x, spark.y, spark.size, spark.size * 2.2);
    }
    if (seconds < 2.2) requestAnimationFrame(frame);
    else canvas.remove();
  }
  requestAnimationFrame(frame);
}

// ---------- Основа ----------

const EMPTY_SCORE = () => ({ wins: 0, losses: 0, draws: 0, streak: 0, bestStreak: 0, best: null });

export function formatTime(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

// config: id, title, rival (играет ли соперник), rules, options [{ id, title, choices, value }],
// variant(options) — ключ рекордов, best { title, format, lower } — что считается рекордом,
// actions [{ id, title }] — кнопки, start(options) — начать новую партию.
export async function createKit(config) {
  const data = await loadAll();
  const own = data[config.id] ?? {};
  const common = data.common ?? {};
  const sounds = new Sounds();
  sounds.enabled = common.sound !== false;
  const agent = host?.agent?.() ?? DEFAULT_AGENT;
  const scores = own.scores && typeof own.scores === "object" ? own.scores : {};
  const chosen = { ...Object.fromEntries(config.options.map((option) => [option.id, option.value])) };
  for (const option of config.options) {
    const saved = own.options?.[option.id];
    if (option.choices.some(([value]) => value === saved)) chosen[option.id] = saved;
  }

  document.title = `${config.title} — Джарвис`;
  const page = element("main", "table");
  const field = element("section", "field");
  field.setAttribute("aria-label", "Поле");
  const panel = element("aside", "panel");
  page.append(field, panel);
  document.body.prepend(page);

  // Шапка: название, что выбрано, и значки настроек, правил и звука.
  const head = element("header", "panel-head");
  const titles = element("div", "titles");
  const title = element("h1", "", config.title);
  const summary = element("p", "summary");
  titles.append(title, summary);
  const iconButton = (name, label) => {
    const button = element("button", "icon-button");
    button.type = "button";
    button.title = label;
    button.setAttribute("aria-label", label);
    button.append(createIcon(name));
    return button;
  };
  const settingsButton = iconButton("settings", "Настройки партии");
  const helpButton = iconButton("help", config.rulesTitle ?? "Как играть");
  const soundButton = iconButton("soundOn", "Звук");
  const showSound = () => {
    soundButton.setAttribute("aria-pressed", String(sounds.enabled));
    soundButton.title = sounds.enabled ? "Выключить звук" : "Включить звук";
    soundButton.replaceChildren(createIcon(sounds.enabled ? "soundOn" : "soundOff"));
  };
  showSound();
  soundButton.addEventListener("click", () => {
    sounds.enabled = !sounds.enabled;
    showSound();
    saveOne("common", { ...common, sound: sounds.enabled });
    sounds.play("good");
  });
  const tools = element("div", "head-tools");
  if (config.options.length) tools.append(settingsButton);
  tools.append(helpButton, soundButton);
  head.append(titles, tools);

  // Соперник: портрет, имя и что он сейчас делает. Реплика встаёт под карточкой и ничего
  // не закрывает: на время место для неё отдаёт список ходов.
  const rival = element("section", "rival card");
  const portrait = element("img", "portrait");
  portrait.alt = "";
  portrait.src = `../images/agents/${encodeURIComponent(config.portrait ?? agent.id)}.webp`;
  portrait.addEventListener("error", () => { portrait.hidden = true; });
  const rivalText = element("div", "rival-text");
  const rivalName = element("strong", "", agent.name);
  const status = element("p", "status");
  status.setAttribute("role", "status");
  const bubble = element("p", "bubble");
  bubble.hidden = true;
  rivalText.append(rivalName, status);
  rival.append(portrait, rivalText);

  const score = element("section", "score card");
  const extra = element("section", "extra");
  const note = element("p", "option-note");
  note.hidden = true;
  const actions = element("div", "actions");
  const toolbar = element("div", "toolbar");
  panel.append(head, rival, bubble, score, extra, note, actions);

  // Листы поверх панели: настройки партии и правила.
  function createSheet(heading) {
    const sheet = element("section", "sheet");
    sheet.hidden = true;
    const top = element("div", "sheet-top");
    const close = iconButton("close", "Закрыть");
    close.addEventListener("click", () => { sheet.hidden = true; });
    top.append(element("h2", "", heading), close);
    const body = element("div", "sheet-body");
    sheet.append(top, body);
    panel.append(sheet);
    return { sheet, body };
  }
  const settingsSheet = createSheet("Настройки партии");
  const helpSheet = createSheet(config.rulesTitle ?? "Как играть");
  helpSheet.body.append(...config.rules.split("\n").map((line) => element("p", "", line)));
  const openSheet = (target) => {
    for (const item of [settingsSheet, helpSheet]) item.sheet.hidden = item !== target || !item.sheet.hidden;
  };
  settingsButton.addEventListener("click", () => openSheet(settingsSheet));
  helpButton.addEventListener("click", () => openSheet(helpSheet));
  addEventListener("keydown", (event) => {
    if (event.key === "Escape") openSheet(null);
  });

  // Итог партии появляется поверх поля.
  const result = element("div", "result");
  result.hidden = true;
  field.append(result);

  let isPlaying = false;
  let pending = null;
  let applied = { ...chosen };
  let saveTimer = 0;
  let saved = own.saved ?? null;
  // Данные, которые игра хранит сама, например журнал занятий таймера.
  let extraData = own.extra && typeof own.extra === "object" ? own.extra : {};
  let bubbleTimer = 0;

  const variantKey = () => String(config.variant?.(applied) ?? "all");
  const currentScore = () => (scores[variantKey()] ??= EMPTY_SCORE());

  function save() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveOne(config.id, { options: chosen, scores, saved, extra: extraData });
      host?.changed?.();
    }, SAVE_DELAY);
  }

  function showScore() {
    const value = currentScore();
    const isVersus = config.rival && !config.isSolo?.(applied);
    const cells = isVersus
      ? [["Победы", value.wins], ["Ничьи", value.draws], ["Поражения", value.losses],
        ["Серия", value.streak]]
      : [["Победы", value.wins], ["Серия", value.streak], ["Лучшая серия", value.bestStreak]];
    if (config.best && !(isVersus && config.isSolo)) {
      const best = value.best === null ? "—" : config.best.format(value.best);
      cells.push([config.best.title, best]);
    }
    score.replaceChildren(...cells.map(([name, number]) => {
      const cell = element("div", "number");
      cell.append(element("b", "", String(number)), element("small", "", name));
      return cell;
    }));
    const label = config.describeVariant?.(applied);
    score.setAttribute("aria-label", label ?? "Счёт");
    score.title = label ?? "";
    // Под названием игры видно, что сейчас выбрано.
    summary.textContent = config.options.filter((option) => !option.live)
      .map((option) => option.choices.find(([value]) => value === applied[option.id])?.[1]).join(", ");
  }

  // Переключатели настроек: кнопки вместо выпадающих списков, чтобы всё было видно сразу.
  for (const option of config.options) {
    const group = element("fieldset", "segments");
    group.append(element("legend", "", option.title));
    const track = element("div", "track");
    track.style.setProperty("--count", option.choices.length);
    const moveThumb = () => track.style.setProperty("--index",
      option.choices.findIndex(([value]) => value === chosen[option.id]));
    moveThumb();
    group.append(track);
    for (const [value, name] of option.choices) {
      const label = element("label");
      const input = element("input");
      input.type = "radio";
      input.name = option.id;
      input.value = value;
      input.checked = chosen[option.id] === value;
      input.addEventListener("change", () => {
        chosen[option.id] = value;
        moveThumb();
        save();
        // Посреди партии настройки меняются только со следующей.
        if (isPlaying && !option.live) {
          pending = true;
          note.textContent = config.pendingNote ?? "Изменится в следующей партии.";
          note.hidden = false;
        } else {
          if (option.live) applied[option.id] = value;
          if (!option.live) kit.newGame();
          else config.onLive?.(option.id, value);
        }
      });
      label.append(input, element("span", "", name));
      track.append(label);
    }
    settingsSheet.body.append(group);
  }
  settingsSheet.body.append(note);

  const buttons = {};
  for (const action of config.actions ?? []) {
    const button = element("button", action.main ? "main" : "tool");
    button.type = "button";
    button.append(createIcon(action.icon ?? action.id), element("span", "", action.title));
    button.addEventListener("click", () => {
      sounds.ensure?.();
      config.onAction?.(action.id);
    });
    buttons[action.id] = button;
    (action.main ? actions : toolbar).append(button);
  }
  if (toolbar.children.length) actions.prepend(toolbar);
  if (config.newGameTitle !== null) {
    const newButton = element("button", "main");
    newButton.type = "button";
    newButton.append(createIcon("again"), element("span", "", config.newGameTitle ?? "Новая партия"));
    newButton.addEventListener("click", () => kit.newGame());
    actions.append(newButton);
  }
  if (config.noScore) score.hidden = true;

  function say(kind) {
    if (!config.rival) return;
    let text = typeof kind === "string" && PHRASES[kind] ? pick(PHRASES[kind]) : kind;
    if (SIR[agent.id] && Math.random() < 0.5) text = text.replace(/[.!?]$/, ", сэр$&");
    bubble.textContent = text;
    bubble.hidden = false;
    bubble.classList.remove("shown", "leaving");
    void bubble.offsetWidth;
    bubble.classList.add("shown");
    clearTimeout(bubbleTimer);
    bubbleTimer = setTimeout(() => {
      bubble.classList.add("leaving");
      bubbleTimer = setTimeout(() => { bubble.hidden = true; }, 220);
    }, 3500 + text.length * 45);
  }

  const kit = {
    field, extra, buttons, sounds, agent, host,
    get options() { return applied; },
    get saved() { return saved; },
    get extraData() { return extraData; },
    storeExtra(value) {
      extraData = value;
      save();
    },
    get isPlaying() { return isPlaying; },
    get theme() { return document.documentElement.dataset.theme || "graphite"; },
    setStatus(text) { if (status.textContent !== text) status.textContent = text; },
    setThinking(isThinking) { rival.classList.toggle("thinking", isThinking); },
    say,
    // Партия началась: настройки теперь меняются только со следующей.
    begin() { isPlaying = true; },
    keep(value) {
      saved = value;
      save();
    },
    newGame() {
      applied = { ...chosen };
      pending = null;
      note.hidden = true;
      isPlaying = false;
      result.hidden = true;
      saved = null;
      save();
      showScore();
      config.start(applied);
    },
    // outcome: win, loss или draw. value — время или число попыток для рекорда.
    finish({ outcome, title, text, value, isRecordAllowed = true }) {
      isPlaying = false;
      saved = null;
      const scoreNow = currentScore();
      let isRecord = false;
      if (outcome === "win") {
        scoreNow.wins += 1;
        scoreNow.streak += 1;
        scoreNow.bestStreak = Math.max(scoreNow.bestStreak, scoreNow.streak);
        if (config.best && value !== undefined && isRecordAllowed) {
          const better = scoreNow.best === null
            || (config.best.lower ? value < scoreNow.best : value > scoreNow.best);
          if (better) {
            isRecord = scoreNow.best !== null;
            scoreNow.best = value;
          }
        }
      } else if (outcome === "loss") {
        scoreNow.losses += 1;
        scoreNow.streak = 0;
      } else {
        scoreNow.draws += 1;
      }
      showScore();
      save();
      sounds.play(outcome === "win" ? "win" : outcome === "loss" ? "lose" : "draw");
      if (config.rival && !config.isSolo?.(applied)) {
        say(outcome === "win" ? "lose" : outcome === "loss" ? "win" : "draw");
      }
      const heading = title ?? { win: "Победа", loss: "Поражение", draw: "Ничья" }[outcome];
      kit.setStatus(`${heading}. Партия окончена`);
      rival.classList.remove("thinking");
      result.className = `result ${outcome}`;
      result.replaceChildren();
      const card = element("div", "result-card");
      card.append(element("strong", "", heading));
      if (isRecord) card.append(element("span", "record", "Новый рекорд"));
      if (text) card.append(element("p", "", text));
      const again = element("button", "main", "Играть ещё");
      again.type = "button";
      again.addEventListener("click", () => kit.newGame());
      const look = element("button", "", "Посмотреть поле");
      look.type = "button";
      look.addEventListener("click", () => { result.hidden = true; });
      const row = element("div", "result-actions");
      row.append(look, again);
      card.append(row);
      result.append(card);
      setTimeout(() => {
        result.hidden = false;
        again.focus({ preventScroll: true });
        if (outcome === "win") {
          celebrate(field, getComputedStyle(document.documentElement).getPropertyValue("--accent"));
        }
      }, config.resultDelay ?? 700);
      if (pending) note.textContent = "Новые настройки включатся в этой партии.";
    },
  };

  // Звук разрешается после первого нажатия где угодно.
  addEventListener("pointerdown", () => { if (sounds.enabled) sounds.ensure(); }, { once: true });
  addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !result.hidden) result.hidden = true;
  });
  showScore();
  return kit;
}

// Тема окна меняется на лету. callback получает новое название.
export function watchTheme(callback) {
  new MutationObserver(() => callback(document.documentElement.dataset.theme || "graphite"))
    .observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
}

// Ход Джарвиса считается в отдельном потоке. Если потоки недоступны — прямо здесь.
export function createEngine(fallback) {
  let worker = null;
  try {
    worker = new Worker("engine_worker.js");
  } catch {
    worker = null;
  }
  let number = 0;
  const waiting = new Map();
  worker?.addEventListener("message", ({ data }) => {
    waiting.get(data.id)?.(data.move);
    waiting.delete(data.id);
  });
  worker?.addEventListener("error", () => { worker = null; });
  return (request) => new Promise((resolve) => {
    if (!worker) {
      setTimeout(() => resolve(fallback(request)), 30);
      return;
    }
    number += 1;
    waiting.set(number, resolve);
    worker.postMessage({ ...request, id: number });
  });
}

export const wait = (milliseconds) => new Promise((resolve) => { setTimeout(resolve, milliseconds); });
