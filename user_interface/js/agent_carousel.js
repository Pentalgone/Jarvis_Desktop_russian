// Окно выбора агента: листание, прослушивание и выбор голоса.

import { getAgent } from "./agents.js";
import { AgentScene } from "./scene/agent_scene.js";
import { clamp } from "./scene/timeline.js";

const DRAG_PIXELS_PER_AGENT = 260;
const CLICK_LIMIT_PIXELS = 6;
const WHEEL_PAUSE_MILLISECONDS = 260;
const MAX_FRAME_SECONDS = 0.05;

export class AgentCarousel {
  // actions: select(id) — выбрать, preview(id) — послушать, stop() — замолчать,
  // getLevel(now) — громкость голоса сейчас.
  constructor(dialog, actions) {
    this.dialog = dialog;
    this.actions = actions;
    const find = (name) => dialog.querySelector(`[data-agent="${name}"]`);
    this.parts = {
      stage: find("stage"), title: find("title"), name: find("name"), voice: find("voice"),
      character: find("character"), dots: find("dots"), previous: find("previous"),
      next: find("next"), preview: find("preview"), choose: find("choose"), loading: find("loading"),
    };
    this.parts.previous.addEventListener("click", () => this.move(-1));
    this.parts.next.addEventListener("click", () => this.move(1));
    this.parts.preview.addEventListener("click", () => actions.preview(this.getVoice().id));
    this.parts.choose.addEventListener("click", () => this.choose());
    find("close").addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => this.stop());
    dialog.addEventListener("keydown", (event) => this.onKey(event));
    this.parts.stage.addEventListener("wheel", (event) => this.onWheel(event), { passive: false });
    this.setUpDragging();
  }

  getVoice() {
    return this.voices[this.index];
  }

  // voices — голоса { id, title }, selected — выбранный сейчас.
  async open({ title, voices, selected, theme }) {
    this.voices = voices;
    this.selected = selected;
    this.index = Math.max(0, voices.findIndex(({ id }) => id === selected));
    this.parts.title.textContent = title;
    this.createDots();
    this.showAgent();
    this.dialog.showModal();
    this.parts.choose.focus();
    // Холст создаём заново: прошлый уже отдал память видеокарты.
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    this.parts.stage.replaceChildren(canvas);
    this.parts.stage.classList.remove("no-webgl");
    this.parts.loading.hidden = false;
    let scene = null;
    try {
      scene = new AgentScene(canvas, theme);
      this.scene = scene;
      this.previousTime = performance.now();
      requestAnimationFrame((now) => this.draw(now, scene));
      await scene.load(voices.map(({ id }) => id), this.index);
    } catch (error) {
      console.warn("Агенты показаны без 3D:", error);
      this.parts.stage.classList.add("no-webgl");
      if (this.scene === scene) this.scene = null;
      if (!scene?.isDisposed) scene?.dispose();
    }
    this.parts.loading.hidden = true;
  }

  createDots() {
    this.parts.dots.replaceChildren(...this.voices.map(({ id }, index) => {
      const dot = document.createElement("button");
      dot.type = "button";
      dot.setAttribute("aria-label", getAgent(id).name);
      dot.addEventListener("click", () => this.show(index));
      return dot;
    }));
  }

  move(step) {
    this.show(this.index + step);
  }

  show(index) {
    const next = clamp(index, 0, this.voices.length - 1);
    if (next === this.index) return;
    this.index = next;
    this.actions.stop();
    this.showAgent();
  }

  showAgent() {
    const voice = this.getVoice();
    const { name, character } = getAgent(voice.id);
    const { parts } = this;
    parts.name.textContent = name;
    parts.voice.textContent = voice.title;
    parts.character.textContent = character;
    parts.previous.disabled = this.index === 0;
    parts.next.disabled = this.index === this.voices.length - 1;
    const isSelected = voice.id === this.selected;
    parts.choose.textContent = isSelected ? "Уже выбран" : "Выбрать";
    parts.choose.classList.toggle("chosen", isSelected);
    parts.preview.hidden = voice.id === "none";
    [...parts.dots.children].forEach((dot, index) => {
      dot.setAttribute("aria-current", String(index === this.index));
    });
    if (this.scene) this.scene.target = this.index;
  }

  async choose() {
    const { id } = this.getVoice();
    if (id !== this.selected && !(await this.actions.select(id))) return;
    this.dialog.close();
  }

  onKey(event) {
    const steps = { ArrowLeft: -1, ArrowRight: 1 };
    if (!(event.key in steps)) return;
    event.preventDefault();
    this.move(steps[event.key]);
  }

  onWheel(event) {
    event.preventDefault();
    const now = performance.now();
    // Колёсико присылает много событий подряд, а листать нужно по одному агенту.
    if (now - (this.wheelAt ?? 0) < WHEEL_PAUSE_MILLISECONDS) return;
    this.wheelAt = now;
    this.move(Math.sign(event.deltaY || event.deltaX));
  }

  setUpDragging() {
    const { stage } = this.parts;
    let start = null;
    stage.addEventListener("pointerdown", (event) => {
      if (!this.scene) return;
      start = { x: event.clientX, index: this.index };
      stage.setPointerCapture(event.pointerId);
    });
    stage.addEventListener("pointermove", (event) => {
      if (!this.scene) return;
      const { width, height } = stage.getBoundingClientRect();
      this.scene.pointer.x = (event.offsetX / width) * 2 - 1;
      this.scene.pointer.y = (event.offsetY / height) * 2 - 1;
      if (!start) return;
      // Пока агентов тянут, зал едет вслед за пальцем или мышью.
      const shift = (start.x - event.clientX) / DRAG_PIXELS_PER_AGENT;
      this.scene.target = clamp(start.index + shift, -0.35, this.voices.length - 0.65);
    });
    const finish = (event) => {
      if (!start || !this.scene) return;
      const shift = start.x - event.clientX;
      const { index } = start;
      start = null;
      if (Math.abs(shift) < CLICK_LIMIT_PIXELS) {
        // Щелчок по соседу слева или справа выбирает его.
        const place = event.offsetX / stage.clientWidth;
        if (place < 0.3) this.move(-1);
        else if (place > 0.7) this.move(1);
      } else {
        this.show(Math.round(index + shift / DRAG_PIXELS_PER_AGENT));
      }
      this.scene.target = this.index;
    };
    stage.addEventListener("pointerup", finish);
    stage.addEventListener("pointercancel", finish);
  }

  draw(now, scene) {
    if (this.scene !== scene) return;
    const deltaSeconds = Math.min((now - this.previousTime) / 1000, MAX_FRAME_SECONDS);
    this.previousTime = now;
    scene.update(now / 1000, deltaSeconds, this.actions.getLevel(now));
    scene.draw();
    requestAnimationFrame((next) => this.draw(next, scene));
  }

  stop() {
    this.actions.stop();
    const { scene } = this;
    this.scene = null;
    if (scene && !scene.isDisposed) scene.dispose();
  }
}
