// Правила русских шашек и ходы Джарвиса. Этот файл ничего не рисует.
//
// Доска — 64 клетки: 0 — это a8, 63 — это h1. Белые: w — шашка, W — дамка.
// Чёрные: b — шашка, B — дамка. Пустая клетка — точка.

const Checkers = (() => {
  const DIRECTIONS = [[1, 1], [1, -1], [-1, 1], [-1, -1]];
  const DRAW_MOVES = 30;
  const WIN = 10000;

  const step = (square, dx, dy) => {
    const x = (square % 8) + dx;
    const y = Math.floor(square / 8) + dy;
    return x >= 0 && x < 8 && y >= 0 && y < 8 ? y * 8 + x : -1;
  };
  const isWhite = (piece) => piece === "w" || piece === "W";
  const isKing = (piece) => piece === "W" || piece === "B";
  const isEnemy = (piece, white) => piece !== "." && isWhite(piece) !== white;
  const isLastRow = (square, white) => Math.floor(square / 8) === (white ? 0 : 7);

  function create() {
    const board = Array.from({ length: 64 }, (_, square) => {
      const row = Math.floor(square / 8);
      if ((row + square) % 2 === 0) return ".";
      if (row < 3) return "b";
      return row > 4 ? "w" : ".";
    });
    return { board, white: true, quiet: 0 };
  }

  // Находит клетки, куда можно попасть после взятия одной шашки.
  // Уже побитые шашки остаются на доске до конца хода, и прыгать через них нельзя.
  function getJumps(board, from, piece, white, taken) {
    const jumps = [];
    for (const [dx, dy] of DIRECTIONS) {
      let square = step(from, dx, dy);
      if (isKing(piece)) {
        while (square >= 0 && board[square] === ".") square = step(square, dx, dy);
      }
      if (square < 0 || !isEnemy(board[square], white) || taken.includes(square)) continue;
      let landing = step(square, dx, dy);
      while (landing >= 0 && board[landing] === ".") {
        jumps.push({ to: landing, victim: square, direction: `${dx},${dy}` });
        if (!isKing(piece)) break;
        landing = step(landing, dx, dy);
      }
    }
    return jumps;
  }

  function addCaptures(board, path, piece, white, taken, moves) {
    const from = path[path.length - 1];
    const options = getJumps(board, from, piece, white, taken).map((jump) => {
      // Шашка становится дамкой сразу и продолжает бить уже как дамка.
      const next = !isKing(piece) && isLastRow(jump.to, white) ? piece.toUpperCase() : piece;
      const all = [...taken, jump.victim];
      const canContinue = getJumps(board, jump.to, next, white, all).length > 0;
      return { ...jump, next, all, canContinue };
    });
    if (!options.length) {
      if (taken.length) moves.push({ path, taken, piece });
      return;
    }
    for (const option of options) {
      // Если за одной шашкой есть несколько клеток, встать нужно туда, откуда можно бить дальше.
      const mustContinue = options.some((other) => other.victim === option.victim
        && other.direction === option.direction && other.canContinue);
      if (mustContinue && !option.canContinue) continue;
      addCaptures(board, [...path, option.to], option.next, white, option.all, moves);
    }
  }

  function getMoves(state) {
    const { board, white } = state;
    const captures = [];
    const moves = [];
    for (let from = 0; from < 64; from += 1) {
      const piece = board[from];
      if (piece === "." || isWhite(piece) !== white) continue;
      // Пока шашка ходит, её прежняя клетка свободна.
      const without = board.slice();
      without[from] = ".";
      addCaptures(without, [from], piece, white, [], captures);
      for (const [dx, dy] of DIRECTIONS) {
        if (!isKing(piece) && dy !== (white ? -1 : 1)) continue;
        let to = step(from, dx, dy);
        while (to >= 0 && board[to] === ".") {
          const next = isLastRow(to, white) ? piece.toUpperCase() : piece;
          moves.push({ path: [from, to], taken: [], piece: next });
          if (!isKing(piece)) break;
          to = step(to, dx, dy);
        }
      }
    }
    // Бить обязательно.
    return captures.length ? captures : moves;
  }

  function apply(state, move) {
    const board = state.board.slice();
    const from = move.path[0];
    const wasKing = isKing(board[from]);
    board[from] = ".";
    for (const square of move.taken) board[square] = ".";
    board[move.path[move.path.length - 1]] = move.piece;
    return { board, white: !state.white, quiet: wasKing && !move.taken.length ? state.quiet + 1 : 0 };
  }

  const getKey = (state) => `${state.board.join("")}|${state.white}`;

  // history — ключи всех позиций партии, включая текущую.
  function getResult(state, history = []) {
    if (!getMoves(state).length) {
      return { over: true, winner: state.white ? "black" : "white", text: "Ходов больше нет" };
    }
    if (state.quiet >= DRAW_MOVES) {
      return { over: true, text: "15 ходов подряд только дамками и без взятий. Ничья" };
    }
    if (history.filter((item) => item === getKey(state)).length >= 3) {
      return { over: true, text: "Позиция повторилась трижды. Ничья" };
    }
    return { over: false, text: "" };
  }

  function evaluate(state) {
    let score = 0;
    state.board.forEach((piece, square) => {
      if (piece === ".") return;
      const white = isWhite(piece);
      const row = Math.floor(square / 8);
      const value = isKing(piece) ? 320 : 100 + (white ? 7 - row : row) * 4;
      score += white ? value : -value;
    });
    return state.white ? score : -score;
  }

  function search(state, depth, alpha, beta, extra) {
    const moves = getMoves(state);
    if (!moves.length) return -WIN - depth;
    if (state.quiet >= DRAW_MOVES) return 0;
    // Обязательный размен досматриваем до конца, но не бесконечно.
    if (depth <= 0 && (!moves[0].taken.length || extra <= 0)) return evaluate(state);
    let best = -Infinity;
    for (const move of moves) {
      const next = apply(state, move);
      const score = depth > 0
        ? -search(next, depth - 1, -beta, -alpha, extra)
        : -search(next, 0, -beta, -alpha, extra - 1);
      best = Math.max(best, score);
      alpha = Math.max(alpha, best);
      if (alpha >= beta) break;
    }
    return best;
  }

  // level: 1 — легко, 2 — обычно, 3 — сложно.
  function chooseMove(state, level = 2, random = Math.random) {
    const moves = getMoves(state);
    if (!moves.length) return null;
    const depth = { 1: 1, 2: 3, 3: 5 }[level];
    const scored = moves.map(
      (move) => [-search(apply(state, move), depth, -Infinity, Infinity, 6), move],
    );
    const best = Math.max(...scored.map(([score]) => score));
    const margin = best >= WIN ? 0 : { 1: 60, 2: 8, 3: 0 }[level];
    const good = scored.filter(([score]) => score >= best - margin);
    return good[Math.floor(random() * good.length)][1];
  }

  return { create, getMoves, apply, getKey, getResult, chooseMove };
})();

if (typeof module !== "undefined") module.exports = Checkers;
