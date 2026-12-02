// Звёзды памяти вокруг сферы. Каждая звезда — то, чему научился Джарвис.

const ORBIT_RADIUS = 1.24;
const NEW_STAR_SECONDS = 5;
const MAX_LABEL_LENGTH = 34;
const CLICK_DISTANCE = 22;
const CAMERA_DISTANCE = 3.2;
const LABEL_MARGIN = 10;
const MIN_SPHERE_RADIUS = 60;
// В разделе «Память» подписи стоят столбиками слева и справа от сферы.
const CALLOUT_DISTANCE = 1.62;
const CALLOUT_STEP = 30;
const LINE_HEIGHT = 19;
const CALLOUTS_PER_SIDE = 7;
const TILT_COS = 0.94;
const TILT_SIN = 0.34;

// Превращает текст в число от 0 до 1. Одинаковый текст всегда даёт одно место
// на сфере, поэтому после перезапуска звёзды остаются там же.
function textToNumber(text, seed) {
  let hash = 2166136261 ^ seed;
  for (const character of text) {
    hash = Math.imul(hash ^ character.codePointAt(0), 16777619);
  }
  hash = Math.imul(hash ^ (hash >>> 15), 2246822507);
  return ((hash ^ (hash >>> 13)) >>> 0) / 4294967296;
}

function shorten(text) {
  return text.length > MAX_LABEL_LENGTH ? `${text.slice(0, MAX_LABEL_LENGTH - 1)}…` : text;
}

// Укорачивает подпись, чтобы она не вышла за край ниши.
function fitText(context, text, width) {
  let shown = text;
  while (shown.length > 1 && context.measureText(shown).width > width) {
    shown = `${shown.slice(0, -2)}…`;
  }
  return shown;
}

// Делит длинную подпись на две строки по словам.
function splitText(context, text, width) {
  if (context.measureText(text).width <= width) return [text];
  const words = text.split(" ");
  let first = words.shift();
  while (words.length && context.measureText(`${first} ${words[0]}`).width <= width) {
    first += ` ${words.shift()}`;
  }
  return [first, words.join(" ")].filter(Boolean).map((line) => fitText(context, line, width));
}

export class MemoryMap {
  constructor(canvas, onStarClick) {
    this.canvas = canvas;
    this.context = canvas.getContext("2d");
    this.stars = new Map();
    this.hasLoaded = false;
    this.pointer = null;
    // В разделе «Память» подписаны все ближние звёзды.
    this.showLabels = false;

    // Холст лежит поверх окна и не ловит нажатия. Поэтому следим за курсором сами,
    // но только в нише, где висит сфера.
    document.addEventListener("pointermove", (event) => {
      const stage = this.trackPointer(event);
      if (stage) stage.style.cursor = this.findStar() ? "pointer" : "default";
    });
    document.addEventListener("click", (event) => {
      const star = this.trackPointer(event) && this.findStar();
      if (star) onStarClick(star.key);
    });
  }

  trackPointer({ target, clientX, clientY }) {
    const stage = target instanceof Element ? target.closest(".stage") : null;
    this.pointer = stage ? { x: clientX, y: clientY } : null;
    return stage;
  }

  // items — список записей { key, text } из памяти.
  setItems(items) {
    const updatedStars = new Map();
    for (const { key, text } of items) {
      const height = textToNumber(key, 1) * 1.5 - 0.75;
      const ring = Math.sqrt(1 - height * height);
      const angle = textToNumber(key, 2) * Math.PI * 2;
      updatedStars.set(key, this.stars.get(key) ?? {
        key,
        label: shorten(text),
        position: [Math.cos(angle) * ring, height, Math.sin(angle) * ring],
        // При запуске прошлые звёзды не вспыхивают, вспыхивают только новые.
        age: this.hasLoaded ? 0 : NEW_STAR_SECONDS,
      });
    }
    this.stars = updatedStars;
    this.hasLoaded = true;
  }

  findStar() {
    if (!this.pointer || !this.isShown) return null;
    let closest = null;
    let closestDistance = CLICK_DISTANCE;
    for (const star of this.stars.values()) {
      const distance = Math.hypot(star.x - this.pointer.x, star.y - this.pointer.y);
      if (star.depth > -0.2 && distance < closestDistance) {
        closest = star;
        closestDistance = distance;
      }
    }
    return closest;
  }

