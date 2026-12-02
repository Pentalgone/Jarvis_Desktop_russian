// Находит место для сферы: у каждого раздела оно своё и отмечено атрибутом data-orb.

// Какую часть места занимает радиус сферы и где её центр по высоте.
// Над проектором сфера выше середины, чтобы под ней поместилось основание.
const PLACES = {
  projector: { size: 0.25, height: 0.42, projector: 1, light: 46 },
  talk: { size: 0.3, height: 0.5, projector: 0, light: 50 },
  stars: { size: 0.17, height: 0.5, projector: 0, light: 52 },
  dock: { size: 0.25, height: 0.5, projector: 0, light: 26 },
};

// Столько длится угасание сферы, когда она переходит к кнопке микрофона или обратно.
const JUMP_MILLISECONDS = 160;

export class OrbPlace {
  constructor(orb) {
    this.orb = orb;
    this.dock = document.querySelector('[data-orb="dock"]');
    this.canvas = document.getElementById("orb");
    this.jumpUntil = 0;
  }

  // Место в открытом разделе, а если его там нет — кнопка микрофона.
  find() {
    const place = document.querySelector(".view:not([hidden]) [data-orb]");
    return place?.offsetWidth ? place : this.dock;
  }

  // Вызывается в каждом кадре, поэтому сфера не отстаёт и при изменении размера окна.
  update() {
    const place = this.find();
    // Между большими местами сфера перелетает. А к кнопке микрофона и обратно она
    // гаснет и появляется уже там: иначе она медленно ползла бы поверх дел и игр.
    if (this.last && place !== this.last && (place === this.dock || this.last === this.dock)) {
      this.jumpUntil = performance.now() + JUMP_MILLISECONDS;
      this.canvas.classList.add("jumping");
    }
    this.last = place;
    if (this.jumpUntil && performance.now() >= this.jumpUntil) {
      this.jumpUntil = 0;
      this.orb.place = null;
      this.canvas.classList.remove("jumping");
    }
    const box = place.getBoundingClientRect();
    // Во время игры кнопки микрофона не видно, и сфере негде встать. Тогда её не видно тоже.
    this.canvas.classList.toggle("away", !box.width);
    if (!box.width) return;
    const { size, height, projector, light } = PLACES[place.dataset.orb];
    const x = box.left + box.width / 2;
    const y = box.top + box.height * height;
    this.orb.setPlace({
      x, y, projector, radius: Math.min(box.width, box.height) * size, kind: place.dataset.orb,
    });
    this.showLight(x, y, light, place === this.dock);
  }

  // Стили меняем, только когда сфера получила новое место.
  showLight(x, y, light, isDocked) {
    const left = `${((x / innerWidth) * 100).toFixed(1)}%`;
    const top = `${((y / innerHeight) * 100).toFixed(1)}%`;
    const key = `${left} ${top} ${light}`;
    if (key === this.key) return;
    this.key = key;
    const { style, classList } = document.body;
    style.setProperty("--orb-x", left);
    style.setProperty("--orb-y", top);
    style.setProperty("--orb-light", `${light}%`);
    classList.toggle("orb-docked", isDocked);
  }
}
