// Выбор голосового движка без переключения внешности помощника.

export class VoicePicker {
  constructor(dialog, actions) {
    this.dialog = dialog;
    this.actions = actions;
    this.voices = [];
    this.selected = "";
    this.saveSelection = null;
    const find = (name) => dialog.querySelector(`[data-voice="${name}"]`);
    this.parts = {
      title: find("title"),
      choice: find("choice"),
      description: find("description"),
      preview: find("preview"),
      save: find("save"),
      close: find("close"),
    };
    this.parts.choice.addEventListener("change", () => {
      this.setSelection(this.parts.choice.value);
    });
    this.parts.preview.addEventListener("click", () => {
      if (this.selected && this.selected !== "none") this.actions.preview(this.selected);
    });
    this.parts.save.addEventListener("click", () => this.choose());
    this.parts.close.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => this.actions.stop());
  }

  open({ title, voices, selected, select }) {
    this.voices = voices;
    this.selected = selected;
    this.saveSelection = select;
    this.parts.title.textContent = title;
    this.parts.choice.replaceChildren(...voices.map(({ id, title: label }) => {
      const option = document.createElement("option");
      option.value = id;
      option.textContent = label;
      return option;
    }));
    this.parts.choice.value = selected;
    this.updateDescription();
    if (!this.dialog.open) this.dialog.showModal();
  }

  setSelection(id) {
    this.selected = id;
    this.updateDescription();
  }

  updateDescription() {
    const voice = this.voices.find(({ id }) => id === this.selected);
    this.parts.description.textContent = voice?.title ?? "";
    this.parts.preview.disabled = !voice || voice.id === "none";
    this.parts.save.disabled = !voice;
  }

  async choose() {
    if (!this.saveSelection || !this.selected) return;
    this.parts.save.disabled = true;
    try {
      if (await this.saveSelection(this.selected)) this.dialog.close();
    } finally {
      this.parts.save.disabled = false;
    }
  }
}
