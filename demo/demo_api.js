// Демо-версия Джарвиса в браузере. Вместо Python здесь работает этот файл:
// окно то же самое, а ответы на просьбы — настоящие ответы Джарвиса, записанные заранее.
// Собирает страницу tools/build_demo.py, ответы лежат в demo/replies.json.
(() => {
  const DEMO_FOLDER = new URL("../demo/", document.baseURI).href;
  const STORE_KEY = "jarvis-demo-games";
  const THINK_MS = [900, 1700];
  const now = () => new Date().toISOString();
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  let data = null;
  const loaded = fetch(`${DEMO_FOLDER}replies.json`).then((r) => r.json()).then((json) => { data = json; });

  // ?nointro — без заставки, ?clean — без плашки демо (для записи роликов).
  const options = new URLSearchParams(location.search);
  const settings = {
    theme: options.get("theme") ?? "graphite", intro_enabled: !options.has("nointro"), sounds_enabled: true, welcome_shown: true,
    voice_enabled: true, microphone_enabled: false, brain_enabled: true, brain_provider: "gigachat",
    permissions: "most", yandex_folder: "", voice: "recordings", voice_speed: "normal",
    other_voice: "jarvis_radio", wake_word: "джарвис", fish_voice: "", fish_ready: true,
    cloud_hearing: true, custom_providers: [], api_keys: {},
    services: ["gigachat", "deepseek", "groq", "yandex", "coarena"].map((id) => ({
      id, status: id === "gigachat" ? "ключ встроен" : "нужен ключ",
    })),
    brain_status: "GigaChat: ключ уже встроен.",
  };
  let nextId = 100;
  let state = null;
  let chats = [];
  let currentChat = null;

  // ---------- Подбор записанного ответа ----------

  const words = (text) => (text.toLowerCase().replace(/ё/g, "е").match(/[a-zа-я0-9]+/g) ?? []);
  function findReply(text) {
    const asked = new Set(words(text));
    let best = null;
    let bestScore = 0;
    for (const item of data.replies) {
      const known = words(item.request);
      const same = known.filter((word) => asked.has(word)).length;
      const score = same / Math.max(known.length, asked.size);
      if (score > bestScore) { best = item; bestScore = score; }
    }
    return bestScore >= 0.5 ? best : null;
  }

  function unknownReply() {
    const sample = [...data.replies].sort(() => Math.random() - 0.5).slice(0, 3);
    return {
      text: "Сэр, это демо-версия в браузере: здесь я отвечаю только на заранее записанные "
        + "просьбы. Нажмите на любую ниже или скачайте настоящего Джарвиса для Windows — "
        + "там можно попросить что угодно.",
      suggestions: sample.map((item) => item.request), pictures: [], details: "",
      needsConfirmation: false, needsAiSetup: false,
    };
  }

  // ---------- Голос: сфера «говорит», браузер читает ответ вслух ----------

  function speak(text) {
    const seconds = Math.min(14, 1.2 + text.length / 16);
    const levels = Array.from({ length: Math.round(seconds * 30) }, (_, i) =>
      0.35 + 0.45 * Math.abs(Math.sin(i / 3.1)) * (0.6 + 0.4 * Math.random()));
    window.receiveEvent?.({ type: "speech_start", levels });
    const voice = speechSynthesis?.getVoices?.().find((item) => item.lang.startsWith("ru"));
    if (settings.voice_enabled && voice) {
      speechSynthesis.cancel();
      const phrase = new SpeechSynthesisUtterance(text.replace(/[*#_`>]/g, "").slice(0, 400));
      Object.assign(phrase, { voice, lang: "ru-RU", rate: 1.05, pitch: 0.8 });
      phrase.onend = () => window.receiveEvent?.({ type: "speech_end" });
      speechSynthesis.speak(phrase);
    } else {
      setTimeout(() => window.receiveEvent?.({ type: "speech_end" }), seconds * 1000);
    }
  }

  function stopSpeaking() {
    speechSynthesis?.cancel?.();
    window.receiveEvent?.({ type: "speech_end" });
  }

  // ---------- Чаты ----------

  function saveExchange(question, reply) {
    if (!currentChat) {
      currentChat = { id: nextId++, title: question.slice(0, 48), messages: [] };
      chats.unshift(currentChat);
    }
    currentChat.messages.push(
      { author: "user", text: question, time: now(), pictures: [] },
      { author: "assistant", time: now(), ...reply },
    );
  }

  const describeChats = () => ({
    current: currentChat?.id ?? null,
    chats: chats.map((chat) => ({
      id: chat.id, title: chat.title, updated: chat.messages.at(-1)?.time ?? now(),
      count: chat.messages.length, preview: chat.messages.at(-1)?.text?.slice(0, 80) ?? "",
    })),
  });

  // ---------- Что делает ответ после того, как показан ----------

  function afterReply(item) {
    // Настоящий Джарвис открыл бы файл в программе или браузере. Здесь — в новой вкладке.
    if (item.page) setTimeout(() => window.open(`${DEMO_FOLDER}pages/${item.page}`, "_blank"), 700);
    if (item.open) setTimeout(() => window.open(new URL(item.open, DEMO_FOLDER).href, "_blank"), 700);
    if (item.game) setTimeout(() => window.receiveEvent?.({ type: "open_page", name: item.game }), 900);
  }

  // ---------- Сами функции, которые окно вызывает у Python ----------

  const removeById = (list, id) => list.splice(list.findIndex((item) => item.id === id) >>> 0, 1);
  const notInDemo = { error: "В демо-версии файлы и программы не открываются — это умеет только Джарвис для Windows." };

  const api = {
    async get_state() {
      await loaded;
      state ??= structuredClone(data.state);
      if (!chats.length) chats = structuredClone(data.chats);
      return { ...state, settings: { ...settings }, chats: describeChats().chats };
    },
    async get_greeting() {
      await loaded;
      return { text: data.greeting, suggestions: data.starters, pictures: [] };
    },
    async send_message(text) {
      await loaded;
      const item = findReply(String(text));
      await wait(item ? Math.min(2600, 700 + item.seconds * 60) : THINK_MS[0]);
      const reply = item ? structuredClone(item.reply) : unknownReply();
      reply.pictures ??= [];
      saveExchange(String(text), reply);
      speak(reply.text);
      if (item) afterReply(item);
      return reply;
    },
    async get_chats() { await loaded; return describeChats(); },
    async open_chat(id) {
      currentChat = chats.find((chat) => chat.id === id) ?? null;
      return currentChat ? { id, messages: currentChat.messages } : { error: "Такого чата нет." };
    },
    async new_chat() { currentChat = null; return { id: null }; },
    async rename_chat(id, title) {
      const chat = chats.find((item) => item.id === id);
      if (chat) chat.title = title;
      return describeChats();
    },
    async delete_chat(id) {
      removeById(chats, id);
      if (currentChat?.id === id) currentChat = null;
      return describeChats();
    },
    async get_load() {
      const t = performance.now() / 2600;
      return { processor: Math.round(24 + 18 * Math.sin(t) + Math.random() * 6), memory: 58, disk: 71 };
    },
    async get_games() { await loaded; return data.games; },
    async get_game_data() { return JSON.parse(localStorage.getItem(STORE_KEY) ?? "{}"); },
    async save_game_data(name, value) {
      const all = JSON.parse(localStorage.getItem(STORE_KEY) ?? "{}");
      all[name] = value;
      localStorage.setItem(STORE_KEY, JSON.stringify(all));
      return null;
    },
    async change_setting(name, value) { settings[name] = value; return { ...settings }; },
    async check_brain() { return { text: "GigaChat: работает." }; },
    async speak_text(text) { speak(String(text)); },
    async stop_speaking() { stopSpeaking(); },
    async preview_voice() { speak("Добрый вечер, сэр. Все системы в норме."); },
    async cancel_task() {},
    async add_task(text) { state.tasks.push({ id: nextId++, text, done: false }); return {}; },
    async add_note(text) { state.notes.push({ id: nextId++, text }); return {}; },
    async add_reminder(text, moment, repeat) {
      const time = new Date(moment).toLocaleString("ru-RU", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
      state.reminders.push({ id: nextId++, text, time: repeat ? `${time}, повтор` : time });
      return {};
    },
    async set_task_done(id, done) { const task = state.tasks.find((item) => item.id === id); if (task) task.done = done; },
    async delete_task(id) { removeById(state.tasks, id); },
    async delete_note(id) { removeById(state.notes, id); },
    async delete_reminder(id) { removeById(state.reminders, id); },
    async add_fact(text) { state.facts.unshift({ id: nextId++, text, raw: text, kind: "other", date: now() }); return {}; },
    async add_fact_of_kind(kind, text) { state.facts.unshift({ id: nextId++, text, raw: text, kind, date: now() }); return {}; },
    async edit_fact(id, text) { const fact = state.facts.find((item) => item.id === id); if (fact) fact.raw = fact.text = text; return null; },
    async delete_fact(id) { removeById(state.facts, id); },
    async delete_interest(title) { state.interests = state.interests.filter((item) => item.title !== title); },
    async delete_command(title) { state.commands = state.commands.filter((item) => item.title !== title); },
    async erase_memory() { Object.assign(state, { facts: [], interests: [], commands: [] }); chats = []; currentChat = null; },
    async open_author_page() { window.open("https://github.com/truealex2011", "_blank"); },
    async open_documents() { return notInDemo; },
    async open_picture() { return notInDemo; },
    async attach_picture() { return { error: "В демо-версии картинки не прикрепляются. Посмотрите пример: «Что изображено на этой фотографии?»" }; },
    async window_toggle_maximize() { return false; },
  };

  window.pywebview = {
    api: new Proxy(api, {
      get: (target, name) => target[name] ?? (async () => ({})),
    }),
  };

  // Плашка: честно говорим, что это демо.
  addEventListener("DOMContentLoaded", () => {
    if (options.has("clean")) return;
    const ribbon = document.createElement("a");
    ribbon.href = "https://github.com/truealex2011/Jarvis_Desktop";
    ribbon.target = "_blank";
    ribbon.textContent = "Демо в браузере · ответы Джарвиса записаны заранее · скачать настоящего для Windows";
    Object.assign(ribbon.style, {
      position: "fixed", left: "50%", top: "7px", transform: "translateX(-50%)", zIndex: 99999,
      font: "500 12px 'Segoe UI', sans-serif", color: "#ffd9b5", background: "rgba(20,14,10,.82)",
      border: "1px solid rgba(255,138,60,.45)", borderRadius: "999px", padding: "4px 14px",
      textDecoration: "none", backdropFilter: "blur(6px)", whiteSpace: "nowrap",
    });
    document.body.append(ribbon);
  });
})();
