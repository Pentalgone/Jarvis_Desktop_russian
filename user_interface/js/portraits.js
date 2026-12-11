// Портреты агентов. Это готовые снимки 3D-роботов, поэтому окно не тратит на них время.
// Новые снимки делает программа tools/create_portraits.py.

import { getAgent } from "./agents.js";

// Записывает цвет агента так, как его ждут стили: «красный зелёный синий».
function getStyleColor(color) {
  return [16, 8, 0].map((shift) => (color >> shift) & 255).join(" ");
}

export function showPortrait(image, id) {
  image.dataset.agentId = id;
  const color = getStyleColor(getAgent(id).palette.armour);
  (image.closest(".agent-card") ?? image).style.setProperty("--agent", color);
  image.onerror = () => { image.hidden = true; };
  image.onload = () => { image.hidden = false; };
  image.src = id === "recordings"\n    ? "images/agents/jarvis-android.svg"\n    : `images/agents/${encodeURIComponent(id)}.webp`;
}
