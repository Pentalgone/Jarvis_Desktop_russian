// Считает ходы Джарвиса в отдельном потоке, поэтому анимация не замирает.

/* global Chess, Checkers, Lines */
importScripts("chess_rules.js", "checkers_rules.js", "line_rules.js");

const ENGINES = {
  chess: ({ state, level }) => Chess.chooseMove(state, level),
  checkers: ({ state, level }) => Checkers.chooseMove(state, level),
  lines: ({ name, board, level, side }) => Lines.chooseMove(name, board, level, side),
};

self.addEventListener("message", ({ data }) => {
  self.postMessage({ id: data.id, move: ENGINES[data.engine](data) });
});
