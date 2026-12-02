// Плавные переходы для заставки. Всё зависит только от времени, поэтому любой
// момент можно показать отдельно, например при проверке.

export const clamp = (value, low = 0, high = 1) => Math.min(high, Math.max(low, value));
export const mix = (from, to, part) => from + (to - from) * part;

export const easeIn = (part) => part ** 4;
export const easeOut = (part) => 1 - (1 - part) ** 3;
export const easeInOut = (part) => part * part * part * (part * (part * 6 - 15) + 10);

// Возвращает долю от 0 до 1: сколько прошло между двумя моментами.
export function progress(time, start, end, ease = easeInOut) {
  return ease(clamp((time - start) / (end - start)));
}

// Вспышка: мгновенно загорается и плавно гаснет.
export function flash(time, start, seconds) {
  return time < start ? 0 : Math.exp(-(time - start) / seconds * 4);
}

// Лампа сначала мигает и только потом загорается ровно.
export function flicker(time, start) {
  const age = time - start;
  if (age < 0) return 0;
  if (age > 0.62) return 1;
  return [0.9, 0, 0.35, 0, 1, 0.2, 0.75][Math.floor(age / 0.09)] ?? 1;
}

// Псевдослучайное число: для одного номера оно всегда одинаковое.
export function pseudoRandom(number) {
  const value = Math.sin(number * 127.1 + 311.7) * 43758.5453;
  return value - Math.floor(value);
}
