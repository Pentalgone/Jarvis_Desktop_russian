// Свои сервисы ИИ: форма, как в настройках других программ, и список сохранённых сервисов.
// Сам ключ и значения заголовков в окно не возвращаются: при правке пустое поле значит
// «оставить как было».

import { createIcon } from "./icons.js";

const getElement = (id) => document.getElementById(id);
let editing = "";

function createRow(container, fields, values = {}) {
  const row = document.createElement("div");
  row.className = "pair-row";
  for (const { name, placeholder, type = "text", label } of fields) {
    const input = document.createElement("input");
    input.type = type;
    input.dataset.field = name;
    input.placeholder = placeholder;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.value = values[name] ?? "";
    input.setAttribute("aria-label", label);
    row.append(input);
  }
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "row-remove";
  remove.setAttribute("aria-label", "Удалить строку");
  remove.title = "Удалить строку";
  remove.append(createIcon("delete"));
  remove.addEventListener("click", () => row.remove());
  row.append(remove);
  container.append(row);
  return row;
}

const MODEL_FIELDS = [
  { name: "id", placeholder: "model-id", label: "ID модели" },
  { name: "name", placeholder: "Отображаемое имя", label: "Название модели" },
];
const HEADER_FIELDS = [
  { name: "name", placeholder: "Header-Name", label: "Имя заголовка" },
  { name: "value", placeholder: "значение", type: "password", label: "Значение заголовка" },
];

function readRows(container) {
  return [...container.querySelectorAll(".pair-row")].map((row) => Object.fromEntries(
    [...row.querySelectorAll("input")].map((input) => [input.dataset.field, input.value.trim()])));
}

function openForm(provider = null) {
  editing = provider?.id ?? "";
  const form = getElement("provider-form");
  form.reset();
  getElement("provider-error").hidden = true;
  getElement("provider-delete").hidden = !provider;
  getElement("provider-title").textContent = provider ? `Изменить «${provider.title}»` : "Свой сервис ИИ";
  getElement("provider-id").value = provider?.id ?? "";
  getElement("provider-name").value = provider?.title ?? "";
  getElement("provider-url").value = provider?.base_url ?? "";
  getElement("provider-key").placeholder = provider?.has_key ? "Ключ сохранён, оставьте пустым" : "API ключ";
  const models = getElement("provider-models");
  const headers = getElement("provider-headers");
  models.replaceChildren();
  headers.replaceChildren();
  for (const model of provider?.models ?? [{}]) createRow(models, MODEL_FIELDS, model);
  for (const name of provider?.header_names ?? []) {
    const row = createRow(headers, HEADER_FIELDS, { name });
    row.querySelector('[data-field="value"]').placeholder = "сохранено, оставьте пустым";
  }
  getElement("provider-dialog").showModal();
  getElement(provider ? "provider-name" : "provider-id").focus();
}

// Список своих сервисов под формой выбора: название, адрес и кнопки.
export function showCustomProviders(settings) {
  const list = getElement("custom-list");
  const providers = settings.custom_providers ?? [];
  list.replaceChildren(...providers.map((provider) => {
    const item = document.createElement("li");
    const text = document.createElement("span");
    const title = document.createElement("strong");
    title.textContent = provider.title;
    const details = document.createElement("small");
    const models = provider.models.map((model) => model.name).join(", ");
    details.textContent = `${provider.base_url}, модели: ${models}${provider.has_key ? "" : ", без ключа"}`;
    text.append(title, details);
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "quiet-button";
    edit.textContent = "Изменить";
    edit.addEventListener("click", () => openForm(provider));
    item.append(text, edit);
    if (settings.brain_provider === provider.id) item.classList.add("main");
    return item;
  }));
  list.hidden = !providers.length;
  // Свои сервисы можно выбрать основными в общем списке.
  const select = getElement("provider");
  for (const option of select.querySelectorAll("[data-custom]")) option.remove();
  for (const provider of providers) {
    const option = new Option(`${provider.title}: свой сервис`, provider.id);
    option.dataset.custom = "true";
    option.dataset.title = provider.title;
    select.append(option);
  }
  select.value = settings.brain_provider;
  // Ключ своего сервиса меняется в его форме, а не в общем поле.
  const isCustom = providers.some((provider) => provider.id === settings.brain_provider);
  for (const id of ["key-label", "import-key"]) {
    const element = getElement(id);
    (element.closest(".key-actions") ?? element).hidden = isCustom;
  }
  getElement("api-key").closest(".key-row").hidden = isCustom;
  getElement("custom-key-note").hidden = !isCustom;
}

// call — вызов Python, apply — показать новые настройки, notice — короткое сообщение.
export function setUpCustomProviders(call, apply, notice) {
  getElement("add-provider").addEventListener("click", () => openForm());
  getElement("provider-add-model").addEventListener("click",
    () => createRow(getElement("provider-models"), MODEL_FIELDS).querySelector("input").focus());
  getElement("provider-add-header").addEventListener("click",
    () => createRow(getElement("provider-headers"), HEADER_FIELDS).querySelector("input").focus());
  for (const button of document.querySelectorAll("#provider-dialog [data-close]")) {
    button.addEventListener("click", () => getElement("provider-dialog").close());
  }
  getElement("provider-delete").addEventListener("click", async () => {
    if (!editing) return;
    const updated = await call("delete_custom_provider", editing);
    if (!updated) return;
    getElement("provider-dialog").close();
    apply(updated);
    notice("Сервис удалён вместе с ключом.");
  });
  getElement("provider-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = {
      id: getElement("provider-id").value.trim(),
      title: getElement("provider-name").value.trim(),
      base_url: getElement("provider-url").value.trim(),
      key: getElement("provider-key").value.trim(),
      models: readRows(getElement("provider-models")).filter((model) => model.id || model.name),
      headers: readRows(getElement("provider-headers")),
    };
    const result = await window.pywebview.api.save_custom_provider(data, editing);
    if (result?.error) {
      const error = getElement("provider-error");
      error.textContent = result.error;
      error.hidden = false;
      return;
    }
    getElement("provider-dialog").close();
    apply(result);
    notice(`Сервис «${data.title || data.id}» сохранён. Выберите его основным и проверьте связь.`);
  });
  getElement("provider-dialog").addEventListener("close", () => {
    getElement("provider-key").value = "";
    for (const input of getElement("provider-headers").querySelectorAll("input")) input.value = "";
  });
}