  draw(orb, deltaSeconds) {
    const { canvas, context } = this;
    const pixelRatio = Math.min(devicePixelRatio, 2);
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const pixelWidth = Math.round(width * pixelRatio);
    const pixelHeight = Math.round(height * pixelRatio);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
    }
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, width, height);

    // Когда сфера в строке команд, звёздам вокруг неё тесно, и они гаснут.
    if (orb.assembly < 1 || !orb.place || orb.place.radius < MIN_SPHERE_RADIUS) {
      this.isShown = false;
      return;
    }
    this.isShown = true;
    const { x, y, radius } = orb.place;
    const center = { x, y };

    for (const star of this.stars.values()) {
      star.age += deltaSeconds;
      this.placeStar(star, orb.rotation, center, radius);
    }

    const hovered = this.findStar();
    const color = orb.color.map((value) => Math.round(value * 255)).join(", ");
    // Сначала рисуем дальние звёзды, чтобы ближние оказались поверх них.
    const ordered = [...this.stars.values()].sort((a, b) => a.depth - b.depth);
    for (const star of ordered) this.drawStar(star, star === hovered, color, width);
    if (this.showLabels) this.drawCallouts(ordered, center, radius, color, width);
  }

  placeStar(star, rotation, center, radius) {
    // Поворот и наклон такие же, как у частиц в orb.js, поэтому звёзды не «отклеиваются».
    const [x, y, z] = star.position;
    const cos = Math.cos(rotation);
    const sin = Math.sin(rotation);
    const turnedX = cos * x + sin * z;
    const turnedZ = -sin * x + cos * z;
    const tiltedY = TILT_COS * y + TILT_SIN * turnedZ;
    const tiltedZ = -TILT_SIN * y + TILT_COS * turnedZ;

    const project = (distance) => {
      const scale = (CAMERA_DISTANCE / (CAMERA_DISTANCE - tiltedZ * distance)) * radius * distance;
      // На экране ось Y направлена вниз, а в WebGL — вверх.
      return { x: center.x + turnedX * scale, y: center.y - tiltedY * scale };
    };
    Object.assign(star, project(ORBIT_RADIUS), { surface: project(1), depth: tiltedZ });
  }

  drawStar(star, isHovered, color, width) {
    const { context } = this;
    const newness = Math.max(0, 1 - star.age / NEW_STAR_SECONDS);
    const front = Math.max(0, Math.min(1, (star.depth + 1) / 2));
    const opacity = Math.min(1, 0.2 + front * 0.7 + newness);
    const size = 2 + front * 1.8 + newness * 5 + (isHovered ? 2 : 0);

    context.strokeStyle = `rgba(${color}, ${opacity * 0.4})`;
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(star.surface.x, star.surface.y);
    context.lineTo(star.x, star.y);
    context.stroke();

    const glow = context.createRadialGradient(star.x, star.y, 0, star.x, star.y, size * 4);
    glow.addColorStop(0, `rgba(255, 246, 222, ${opacity})`);
    glow.addColorStop(0.25, `rgba(${color}, ${opacity * 0.8})`);
    glow.addColorStop(1, `rgba(${color}, 0)`);
    context.fillStyle = glow;
    context.beginPath();
    context.arc(star.x, star.y, size * 4, 0, Math.PI * 2);
    context.fill();

    if (!isHovered && (newness === 0 || this.showLabels)) return;
    context.font = '15px "Segoe UI", sans-serif';
    context.textBaseline = "middle";
    const labelWidth = context.measureText(star.label).width;
    // Не даём подписи выйти за край даже на узком экране.
    const maxX = Math.max(LABEL_MARGIN, width - labelWidth - LABEL_MARGIN);
    const labelX = Math.max(LABEL_MARGIN, Math.min(star.x + 14, maxX));
    context.fillStyle = `rgba(255, 224, 168, ${isHovered ? 1 : Math.min(1, newness * 3)})`;
    context.fillText(star.label, labelX, star.y - 16);
  }
  // Линии ведут от звёзд к подписям. Звезда остаётся на своей стороне, пока не уйдёт
  // заметно дальше середины, поэтому подписи не прыгают.
  drawCallouts(stars, center, radius, color, width) {
    const { context } = this;
    // Справа край окна, а слева на таком же расстоянии кончается ниша.
    const space = width - center.x - radius * CALLOUT_DISTANCE - LABEL_MARGIN * 4;
    for (const star of stars) {
      const shift = (star.x - center.x) / radius;
      if (!star.side || Math.abs(shift) > 0.25) star.side = shift < 0 ? -1 : 1;
    }
    context.font = '15px "Segoe UI", sans-serif';
    context.textBaseline = "middle";
    for (const side of [-1, 1]) {
      const items = stars.filter((star) => star.side === side).slice(-CALLOUTS_PER_SIDE)
        .sort((first, second) => first.y - second.y);
      const x = center.x + side * radius * CALLOUT_DISTANCE;
      context.textAlign = side < 0 ? "right" : "left";
      items.forEach((star, index) => {
        const y = center.y + (index - (items.length - 1) / 2) * CALLOUT_STEP * 1.6;
        // Подпись плавно переезжает, когда звёзды меняются местами.
        star.calloutY = star.calloutY === undefined ? y : star.calloutY + (y - star.calloutY) * 0.08;
        const opacity = 0.35 + Math.max(0, star.depth) * 0.5;
        context.strokeStyle = `rgba(${color}, ${opacity})`;
        context.beginPath();
        context.moveTo(star.x, star.y);
        context.lineTo(x - side * 34, star.calloutY);
        context.lineTo(x, star.calloutY);
        context.stroke();
        context.fillStyle = "rgba(255, 240, 225, 0.92)";
        const lines = splitText(context, star.label, space);
        lines.forEach((line, number) => {
          const lineY = star.calloutY + (number - (lines.length - 1) / 2) * LINE_HEIGHT;
          context.fillText(line, x + side * LABEL_MARGIN, lineY);
        });
      });
    }
    context.textAlign = "left";
  }
}
