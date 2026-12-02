// Приборы: часы, дата и график загрузки компьютера.

const CLOCK_MILLISECONDS = 1000;
const LOAD_MILLISECONDS = 3000;
// График хранит последние три минуты.
const MAX_POINTS = 60;
const CHART = { width: 400, height: 90, edge: 2 };
const TIME_FORMAT = new Intl.DateTimeFormat("ru", { hour: "2-digit", minute: "2-digit" });
const DATE_FORMAT = new Intl.DateTimeFormat("ru", {
  weekday: "long", day: "numeric", month: "long",
});

const history = { processor: [], memory: [] };

function showClock() {
  const now = new Date();
  document.getElementById("clock-time").textContent = TIME_FORMAT.format(now);
  const date = DATE_FORMAT.format(now);
  document.getElementById("clock-date").textContent = date[0].toUpperCase() + date.slice(1);
}

// Плавная линия: между соседними точками проводим дугу с ровными концами.
function createLine(values) {
  // Линия всегда занимает всю ширину, даже если чисел пока мало.
  const step = CHART.width / (values.length - 1);
  const points = values.map((value, index) => [
    index * step,
    CHART.edge + (1 - value / 100) * (CHART.height - CHART.edge * 2),
  ]);
  return points.map(([x, y], index) => {
    if (!index) return `M${x.toFixed(1)} ${y.toFixed(1)}`;
    const [oldX, oldY] = points[index - 1];
    const middle = ((x + oldX) / 2).toFixed(1);
    return `C${middle} ${oldY.toFixed(1)} ${middle} ${y.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)}`;
  }).join("");
}

function showChart() {
  const chart = document.getElementById("load-chart");
  const find = (name) => chart.querySelector(`[data-chart="${name}"]`);
  const lines = Object.entries(history).map(([name, values]) => [name, createLine(values)]);
  for (const [name, line] of lines) find(name).setAttribute("d", line);
  find("area").setAttribute("d", `${createLine(history.processor)}V${CHART.height}H0Z`);
}

function showLoad(load) {
  for (const meter of document.querySelectorAll("[data-load]")) {
    const value = load[meter.dataset.load];
    if (typeof value !== "number") continue;
    meter.style.setProperty("--value", value);
    meter.querySelector("[data-value]").textContent = `${value}%`;
  }
  for (const [name, values] of Object.entries(history)) {
    if (typeof load[name] !== "number") continue;
    // Одна точка ещё не линия, поэтому первую повторяем.
    if (!values.length) values.push(load[name]);
    values.push(load[name]);
    if (values.length > MAX_POINTS) values.shift();
  }
  if (history.processor.length && history.memory.length) showChart();
}

// getLoad возвращает загрузку или null, если её не удалось узнать.
export function startDashboard(getLoad) {
  showClock();
  setInterval(showClock, CLOCK_MILLISECONDS);
  const update = async () => {
    // В свёрнутом окне приборы не видны, и лишняя работа не нужна.
    if (document.hidden) return;
    const load = await getLoad();
    if (load) showLoad(load);
  };
  update();
  setInterval(update, LOAD_MILLISECONDS);
}
