// Значки, которые рисуются кодом: для быстрых команд, игр и агентов.

const ICONS = {
  chat: "M4 5h16v11H10l-5 4v-4H4z",
  memory:
    "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"
    + "M5 4.5a1.500 1.500 0 1 0 0 3 1.500 1.500 0 0 0 0-3z"
    + "M19 5.500a1.500 1.500 0 1 0 0 3 1.500 1.500 0 0 0 0-3z"
    + "M17 17.500a1.500 1.500 0 1 0 0 3 1.500 1.500 0 0 0 0-3zM6.200 7l3.500 3"
    + "M17.600 7.900l-3 2.300M16.200 17.700l-2.400-3.200",
  games:
    "M8 8h8a5 5 0 0 1 5 5v1.5a2.5 2.5 0 0 1-4.6 1.4L15 14H9l-1.4 1.9A2.5 2.5 0 0 1 3 14.5V13a5 5 0 0 1 5-5z",
  tasks: "m4 7 1.5 1.5L8 6M4 16l1.5 1.5L8 15M11.5 7.5H20M11.5 16.5H20",
  settings: "M4 8h9M17 8h3M4 16h3M11 16h9M15 6v4M9 14v4",
  theme:
    "M12 3a9 9 0 1 0 0 18c1.6 0 2-1 1.4-2-.8-1.4.2-3 1.8-3H18a3 3 0 0 0 3-3c0-5.500-4-10-9-10z"
    + "M7.500 11v.01M10 7v.01M15 7.500v.01",
  agent: "M7 4h10l3 5-2 8-6 4-6-4-2-8zM8 11l3 1.500M16 11l-3 1.500M10 17h4",
  helmet: "M5 12a7 7 0 0 1 14 0v4l-3 4H8l-3-4zM5 12h14M9 15h1M14 15h1",
  microphone:
    "M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3z"
    + "M5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3",
  delete: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10.500 11v5M13.500 11v5",
  note: "M6 3h9l4 4v14H6zM15 3v4h4M9 12h6M9 16h4",
  home: "M4 11l8-7 8 7v9h-5v-6H9v6H4z",
  slides: "M3 5h18v11H3zM12 16v4M8 20h8M7 12l3-3 2 2 4-4",
  picture: "M4 5h16v14H4zM8.500 9.500v.01M4 17l5-5 4 4 3-2.500 4 3.500",
  graph: "M4 4v16h16M7 8c1 9 8 9 10-2",
  weather: "M7 18h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 11.500 3.300 3.300 0 0 0 7 18z",
  send: "M12 19V5M6 11l6-6 6 6",
  folder: "M3 6h6l2 2h10v11H3z",
  spark: "M12 3l1.800 6.200L20 11l-6.200 1.800L12 19l-1.800-6.200L4 11l6.200-1.800z",
  chess: "M9 20h7M10 17h5l1-5-3-6-1-2-1 2-4 3-1 3 2 1 3-2-1 3z",
  checkers:
    "M12 5c4 0 7 1.500 7 3.500S16 12 12 12 5 10.500 5 8.500 8 5 12 5z"
    + "M5 8.500v6C5 16.500 8 18 12 18s7-1.500 7-3.500v-6",
  tic_tac_toe: "M9 4v16M15 4v16M4 9h16M4 15h16",
  four_in_row:
    "M6 15.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z"
    + "M10 11.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z"
    + "M14 7.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z"
    + "M18 3.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM4 21h16",
  minesweeper:
    "M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM12 3v2M12 19v2M3 12h2M19 12h2M5.600 5.600 7 7"
    + "M17 17l1.400 1.400M18.400 5.600 17 7M7 17l-1.400 1.400",
  guess_word: "M5 19 11 5h2l6 14M8 14h8",
  pomodoro: "M12 6a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM12 9v4l3 2M9 3h6",
};

export function createIcon(name) {
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name] ?? ICONS.spark);
  icon.append(path);
  return icon;
}

// Цвета иконок. Похожие действия отличаются с первого взгляда.
const TONES = {
  slides: "orange", picture: "violet", tasks: "green", graph: "blue", weather: "sky",
  pomodoro: "red", note: "amber", chat: "blue", memory: "pink", games: "violet", home: "slate",
  settings: "slate", agent: "red", helmet: "red", microphone: "sky", folder: "amber",
  theme: "pink", send: "orange", spark: "orange", chess: "amber", checkers: "red",
  tic_tac_toe: "blue", four_in_row: "violet", minesweeper: "green", guess_word: "sky",
};

// Цветная объёмная иконка, как у программ.
export function createAppIcon(name) {
  const tile = document.createElement("span");
  tile.className = "app-icon";
  tile.dataset.tone = TONES[name] ?? "slate";
  tile.append(createIcon(name));
  return tile;
}
