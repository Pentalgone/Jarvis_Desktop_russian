// Своя полоса окна: перетаскивание, двойной щелчок, кнопки и края для изменения размера.
// Сами движение и размер выполняет Windows, страница только начинает их.

const DRAG_START_PIXELS = 4;

function call(name, ...values) {
  return window.pywebview?.api?.[name]?.(...values);
}

export function setUpWindowFrame() {
  const bar = document.getElementById("titlebar");
  if (!bar) return;
  const maximize = document.getElementById("window-maximize");
  const showMaximized = (isMaximized) => {
    document.body.classList.toggle("maximized", Boolean(isMaximized));
    maximize.setAttribute("aria-label", isMaximized ? "Вернуть размер" : "Развернуть");
    maximize.title = maximize.getAttribute("aria-label");
  };
  const toggle = async () => showMaximized(await call("window_toggle_maximize"));

  // Тащить окно начинаем, только когда мышь сдвинулась: иначе не сработал бы двойной щелчок.
  let pressed = null;
  bar.addEventListener("mousedown", (event) => {
    if (event.button !== 0 || event.target.closest("button")) return;
    pressed = { x: event.screenX, y: event.screenY };
  });
  window.addEventListener("mousemove", (event) => {
    if (!pressed || !(event.buttons & 1)) {
      pressed = null;
      return;
    }
    if (Math.hypot(event.screenX - pressed.x, event.screenY - pressed.y) < DRAG_START_PIXELS) return;
    pressed = null;
    showMaximized(false);
    call("window_drag");
  });
  window.addEventListener("mouseup", () => { pressed = null; });
  bar.addEventListener("dblclick", (event) => {
    if (!event.target.closest("button")) toggle();
  });

  document.getElementById("window-minimize").addEventListener("click", () => call("window_minimize"));
  maximize.addEventListener("click", toggle);
  document.getElementById("window-close").addEventListener("click", () => call("window_close"));

  for (const edge of document.querySelectorAll("[data-window-edge]")) {
    edge.addEventListener("mousedown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      call("window_resize", edge.dataset.windowEdge);
    });
  }
}
