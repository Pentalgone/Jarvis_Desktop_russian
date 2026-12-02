// Звуки создаются формулами, поэтому готовые записи не нужны.

import { pseudoRandom } from "../scene/timeline.js";

const NOISE_SECONDS = 2;
const IMPULSE_SECONDS = 2.4;
const QUIET = 0.0001;

// Случайные числа звучат как шипение. Из него получаются удары и моторы.
function createNoise(context) {
  const buffer = context.createBuffer(
    1, context.sampleRate * NOISE_SECONDS, context.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let index = 0; index < samples.length; index += 1) samples[index] = Math.random() * 2 - 1;
  return buffer;
}

// Затихающий шум превращает сухой звук в звук большого ангара.
function createHall(context) {
  const length = context.sampleRate * IMPULSE_SECONDS;
  const buffer = context.createBuffer(2, length, context.sampleRate);
  for (let channel = 0; channel < 2; channel += 1) {
    const samples = buffer.getChannelData(channel);
    for (let index = 0; index < length; index += 1) {
      samples[index] = (Math.random() * 2 - 1) * (1 - index / length) ** 3.2;
    }
  }
  const hall = context.createConvolver();
  hall.buffer = buffer;
  return hall;
}

export class SoundKit {
  constructor(volume = 0.5) {
    this.context = new AudioContext();
    this.noise = createNoise(this.context);
    this.output = this.context.createGain();
    this.output.gain.value = volume;
    // Не даёт одновременным ударам хрипеть.
    const limiter = this.context.createDynamicsCompressor();
    limiter.threshold.value = -12;
    limiter.ratio.value = 12;
    const hall = createHall(this.context);
    const hallVolume = this.context.createGain();
    hallVolume.gain.value = 0.32;
    this.output.connect(limiter);
    this.output.connect(hall).connect(hallVolume).connect(limiter);
    limiter.connect(this.context.destination);
  }

  // Громкость быстро растёт до peak и плавно падает.
  shape(start, seconds, peak, attack = 0.004) {
    const gain = this.context.createGain();
    gain.gain.setValueAtTime(QUIET, start);
    gain.gain.exponentialRampToValueAtTime(Math.max(peak, QUIET), start + attack);
    gain.gain.exponentialRampToValueAtTime(QUIET, start + Math.max(seconds, attack + 0.01));
    gain.connect(this.output);
    return gain;
  }

  // Тон, который скользит от одной высоты к другой.
  tone({ start, seconds, from, to = from, peak, attack, type = "sine" }) {
    const oscillator = this.context.createOscillator();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(from, start);
    oscillator.frequency.exponentialRampToValueAtTime(Math.max(to, 1), start + seconds);
    oscillator.connect(this.shape(start, seconds, peak, attack));
    oscillator.start(start);
    oscillator.stop(start + seconds + 0.05);
  }

  hiss({ start, seconds, from, to = from, sharpness = 1, peak, attack, type = "bandpass" }) {
    const source = this.context.createBufferSource();
    source.buffer = this.noise;
    source.loop = true;
    const filter = this.context.createBiquadFilter();
    filter.type = type;
    filter.Q.value = sharpness;
    filter.frequency.setValueAtTime(from, start);
    filter.frequency.exponentialRampToValueAtTime(to, start + seconds);
    source.connect(filter).connect(this.shape(start, seconds, peak, attack));
    source.start(start, pseudoRandom(start) * NOISE_SECONDS);
    source.stop(start + seconds + 0.05);
  }

  // Металл звенит на нескольких высотах, которые не складываются в мелодию.
  clang(start, power, seed = 0) {
    const base = 210 + pseudoRandom(seed) * 190 - power * 40;
    for (const [number, ratio] of [1, 1.51, 2.37, 3.19, 4.62, 6.1].entries()) {
      this.tone({
        start, seconds: (0.75 - number * 0.09) * (0.6 + power * 0.5), from: base * ratio,
        to: base * ratio * 0.985, peak: 0.11 * power / (1 + number * 0.55),
      });
    }
    this.hiss({ start, seconds: 0.09, from: 5200, to: 1400, peak: 0.5 * power });
    this.tone({ start, seconds: 0.24, from: 135, to: 46, peak: 0.55 * power });
  }

  servo(start, seconds, power, seed = 0) {
    const base = 150 + pseudoRandom(seed + 0.5) * 120;
    this.tone({
      start, seconds, from: base, to: base * 2.6, peak: 0.035 * power,
      attack: seconds * 0.5, type: "sawtooth",
    });
    this.hiss({
      start, seconds, from: 700, to: 2800, sharpness: 5, peak: 0.12 * power,
      attack: seconds * 0.6,
    });
  }

  // Маленькие пластинки со звоном встают на место одна за другой.
  plates(start, height, seed = 0) {
    for (let number = 0; number < 4; number += 1) {
      const random = pseudoRandom(seed * 4 + number);
      const time = start + number * 0.021 + random * 0.012;
      const tone = 1500 + height * 1500 + random * 1400;
      this.tone({ start: time, seconds: 0.09, from: tone, to: tone * 0.8, peak: 0.045 });
      this.hiss({
        start: time, seconds: 0.035, from: 4200 + random * 3000, sharpness: 2, peak: 0.16,
      });
    }
  }

  // Гул нарастает, пока поднимается маска.
  rise(start, seconds) {
    this.tone({
      start, seconds, from: 70, to: 260, peak: 0.07, attack: seconds * 0.8, type: "sawtooth",
    });
    this.hiss({
      start, seconds, from: 350, to: 3600, sharpness: 3, peak: 0.16, attack: seconds * 0.85,
    });
  }

  slam(start) {
    this.clang(start, 1.5, 7);
    this.clang(start + 0.055, 0.9, 11);
    this.tone({ start, seconds: 1.5, from: 92, to: 27, peak: 1 });
    this.hiss({ start, seconds: 0.5, from: 900, to: 90, peak: 0.9, type: "lowpass" });
    // После удара замки с шипением закрывают шлем.
    this.hiss({ start: start + 0.2, seconds: 0.55, from: 6500, to: 2600, peak: 0.2, attack: 0.05 });
  }

  powerUp(start, seconds) {
    for (const [number, ratio] of [1, 1.5, 2, 3].entries()) {
      this.tone({
        start, seconds, from: 70 * ratio, to: 230 * ratio, peak: 0.15 / (1 + number),
        attack: seconds * 0.75, type: number ? "sine" : "triangle",
      });
    }
    this.hiss({
      start, seconds, from: 300, to: 7000, sharpness: 2.5, peak: 0.14, attack: seconds * 0.85,
    });
  }

  chime(start, notes, peak = 0.12) {
    for (const [number, note] of notes.entries()) {
      const time = start + number * 0.085;
      this.tone({ start: time, seconds: 0.7, from: note, peak });
      this.tone({ start: time, seconds: 0.35, from: note * 2, peak: peak * 0.35 });
    }
  }

  drone(start, seconds) {
    for (const frequency of [43, 43.6, 64.8]) {
      this.tone({ start, seconds, from: frequency, peak: 0.16, attack: 1.6, type: "triangle" });
    }
    this.hiss({
      start, seconds, from: 160, to: 240, sharpness: 0.6, peak: 0.16, attack: 1.8,
      type: "lowpass",
    });
  }

  // Плавно выключает всё, что ещё звучит.
  fadeOut(seconds = 0.4) {
    const { context, output } = this;
    output.gain.cancelScheduledValues(context.currentTime);
    output.gain.setTargetAtTime(0, context.currentTime, seconds / 4);
    setTimeout(() => context.close(), seconds * 1000 + 300);
  }
}
