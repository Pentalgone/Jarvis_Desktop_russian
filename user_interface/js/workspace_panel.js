// Правая панель отражает состояние уже работающих функций JARVIS.
const get = (selector) => document.querySelector(selector);
const statusSource = get("#status");
const brainSource = get("#brain-name");
const microphoneSource = get("#stage-microphone");
const noticeSource = get("#notice");
const statusTarget = get("#workspace-status");
const brainTarget = get("#workspace-brain");
const microphoneTarget = get("#workspace-microphone");
const voiceTarget = get("#workspace-voice");
const eventsTarget = get("#workspace-events");

const MODE_EVENTS = {
  starting: "JARVIS запускается",
  ready: "JARVIS готов к работе",
  listening: "JARVIS слушает",
  thinking: "JARVIS выполняет запрос",
  speaking: "JARVIS отвечает голосом",
};

let previousMode = "";
let previousNotice = "";

function addEvent(message) {
  if (!eventsTarget || !message) return;
  eventsTarget.querySelector(".workspace-empty")?.remove();

  const item = document.createElement("li");
  const time = document.createElement("time");
  time.dateTime = new Date().toISOString();
  time.textContent = new Intl.DateTimeFormat("ru", {
    hour: "2-digit", minute: "2-digit",
  }).format(new Date());
  item.append(time, document.createTextNode(` · ${message}`));
  eventsTarget.prepend(item);

  while (eventsTarget.children.length > 5) eventsTarget.lastElementChild.remove();
}

function refreshPanel() {
  const mode = document.body.dataset.mode || "starting";
  if (statusTarget) {
    statusTarget.textContent = statusSource?.textContent?.trim() || "Запускаюсь";
    statusTarget.dataset.mode = mode;
  }
  if (brainTarget) brainTarget.textContent = brainSource?.textContent?.trim() || "Не выбран";
  if (microphoneTarget) microphoneTarget.textContent = microphoneSource?.textContent?.trim() || "Проверяется";
  if (voiceTarget) {
    voiceTarget.textContent = get('[data-agent-name="voice"]')?.textContent?.trim() || "JARVIS";
  }

  if (mode !== previousMode) {
    if (MODE_EVENTS[mode]) addEvent(MODE_EVENTS[mode]);
    previousMode = mode;
  }
}

refreshPanel();

const observer = new MutationObserver(refreshPanel);
for (const source of [statusSource, brainSource, microphoneSource, get('[data-agent-name="voice"]')]) {
  if (source) observer.observe(source, { childList: true, characterData: true, subtree: true });
}
observer.observe(document.body, { attributes: true, attributeFilter: ["data-mode"] });

if (noticeSource) {
  const noticeObserver = new MutationObserver(() => {
    if (!noticeSource.hidden) {
      const message = noticeSource.textContent.trim();
      if (message && message !== previousNotice) {
        addEvent("Новое уведомление");
        previousNotice = message;
      }
    }
  });
  noticeObserver.observe(noticeSource, {
    attributes: true, attributeFilter: ["hidden"],
    childList: true, characterData: true, subtree: true,
  });
}
