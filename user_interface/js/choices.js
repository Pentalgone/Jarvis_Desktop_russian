// Превращает списки выбора в кнопки: видно сразу все варианты и то, чем они отличаются.

// Пояснения к вариантам. Слова «осторожно» и «рекомендую» становятся ярлыками.
const HINTS = {
  permissions: {
    allow: {
      label: "осторожно",
      text: "Ничего не спросит: сам запустит код, удалит файлы и выключит компьютер. "
        + "Может сработать и команда, спрятанная в чужом тексте.",
    },
    most: {
      label: "рекомендую",
      text: "Спросит перед кодом, выключением и перезагрузкой, а после чтения чужого текста — "
        + "перед опасными действиями.",
    },
    important: { text: "Спросит обо всём опасном и о многих изменениях после чтения чужого текста." },
    ask: { text: "Спросит перед каждым действием, которое что-то меняет." },
  },
};

function createButton(option, hint) {
  const button = document.createElement("button");
  button.type = "button";
  button.dataset.value = option.value;
  button.setAttribute("role", "radio");
  const title = document.createElement("strong");
  title.textContent = option.textContent;
  button.append(title);
  if (hint?.label) {
    const label = document.createElement("span");
    label.className = "chip";
    label.textContent = hint.label;
    button.append(label);
  }
  if (hint) {
    const text = document.createElement("small");
    text.textContent = hint.text;
    button.append(text);
  }
  return button;
}

// Сам список остаётся, но скрыт: в нём хранится выбранное значение.
export function createChoices() {
  for (const select of document.querySelectorAll("select[data-cards]")) {
    const group = document.createElement("div");
    group.className = select.dataset.cards === "cards" ? "choice-cards" : "segments";
    group.setAttribute("role", "radiogroup");
    group.setAttribute("aria-labelledby", select.getAttribute("aria-labelledby"));
    const hints = HINTS[select.dataset.choice] ?? {};
    group.append(...[...select.options].map((option) => {
      const button = createButton(option, hints[option.value]);
      button.addEventListener("click", () => {
        select.value = option.value;
        select.dispatchEvent(new Event("change"));
      });
      return button;
    }));
    select.hidden = true;
    select.after(group);
  }
}

// Отмечает кнопки, которые соответствуют значениям списков.
export function showChoices() {
  for (const select of document.querySelectorAll("select[data-cards]")) {
    for (const button of select.nextElementSibling.children) {
      button.setAttribute("aria-checked", String(button.dataset.value === select.value));
    }
  }
}
