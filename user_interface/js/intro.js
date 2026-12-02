// Управляет заставкой: запускает её, озвучивает, пропускает и плавно открывает окно.

import { FLIGHTS, IMPACTS, IntroScene, MOMENTS, TICKS } from "./scene/intro_scene.js";
import { clamp } from "./scene/timeline.js";
import { SoundKit } from "./sound/sound_kit.js";

const SKIP_KEYS = new Set(["Escape", "Enter", " "]);
const SKIP_FADE_MILLISECONDS = 450;
// Если за это время 3D не загрузилось, окно откроется без заставки.
const LOAD_LIMIT_MILLISECONDS = 25000;
const CHECK_MILLISECONDS = 500;

function scheduleSounds() {
  const kit = new SoundKit();
  const begin = kit.context.currentTime + 0.05;
  kit.drone(begin, MOMENTS.sealed + 0.4);
  for (const time of MOMENTS.lights) {
    kit.hiss({ start: begin + time, seconds: 0.12, from: 3000, to: 900, peak: 0.3 });
    kit.tone({ start: begin + time, seconds: 0.7, from: 118, to: 112, peak: 0.07, type: "square" });
  }
  for (const [seed, { start, end, power }] of Object.values(FLIGHTS).entries()) {
    kit.servo(begin + start, end - start, power, seed);
  }
  for (const [seed, { time, power }] of IMPACTS.entries()) {
    if (time !== MOMENTS.sealed) kit.clang(begin + time, power * 0.75, seed);
  }
  kit.hiss({
    start: begin + MOMENTS.dive, seconds: MOMENTS.inside - MOMENTS.dive, from: 180, to: 1500,
    peak: 0.5, attack: 1,
  });
  // Маска поднимается, и каждая новая волна пластинок чуть звонче прошлой.
  for (const [number, time] of TICKS.entries()) kit.plates(begin + time, number / TICKS.length, number);
  kit.rise(begin + MOMENTS.rise, MOMENTS.sealed - MOMENTS.rise);
  kit.slam(begin + MOMENTS.sealed);
  kit.powerUp(begin + MOMENTS.eyes, MOMENTS.visor - MOMENTS.eyes);
  kit.tone({ start: begin + MOMENTS.visor, seconds: 1.2, from: 190, to: 44, peak: 0.5 });
  kit.chime(begin + MOMENTS.visor + 0.35, [523, 784, 1047, 1568]);
  kit.chime(begin + MOMENTS.leave, [784, 1175], 0.09);
  return kit;
}

function limitTime(promise, milliseconds) {
  const limit = new Promise((resolve, reject) => {
    setTimeout(() => reject(new Error("заставка загружается слишком долго")), milliseconds);
  });
  return Promise.race([promise, limit]);
}

export class Intro {
  constructor(overlay) {
    this.overlay = overlay;
    this.canvas = overlay.querySelector("canvas");
    this.button = overlay.querySelector("button");
    // Пропуск запоминается сразу: нажать можно ещё до того, как заставка загрузилась.
    this.skipRequested = false;
    this.onSkip = () => {};
    overlay.addEventListener("click", () => this.requestSkip());
    document.addEventListener("keydown", (event) => {
      if (this.overlay.hidden || !SKIP_KEYS.has(event.key)) return;
      // Иначе тот же Enter нажал бы что-нибудь в открывшемся окне.
      event.preventDefault();
      event.stopPropagation();
      this.requestSkip();
    }, true);
  }

  requestSkip() {
    if (this.overlay.hidden) return;
    this.skipRequested = true;
    this.onSkip();
  }

  // Показывает заставку до конца или до пропуска. Ошибка 3D не мешает открыть окно.
  // prepare готовит то, что появится после заставки, пока она ещё не началась.
  async play(theme, { hasSound, prepare }) {
    this.overlay.hidden = false;
    this.overlay.style.opacity = "1";
    // Холст создаём заново: старый уже отдал память видеокарты.
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    this.canvas.replaceWith(canvas);
    this.canvas = canvas;
    let scene = null;
    let sounds = null;
    this.overlay.classList.add("loading");
    const skippedEarly = new Promise((resolve) => {
      this.onSkip = resolve;
      if (this.skipRequested) resolve();
    });
    const prepared = prepare ? prepare() : Promise.resolve();
    try {
      scene = new IntroScene(canvas, theme);
      const loading = prepared.then(() => scene.load()).then(() => true);
      // Если заставку пропустили, загрузка закончится уже без неё.
      loading.catch(() => {});
      const isReady = await limitTime(Promise.race([loading, skippedEarly.then(() => false)]),
        LOAD_LIMIT_MILLISECONDS);
      this.overlay.classList.remove("loading");
      if (isReady && !this.skipRequested) {
        sounds = hasSound ? scheduleSounds() : null;
        await this.run(scene, sounds);
      }
    } catch (error) {
      console.warn("Окно открыто без заставки:", error);
      sounds?.fadeOut();
    }
    this.onSkip = () => {};
    // То, что откроется после заставки, должно быть готово и при пропуске.
    await prepared.catch(() => {});
    this.overlay.classList.remove("loading");
    this.overlay.hidden = true;
    this.skipRequested = false;
    scene?.dispose();
  }

  // Сразу убирает чёрный экран, если заставка не нужна.
  hide() {
    this.overlay.hidden = true;
    this.skipRequested = false;
  }

  run(scene, sounds) {
    return new Promise((resolve, reject) => {
      const startedAt = performance.now();
      let skippedAt = 0;
      let isFinished = false;
      const getTime = () => (performance.now() - startedAt) / 1000;

      const finish = (error) => {
        if (isFinished) return;
        isFinished = true;
        clearInterval(timer);
        sounds?.fadeOut(error ? 0.2 : 1.2);
        if (error) reject(error);
        else resolve();
      };
      const skip = () => {
        if (skippedAt) return;
        skippedAt = performance.now();
        sounds?.fadeOut(0.3);
        sounds = null;
      };
      const draw = () => {
        if (isFinished) return;
        try {
          const time = getTime();
          const skipped = skippedAt ? (performance.now() - skippedAt) / SKIP_FADE_MILLISECONDS : 0;
          const left = clamp((MOMENTS.end - time) / (MOMENTS.end - MOMENTS.leave) * 1.5);
          this.overlay.style.opacity = String(Math.min(left, 1 - clamp(skipped)));
          if (time >= MOMENTS.end || skipped >= 1) {
            finish();
            return;
          }
          scene.show(time);
          requestAnimationFrame(draw);
        } catch (error) {
          finish(error);
        }
      };
      // В свёрнутом окне кадры не рисуются, поэтому время проверяет ещё и таймер.
      const timer = setInterval(() => {
        if (getTime() > MOMENTS.end + 1) finish();
      }, CHECK_MILLISECONDS);
      this.onSkip = skip;
      this.button.focus();
      requestAnimationFrame(draw);
    });
  }
}
