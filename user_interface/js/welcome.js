// Знакомство при первом запуске: сначала тема, потом примеры просьб.

import { createAppIcon } from "./icons.js";

export class Welcome {
  // ask отправляет просьбу, openAgents открывает выбор голоса,
  // onFinish запоминает, что знакомство уже показано.
  constructor(dialog, { examples, ask, openAgents, onFinish }) {
    this.dialog = dialog;
    this.onFinish = onFinish;
    this.chosen = null;
    this.steps = [...dialog.querySelectorAll("[data-step]")];
    dialog.querySelector("[data-next]").addEventListener("click", () => this.showStep("start"));
    dialog.querySelector("[data-finish]").addEventListener("click", () => dialog.close());
    dialog.querySelector("[data-agents]").addEventListener("click", () => {
      this.chosen = openAgents;
      dialog.close();
    });
    dialog.querySelector(".welcome-examples").replaceChildren(...examples.map((example) => {
      const button = document.createElement("button");
      button.type = "button";
      const title = document.createElement("span");
      title.textContent = example.title;
      button.append(createAppIcon(example.icon), title);
      button.addEventListener("click", () => {
        this.chosen = () => ask(example.title);
        dialog.close();
      });
      return button;
    }));
  }

  showStep(name) {
    for (const step of this.steps) step.hidden = step.dataset.step !== name;
    this.dialog.querySelector(`[data-step="${name}"] .solid-button`).focus();
  }

  // Ждёт, пока пользователь закончит знакомство или закроет его клавишей Esc.
  show() {
    this.dialog.showModal();
    this.showStep("theme");
    return new Promise((resolve) => {
      this.dialog.addEventListener("close", async () => {
        await this.onFinish();
        resolve();
      }, { once: true });
    });
  }

  // Выполняет то, что пользователь выбрал, когда окно уже полностью готово.
  runChosen() {
    const { chosen } = this;
    this.chosen = null;
    chosen?.();
  }
}
