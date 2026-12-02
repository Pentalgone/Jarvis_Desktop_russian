// Правила шахмат и ходы Джарвиса. Этот файл ничего не рисует, поэтому его можно проверить отдельно.
//
// Доска — 64 клетки: 0 — это a8, 63 — это h1. Белые фигуры записаны заглавными буквами,
// чёрные — строчными, пустая клетка — точкой.

const Chess = (() => {
  const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
  const KNIGHT = [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]];
  const STRAIGHT = [[1, 0], [-1, 0], [0, 1], [0, -1]];
  const DIAGONAL = [[1, 1], [1, -1], [-1, 1], [-1, -1]];
  const ALL = [...STRAIGHT, ...DIAGONAL];
  const LINES = { b: DIAGONAL, r: STRAIGHT, q: ALL };
  const VALUES = { p: 100, n: 320, b: 330, r: 500, q: 900, k: 0 };
  const MATE = 100000;
  // После хода с этой клетки или на неё рокировка становится невозможной.
  const CASTLING_SQUARES = { 0: "q", 4: "kq", 7: "k", 56: "Q", 60: "KQ", 63: "K" };

  const isWhite = (piece) => piece >= "A" && piece <= "Z";
  const isOwn = (piece, white) => piece !== "." && isWhite(piece) === white;
  const step = (square, dx, dy) => {
    const x = (square % 8) + dx;
    const y = Math.floor(square / 8) + dy;
    return x >= 0 && x < 8 && y >= 0 && y < 8 ? y * 8 + x : -1;
  };
  const toName = (square) => "abcdefgh"[square % 8] + (8 - Math.floor(square / 8));

  function parse(fen = START) {
    const [rows, turn, castling, passant, quiet] = fen.split(" ");
    const board = [...rows.replaceAll("/", "").replace(/\d/g, (count) => ".".repeat(count))];
    const enPassant = passant === "-" ? -1
      : "abcdefgh".indexOf(passant[0]) + (8 - Number(passant[1])) * 8;
    return {
      board, white: turn === "w", castling: castling === "-" ? "" : castling, enPassant,
      quiet: Number(quiet ?? 0),
    };
  }

  function isAttacked(board, square, byWhite) {
    const piece = (letter) => (byWhite ? letter.toUpperCase() : letter);
    // Белая пешка бьёт вверх, поэтому ищем её ниже клетки, а чёрную — выше.
    const pawnRow = byWhite ? 1 : -1;
    for (const dx of [-1, 1]) {
      const from = step(square, dx, pawnRow);
      if (from >= 0 && board[from] === piece("p")) return true;
    }
    for (const [dx, dy] of KNIGHT) {
      const from = step(square, dx, dy);
      if (from >= 0 && board[from] === piece("n")) return true;
    }
    for (const [dx, dy] of ALL) {
      const line = dx === 0 || dy === 0 ? "r" : "b";
      let from = step(square, dx, dy);
      if (from >= 0 && board[from] === piece("k")) return true;
      while (from >= 0) {
        if (board[from] !== ".") {
          if (board[from] === piece(line) || board[from] === piece("q")) return true;
          break;
        }
        from = step(from, dx, dy);
      }
    }
    return false;
  }

  const isCheck = (state, white = state.white) =>
    isAttacked(state.board, state.board.indexOf(white ? "K" : "k"), !white);

  function apply(state, move) {
    const board = state.board.slice();
    const piece = board[move.from];
    const isPawn = piece.toLowerCase() === "p";
    const isCapture = board[move.to] !== "." || Boolean(move.enPassant);
    board[move.to] = move.promotion
      ? (state.white ? move.promotion.toUpperCase() : move.promotion) : piece;
    board[move.from] = ".";
    if (move.enPassant) board[move.to + (state.white ? 8 : -8)] = ".";
    if (move.castle) {
      const [rookFrom, rookTo] = move.to > move.from
        ? [move.to + 1, move.to - 1] : [move.to - 2, move.to + 1];
      board[rookTo] = board[rookFrom];
      board[rookFrom] = ".";
    }
    const lost = (CASTLING_SQUARES[move.from] ?? "") + (CASTLING_SQUARES[move.to] ?? "");
    const isDouble = isPawn && Math.abs(move.to - move.from) === 16;
    return {
      board,
      white: !state.white,
      castling: [...state.castling].filter((letter) => !lost.includes(letter)).join(""),
      enPassant: isDouble ? (move.from + move.to) / 2 : -1,
      quiet: isPawn || isCapture ? 0 : state.quiet + 1,
    };
  }

  function addPawnMoves(state, from, moves) {
    const { board, white } = state;
    const forward = white ? -1 : 1;
    const row = Math.floor(from / 8);
    const add = (to, details = {}) => {
      if (Math.floor(to / 8) === (white ? 0 : 7)) {
        for (const promotion of "qrbn") moves.push({ from, to, promotion });
      } else {
        moves.push({ from, to, ...details });
      }
    };
    const next = step(from, 0, forward);
    if (next >= 0 && board[next] === ".") {
      add(next);
      const second = step(from, 0, forward * 2);
      if (row === (white ? 6 : 1) && board[second] === ".") add(second);
    }
    for (const dx of [-1, 1]) {
      const to = step(from, dx, forward);
      if (to < 0) continue;
      if (isOwn(board[to], !white)) add(to);
      else if (to === state.enPassant) add(to, { enPassant: true });
    }
  }

  function addCastling(state, moves) {
    const { board, white, castling } = state;
    const king = white ? 60 : 4;
    if (board[king] !== (white ? "K" : "k") || isAttacked(board, king, !white)) return;
    const rook = white ? "R" : "r";
    const isFree = (...squares) => squares.every((square) => board[square] === ".");
    const isSafe = (...squares) => squares.every((square) => !isAttacked(board, square, !white));
    // Король не может проходить через клетку под ударом.
    if (castling.includes(white ? "K" : "k") && board[king + 3] === rook
        && isFree(king + 1, king + 2) && isSafe(king + 1, king + 2)) {
      moves.push({ from: king, to: king + 2, castle: true });
    }
    if (castling.includes(white ? "Q" : "q") && board[king - 4] === rook
        && isFree(king - 1, king - 2, king - 3) && isSafe(king - 1, king - 2)) {
      moves.push({ from: king, to: king - 2, castle: true });
    }
  }

  function getMoves(state) {
    const { board, white } = state;
    const moves = [];
    for (let from = 0; from < 64; from += 1) {
      if (!isOwn(board[from], white)) continue;
      const kind = board[from].toLowerCase();
      if (kind === "p") {
        addPawnMoves(state, from, moves);
      } else if (kind === "n" || kind === "k") {
        for (const [dx, dy] of kind === "n" ? KNIGHT : ALL) {
          const to = step(from, dx, dy);
          if (to >= 0 && !isOwn(board[to], white)) moves.push({ from, to });
        }
      } else {
        for (const [dx, dy] of LINES[kind]) {
          let to = step(from, dx, dy);
          while (to >= 0 && !isOwn(board[to], white)) {
            moves.push({ from, to });
            if (board[to] !== ".") break;
            to = step(to, dx, dy);
          }
        }
      }
    }
    addCastling(state, moves);
    // После хода свой король не должен остаться под ударом.
    return moves.filter((move) => !isCheck(apply(state, move), white));
  }

  // Позиции совпадают, только если совпадают и возможности: рокировка и взятие на проходе.
  function getKey(state) {
    const canTake = state.enPassant >= 0 && getMoves(state).some((move) => move.enPassant);
    return [state.board.join(""), state.white, state.castling, canTake ? state.enPassant : -1].join("|");
  }

  function isTooFewPieces(board) {
    const pieces = board.map((piece, square) => [piece.toLowerCase(), square])
      .filter(([piece]) => piece !== "." && piece !== "k");
    if (pieces.length === 0) return true;
    if (pieces.length === 1) return "nb".includes(pieces[0][0]);
    // Слоны, которые ходят по клеткам одного цвета, не могут поставить мат.
    const colors = new Set(pieces.map(([, square]) => (square + Math.floor(square / 8)) % 2));
    return pieces.every(([piece]) => piece === "b") && colors.size === 1;
  }

  // history — ключи всех позиций партии, включая текущую.
  function getResult(state, history = []) {
    if (!getMoves(state).length) {
      if (!isCheck(state)) return { over: true, text: "Пат. Ничья" };
      return { over: true, winner: state.white ? "black" : "white", text: "Мат" };
    }
    if (isTooFewPieces(state.board)) return { over: true, text: "Фигур не хватает для мата. Ничья" };
    if (state.quiet >= 100) return { over: true, text: "50 ходов без взятий и ходов пешками. Ничья" };
    const key = getKey(state);
    if (history.filter((item) => item === key).length >= 3) {
      return { over: true, text: "Позиция повторилась трижды. Ничья" };
    }
    return { over: false, text: isCheck(state) ? "Шах" : "" };
  }

  // ---------- Ходы Джарвиса ----------

  // Положительная оценка значит, что лучше стоит тот, чей сейчас ход.
  function evaluate(state) {
    let score = 0;
    const count = state.board.filter((piece) => piece !== ".").length;
    for (let square = 0; square < 64; square += 1) {
      const piece = state.board[square];
      if (piece === ".") continue;
      const white = isWhite(piece);
      const kind = piece.toLowerCase();
      const x = square % 8;
      const y = white ? Math.floor(square / 8) : 7 - Math.floor(square / 8);
      const center = 7 - Math.abs(x - 3.5) - Math.abs(y - 3.5);
      let value = VALUES[kind];
      if (kind === "p") value += (6 - y) * 7 + (x === 3 || x === 4 ? 8 : 0);
      else if (kind === "n" || kind === "b") value += center * 6;
      else if (kind === "q") value += center;
      // В начале король прячется, а когда фигур мало, идёт в центр.
      else if (kind === "k") value += count > 12 ? -center * 8 : center * 8;
      score += white ? value : -value;
    }
    return state.white ? score : -score;
  }

  function order(state, moves) {
    const value = (move) => {
      const target = VALUES[state.board[move.to].toLowerCase()] ?? 0;
      const attacker = VALUES[state.board[move.from].toLowerCase()];
      return (target ? target * 10 - attacker : 0) + (move.promotion ? VALUES[move.promotion] : 0);
    };
    return moves.map((move) => [value(move), move]).sort((a, b) => b[0] - a[0]).map(([, move]) => move);
  }

  // Досматривает взятия, чтобы не остановиться посреди размена.
  function searchCaptures(state, alpha, beta, depth) {
    if (isCheck(state)) {
      const moves = getMoves(state);
      if (!moves.length) return -MATE;
      if (depth <= 0) return evaluate(state);
      return searchMoves(state, moves, alpha, beta, (next, a, b) => searchCaptures(next, a, b, depth - 1));
    }
    const score = evaluate(state);
    if (score >= beta || depth <= 0) return score;
    const captures = getMoves(state).filter(
      (move) => state.board[move.to] !== "." || move.enPassant || move.promotion === "q",
    );
    return Math.max(score, searchMoves(state, captures, Math.max(alpha, score), beta,
      (next, a, b) => searchCaptures(next, a, b, depth - 1)));
  }

  function searchMoves(state, moves, alpha, beta, search) {
    let best = -Infinity;
    for (const move of order(state, moves)) {
      best = Math.max(best, -search(apply(state, move), -beta, -alpha));
      alpha = Math.max(alpha, best);
      if (alpha >= beta) break;
    }
    return best;
  }

  // Мастер думает не дольше этого. Если не успел, берёт ход из прошлого, более мелкого расчёта.
  const MASTER_MILLISECONDS = 3000;
  let deadline = Infinity;
  let nodes = 0;

  function search(state, depth, alpha, beta) {
    nodes += 1;
    if ((nodes & 255) === 0 && Date.now() > deadline) throw new Error("time");
    const moves = getMoves(state);
    // Чем больше осталось глубины, тем ближе мат, поэтому такой мат ценнее.
    if (!moves.length) return isCheck(state) ? -MATE - depth : 0;
    if (state.quiet >= 100 || isTooFewPieces(state.board)) return 0;
    if (depth === 0) return searchCaptures(state, alpha, beta, 4);
    return searchMoves(state, moves, alpha, beta, (next, a, b) => search(next, depth - 1, a, b));
  }

  // level: 1 — легко, 2 — обычно, 3 — сложно, 4 — мастер.
  function chooseMove(state, level = 2, random = Math.random) {
    if (level === 4) return chooseMasterMove(state, random);
    return chooseAtDepth(state, order(state, getMoves(state)), level, level - 1, random);
  }

  function chooseMasterMove(state, random) {
    const quick = chooseAtDepth(state, order(state, getMoves(state)), 3, 2, random, true);
    if (!quick) return null;
    // Сначала смотрим лучшие ходы, тогда глубокий расчёт отсекает остальные быстрее.
    const sorted = quick.scored.sort((a, b) => b[0] - a[0]).map(([, move]) => move);
    deadline = Date.now() + MASTER_MILLISECONDS;
    try {
      return chooseAtDepth(state, sorted, 4, 3, random);
    } catch {
      return quick.move;
    } finally {
      deadline = Infinity;
    }
  }

  function chooseAtDepth(state, moves, level, depth, random, withScores = false) {
    if (!moves.length) return null;
    const allowed = { 1: 90, 2: 12, 3: 0, 4: 0 }[level];
    // Ходы заметно хуже лучшего всё равно не выберем, поэтому их точная оценка не нужна.
    // Это ускоряет поиск в несколько раз и не меняет выбор.
    let bound = -Infinity;
    const scored = moves.map((move) => {
      const score = -search(apply(state, move), depth, -Infinity, -(bound - allowed - 1));
      bound = Math.max(bound, score);
      return [score, move];
    });
    const best = Math.max(...scored.map(([score]) => score));
    // На лёгком уровне Джарвис чаще ошибается, но готовый мат не пропускает.
    const margin = best >= MATE ? 0 : allowed;
    const good = scored.filter(([score]) => score >= best - margin);
    const move = good[Math.floor(random() * good.length)][1];
    return withScores ? { move, scored } : move;
  }

  return { parse, getMoves, apply, isCheck, getKey, getResult, chooseMove, toName };
})();

if (typeof module !== "undefined") module.exports = Chess;
