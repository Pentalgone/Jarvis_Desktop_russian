// Правила крестиков-ноликов и «Четырёх в ряд» и ходы Джарвиса. Этот файл ничего не рисует.
//
// Поле — массив клеток по строкам сверху вниз: 0 — пусто, 1 — игрок, 2 — Джарвис.

const Lines = (() => {
  const WIN = 100000;
  const GAMES = {
    tic_tac_toe: { columns: 3, rows: 3, length: 3, depths: { 1: 1, 2: 3, 3: 9 } },
    tic_tac_toe_big: { columns: 5, rows: 5, length: 4, depths: { 1: 1, 2: 2, 3: 4 } },
    four_in_row: { columns: 7, rows: 6, length: 4, falls: true, depths: { 1: 1, 2: 4, 3: 7 } },
  };
  // Как часто Джарвис ходит наугад. На сложном уровне — никогда.
  const MISTAKES = { 1: 0.45, 2: 0.08, 3: 0 };

  // Находит все возможные линии нужной длины.
  function findLines({ columns, rows, length }) {
    const lines = [];
    for (let y = 0; y < rows; y += 1) {
      for (let x = 0; x < columns; x += 1) {
        for (const [dx, dy] of [[1, 0], [0, 1], [1, 1], [-1, 1]]) {
          const lastX = x + dx * (length - 1);
          const lastY = y + dy * (length - 1);
          if (lastX < 0 || lastX >= columns || lastY >= rows) continue;
          lines.push(Array.from({ length }, (_, i) => (y + dy * i) * columns + x + dx * i));
        }
      }
    }
    return lines;
  }

  for (const game of Object.values(GAMES)) game.lines = findLines(game);

  const create = (name) => Array(GAMES[name].columns * GAMES[name].rows).fill(0);

  const findWin = (name, board) => GAMES[name].lines.find(
    (line) => board[line[0]] && line.every((index) => board[index] === board[line[0]]));

  // Куда встанет фишка, если нажать на клетку. −1 — сюда ходить нельзя.
  function findPlace(name, board, cell) {
    const { columns, rows, falls } = GAMES[name];
    if (!falls) return board[cell] === 0 ? cell : -1;
    for (let row = rows - 1; row >= 0; row -= 1) {
      const index = row * columns + (cell % columns);
      if (board[index] === 0) return index;
    }
    return -1;
  }

  // Ходы от середины к краям: лучшие обычно в середине, и перебор идёт быстрее.
  function getMoves(name, board) {
    const { columns, rows, falls } = GAMES[name];
    const toMiddle = (index) => Math.abs((index % columns) - (columns - 1) / 2)
      + (falls ? 0 : Math.abs(Math.floor(index / columns) - (rows - 1) / 2));
    const cells = falls
      ? Array.from({ length: columns }, (_, column) => findPlace(name, board, column))
      : board.map((side, index) => (side ? -1 : index));
    return cells.filter((index) => index >= 0).sort((a, b) => toMiddle(a) - toMiddle(b));
  }

  function evaluate(name, board) {
    let total = 0;
    for (const line of GAMES[name].lines) {
      let mine = 0;
      let other = 0;
      for (const index of line) {
        if (board[index] === 2) mine += 1;
        else if (board[index] === 1) other += 1;
      }
      if (mine && !other) total += mine ** 3;
      if (other && !mine) total -= other ** 3;
    }
    return total;
  }

  // side — кто ходит. Чем раньше победа, тем больше осталось глубины и выше оценка.
  function search(name, board, side, depth, alpha, beta) {
    const win = findWin(name, board);
    if (win) return board[win[0]] === 2 ? WIN + depth : -WIN - depth;
    const moves = getMoves(name, board);
    if (!moves.length) return 0;
    if (depth === 0) return evaluate(name, board);
    let best = side === 2 ? -Infinity : Infinity;
    for (const move of moves) {
      board[move] = side;
      const value = search(name, board, 3 - side, depth - 1, alpha, beta);
      board[move] = 0;
      if (side === 2) {
        best = Math.max(best, value);
        alpha = Math.max(alpha, best);
      } else {
        best = Math.min(best, value);
        beta = Math.min(beta, best);
      }
      if (alpha >= beta) break;
    }
    return best;
  }

  // Ход Джарвиса. Для подсказки игроку стороны меняются местами.
  function chooseMove(name, board, level = 2, side = 2, random = Math.random) {
    const copy = side === 2 ? [...board] : board.map((value) => (value ? 3 - value : 0));
    const moves = getMoves(name, copy);
    if (!moves.length) return -1;
    const pick = (items) => items[Math.floor(random() * items.length)];
    const scored = moves.map((move) => {
      copy[move] = 2;
      const depth = Math.min(GAMES[name].depths[level], moves.length) - 1;
      const value = search(name, copy, 1, depth, -Infinity, Infinity);
      copy[move] = 0;
      return [value, move];
    });
    const best = Math.max(...scored.map(([value]) => value));
    // Готовую победу Джарвис видит даже на лёгком уровне.
    if (best < WIN && random() < MISTAKES[level]) return pick(moves);
    return pick(scored.filter(([value]) => value === best))[1];
  }

  return { GAMES, create, findWin, findPlace, getMoves, chooseMove };
})();

if (typeof module !== "undefined") module.exports = Lines;
