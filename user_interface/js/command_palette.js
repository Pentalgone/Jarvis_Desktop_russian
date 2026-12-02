// Быстрые команды: поиск по разделам, темам, играм и просьбам. Открываются по Ctrl+K.

import { createAppIcon } from "./icons.js";

const MAX_ITEMS = 40;
// Что написать справа от команды.
const KINDS = {
  Разделы: "Раздел", Действия: "Действие", Темы: "Тема", Игры: "Игра",
};

const simplify = (text) => text.toLowerCase().replaceAll("ё", "е").trim();

export class CommandPalette {
  // getItems возвращает команды { group, title, hint, icon, words, run }.
  // ask отправляет Джарвису текст, который не похож ни на одну команду.
  constructor(dialog, { getItems, ask }) {
    this.dialog = dialog;
    this.getItems = getItems;
    this.ask = ask;
    this.items = [];
    this.input = dialog.querySelector("input");
    this.list = dialog.querySelector("ul");
    this.input.addEventListener("input", () => this.render());
    this.input.addEventListener("keydown", (event) => this.onKey(event));
    dialog.addEventListener("click", (event) => {
      // Нажатие мимо окна попадает в сам dialog.
      if (event.target === dialog) dialog.close();
    });
    document.addEventListener("keydown", (event) => {
      // В русской раскладке у этой клавиши другая буква, поэтому проверяем её место.
      const isShortcut = (event.ctrlKey || event.metaKey) && event.code === "KeyK";
      if (!isShortcut) return;
      event.preventDefault();
      if (dialog.open) dialog.close();
      else this.open();
    });
  }

  open() {
    // Поверх другого окна быстрые команды не нужны.
    if (document.querySelector("dialog[open], .intro:not([hidden])")) return;
    this.items = this.getItems();
    this.input.value = "";
    this.render();
    this.dialog.showModal();
    this.input.focus();
  }

  findItems() {
    const words = simplify(this.input.value).split(/\s+/).filter(Boolean);
    const found = this.items.filter(({ group, title, hint = "", words: extra = "" }) => {
      const text = simplify(`${group} ${title} ${hint} ${extra}`);
      return words.every((word) => text.includes(word));
    });
    const request = this.input.value.trim();
    if (request) {
      // Любой текст можно сразу отправить Джарвису.
      found.push({
        group: "Спросить Джарвиса", title: request, icon: "send", run: () => this.ask(request),
      });
    }
    return found.slice(0, MAX_ITEMS);
  }

  render() {
    this.found = this.findItems();
    this.selected = 0;
    const rows = [];
    let group = "";
    this.found.forEach((item, index) => {
      if (item.group !== group) {
        group = item.group;
        const title = document.createElement("li");
        title.className = "palette-title";
        title.setAttribute("role", "presentation");
        title.textContent = group;
        rows.push(title);
      }
      rows.push(this.createRow(item, index));
    });
    this.list.replaceChildren(...rows);
    this.list.scrollTop = 0;
    this.showSelected();
  }

  createRow(item, index) {
    const row = document.createElement("li");
    row.id = `palette-item-${index}`;
    row.className = "palette-item";
    row.setAttribute("role", "option");
    const title = document.createElement("span");
    title.textContent = item.title;
    const hint = document.createElement("small");
    hint.textContent = item.hint ?? "";
    const kind = document.createElement("span");
    kind.textContent = KINDS[item.group] ?? "Просьба";
    row.append(createAppIcon(item.icon), title, hint, kind);
    row.addEventListener("click", () => this.run(index));
    row.addEventListener("pointermove", () => {
      if (this.selected === index) return;
      this.selected = index;
      this.showSelected();
    });
    return row;
  }

  showSelected() {
    const rows = [...this.list.querySelectorAll(".palette-item")];
    rows.forEach((row, index) => {
      row.setAttribute("aria-selected", String(index === this.selected));
    });
    rows[this.selected]?.scrollIntoView({ block: "nearest" });
    this.input.setAttribute(
      "aria-activedescendant", rows.length ? `palette-item-${this.selected}` : "");
  }

  onKey(event) {
    const steps = { ArrowDown: 1, ArrowUp: -1 };
    if (event.key === "Enter") {
      event.preventDefault();
      this.run(this.selected);
    } else if (event.key in steps && this.found.length) {
      event.preventDefault();
      const { length } = this.found;
      this.selected = (this.selected + steps[event.key] + length) % length;
      this.showSelected();
    }
  }

  run(index) {
    const item = this.found[index];
    if (!item) return;
    this.dialog.close();
    item.run();
  }
}
