// Проверки правил игр. Запуск: node tests/check_games.js
//
// В шахматах сравниваем количество возможных ходов с эталонными числами (perft).
// Так находят ошибки в рокировке, взятии на проходе, превращении пешек и шахах.

const assert = require("node:assert");
const Chess = require("../user_interface/games/chess_rules.js");
const Checkers = require("../user_interface/games/checkers_rules.js");
const Lines = require("../user_interface/games/line_rules.js");

function perft(state, depth) {
  const moves = Chess.getMoves(state);
  if (depth === 1) return moves.length;
  return moves.reduce((sum, move) => sum + perft(Chess.apply(state, move), depth - 1), 0);
}

// ---------- Шахматы ----------

const POSITIONS = [
  [undefined, [20, 400, 8902]],
  ["r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", [48, 2039, 97862]],
  ["8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812, 43238]],
  ["r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", [6, 264, 9467]],
  ["rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", [44, 1486, 62379]],
];
for (const [fen, expected] of POSITIONS) {
  expected.forEach((count, index) => {
    assert.strictEqual(perft(Chess.parse(fen), index + 1), count, `${fen}, глубина ${index + 1}`);
  });
}

const result = (fen) => Chess.getResult(Chess.parse(fen));
assert.strictEqual(
  result("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3").winner, "black");
assert.match(result("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1").text, /Пат/);
assert.match(result("7k/8/6K1/8/8/8/8/6N1 w - - 0 1").text, /не хватает/);
assert.match(result("7k/8/6K1/8/8/8/8/R7 w - - 100 90").text, /50 ходов/);
assert.strictEqual(result("7k/8/6K1/8/8/8/8/R7 w - - 99 90").over, false);

let state = Chess.parse();
const history = [Chess.getKey(state)];
for (const name of ["g1f3", "g8f6", "f3g1", "f6g8", "g1f3", "g8f6", "f3g1", "f6g8"]) {
  const move = Chess.getMoves(state).find(
    (item) => Chess.toName(item.from) + Chess.toName(item.to) === name);
  state = Chess.apply(state, move);
  history.push(Chess.getKey(state));
}
assert.match(Chess.getResult(state, history).text, /трижды/);

for (const level of [1, 2, 3, 4]) {
  // Мат ладьёй на a8 в один ход.
  const mate = Chess.parse("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1");
  assert.strictEqual(Chess.toName(Chess.chooseMove(mate, level).to), "a8", `мат, уровень ${level}`);
  const queen = Chess.parse("4k3/8/8/3q4/4P3/8/8/4K3 w - - 0 1");
  assert.strictEqual(Chess.toName(Chess.chooseMove(queen, level).to), "d5", `ферзь, уровень ${level}`);
}
const started = Date.now();
Chess.chooseMove(Chess.parse(POSITIONS[1][0]), 3);
const thinking = Date.now() - started;

// ---------- Шашки ----------

const square = (name) => "abcdefgh".indexOf(name[0]) + (8 - Number(name[1])) * 8;
function makeBoard(pieces, white = true) {
  const board = Array(64).fill(".");
  for (const [name, piece] of Object.entries(pieces)) board[square(name)] = piece;
  return { board, white, quiet: 0 };
}
const toName = (index) => "abcdefgh"[index % 8] + (8 - Math.floor(index / 8));
const paths = (pieces, white) => Checkers.getMoves(makeBoard(pieces, white))
  .map((move) => move.path.map(toName).join("-")).sort();

const opening = Checkers.create();
assert.strictEqual(opening.board.filter((piece) => piece === "w").length, 12);
assert.strictEqual(opening.board[square("a1")], "w");
assert.strictEqual(Checkers.getMoves(opening).length, 7);
// Бить обязательно, в том числе назад.
assert.deepStrictEqual(paths({ c3: "w", d4: "b", g1: "w" }), ["c3-e5"]);
assert.deepStrictEqual(paths({ e5: "w", d4: "b" }), ["e5-c3"]);
// Взятие продолжается до конца. Выбирать самое длинное не обязательно.
assert.deepStrictEqual(paths({ a1: "w", b2: "b", d4: "b", f6: "b" }), ["a1-c3-e5-g7"]);
assert.deepStrictEqual(paths({ e3: "w", d4: "b", f4: "b", b6: "b" }), ["e3-c5-a7", "e3-g5"]);
// Шашка становится дамкой посреди взятия и продолжает бить как дамка.
assert.deepStrictEqual(paths({ c5: "w", d6: "b", f6: "b" }), ["c5-e7-g5"]);
const crowned = Checkers.getMoves(makeBoard({ b6: "w", c7: "b", f6: "b" }));
assert.ok(crowned.length > 0 && crowned.every((move) => move.piece === "W" && move.taken.length === 2));
// Дамка ходит далеко и бьёт издалека, но не через две шашки подряд.
assert.strictEqual(paths({ a1: "W" }).length, 7);
assert.deepStrictEqual(paths({ a1: "W", d4: "b" }), ["a1-e5", "a1-f6", "a1-g7", "a1-h8"]);
assert.ok(!paths({ a1: "W", d4: "b", e5: "b" }).some((path) => path.length > 5 || path.endsWith("f6")));
// Дамка должна встать туда, откуда можно бить дальше.
assert.deepStrictEqual(paths({ a1: "W", c3: "b", e7: "b" }), ["a1-f6-d8"]);
// Одну шашку нельзя побить дважды, и каждая побитая считается один раз.
for (const move of Checkers.getMoves(makeBoard({ c1: "W", d2: "b", f4: "b", d6: "b", b4: "b" }))) {
  assert.strictEqual(new Set(move.taken).size, move.taken.length);
}
assert.strictEqual(Checkers.getResult(makeBoard({ a1: "w" }, false)).winner, "white");
assert.match(Checkers.getResult({ ...makeBoard({ a1: "W", h8: "B" }), quiet: 30 }).text, /Ничья/);

// Джарвис доигрывает партии и всегда ходит по правилам.
for (let game = 0; game < 4; game += 1) {
  let position = Checkers.create();
  for (let turn = 0; turn < 200 && !Checkers.getResult(position).over; turn += 1) {
    const move = Checkers.chooseMove(position, (game % 2) + 1);
    const legal = Checkers.getMoves(position).map((item) => JSON.stringify(item));
    assert.ok(legal.includes(JSON.stringify(move)));
    position = Checkers.apply(position, move);
  }
}

// ---------- Линии: крестики-нолики и «Четыре в ряд» ----------

// На сложном уровне Джарвис не проигрывает в крестики-нолики 3 на 3.
for (let game = 0; game < 40; game += 1) {
  const board = Lines.create("tic_tac_toe");
  let side = game % 2 ? 1 : 2;
  while (!Lines.findWin("tic_tac_toe", board) && Lines.getMoves("tic_tac_toe", board).length) {
    const moves = Lines.getMoves("tic_tac_toe", board);
    const move = side === 2 ? Lines.chooseMove("tic_tac_toe", board, 3)
      : moves[Math.floor(Math.random() * moves.length)];
    board[move] = side;
    side = 3 - side;
  }
  const win = Lines.findWin("tic_tac_toe", board);
  assert.ok(!win || board[win[0]] === 2, "Джарвис проиграл в крестики-нолики");
}
// Фишка падает на дно столбца, а готовую линию Джарвис замыкает или перекрывает.
const four = Lines.create("four_in_row");
assert.strictEqual(Lines.findPlace("four_in_row", four, 3), 38);
four[35] = 1;
four[36] = 1;
four[37] = 1;
assert.strictEqual(Lines.chooseMove("four_in_row", four, 3), 38);
assert.strictEqual(Lines.chooseMove("four_in_row", four, 3, 1), 38);
assert.ok(Lines.findWin("four_in_row", [...four.slice(0, 38), 1, ...four.slice(39)]));

console.log(`Все правила верны. Сложный ход в шахматах: ${thinking} мс`);
