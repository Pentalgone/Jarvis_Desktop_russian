// Комментарии соперника в шахматах. Он говорит не после каждого хода: у каждого события
// своя важность, а после реплики соперник какое-то время молчит.

/* global Chess */

// Дебюты по первым ходам партии, записанным без знаков шаха.
const OPENINGS = [
  ["e4 e5 Кf3 Кc6 Сb5", "Испанская партия. Одно из самых старых и глубоких начал."],
  ["e4 e5 Кf3 Кc6 Сc4", "Итальянская партия. Слон целится в слабую точку f7."],
  ["e4 e5 Кf3 Кc6 d4", "Шотландская партия: сразу борьба за центр."],
  ["e4 e5 f4", "Королевский гамбит! Смело: пешка в обмен на атаку."],
  ["d4 d5 c4", "Ферзевый гамбит. Классика чемпионских матчей."],
  ["e4 c5", "Сицилианская защита. Острая борьба с первых ходов."],
  ["e4 e6", "Французская защита: крепко, но немного тесно."],
  ["e4 c6", "Защита Каро-Канн. Надёжный выбор."],
  ["e4 d5", "Скандинавская защита: сразу бьём в центр."],
  ["e4 e5", "Открытая игра. Посмотрим, кто первым захватит центр."],
  ["d4 Кf6", "Индийская защита. Сначала конь, центр потом."],
  ["d4 d5", "Закрытое начало. Партия будет позиционной."],
  ["e4", "Ход королевской пешкой. Самое популярное начало."],
  ["d4", "Ферзевая пешка. Солидно."],
  ["c4", "Английское начало. Тонкий выбор."],
  ["Кf3", "Начало Рети: гибко, без обязательств."],
];
const VALUES = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
const NAMES = { p: "пешку", n: "коня", b: "слона", r: "ладью", q: "ферзя" };
const MINOR_HOMES = { white: [57, 58, 61, 62], black: [1, 2, 5, 6] };
// Сколько полуходов молчать после реплики, в зависимости от её важности.
const PAUSES = { 3: 0, 2: 2, 1: 5 };

const pick = (items) => items[Math.floor(Math.random() * items.length)];
const plain = (text) => text.replace(/[+#]/g, "");

function material(board, white) {
  return board.reduce((sum, piece) => {
    if (piece === "." || (piece === piece.toUpperCase()) !== white) return sum;
    return sum + VALUES[piece.toLowerCase()];
  }, 0);
}

export function createCommentator(say, isOn) {
  let quietFor = 99;
  let saidEndgame = false;
  let saidBalance = 0;
  let saidDevelop = false;
  let saidKing = false;

  // Из всех событий хода выбираем самое важное и решаем, сказать ли его.
  function speak(events) {
    if (!isOn() || !events.length) return;
    const best = events.sort((a, b) => b.weight - a.weight)[0];
    if (quietFor < PAUSES[best.weight]) return;
    if (best.weight === 1 && Math.random() < 0.35) return;
    quietFor = 0;
    say(best.text);
  }

  // Дебют называем, как только последовательность ходов совпала с известной.
  function openingEvent(records) {
    if (records.length > 6) return null;
    const line = records.map((record) => plain(record.text)).join(" ");
    const found = OPENINGS.find(([moves]) => moves === line);
    if (!found) return null;
    return { weight: found[0].includes(" ") ? 2 : 1, text: found[1] };
  }

  function moveEvents({ before, move, after, wasPlayer, playerWhite }) {
    const events = [];
    const piece = before.board[move.from].toLowerCase();
    const taken = move.enPassant ? "p" : before.board[move.to] !== "." ? before.board[move.to].toLowerCase() : "";
    if (move.castle) {
      events.push({ weight: 1, text: wasPlayer ? pick(["Король в безопасности. Разумно.", "Рокировка. Теперь ладьи свободнее."])
        : "Спрячу короля, пока не поздно." });
    }
    if (move.promotion) {
      events.push({ weight: 3, text: wasPlayer ? "Пешка дошла до конца. Сильно!" : "Моя пешка стала ферзём." });
    }
    if (taken) {
      const value = VALUES[taken];
      const weight = value >= 5 ? 3 : value >= 3 ? 2 : 1;
      if (wasPlayer) {
        events.push({ weight, text: value >= 9 ? "Мой ферзь! Это больно." : value >= 3
          ? pick([`Вы забрали ${NAMES[taken]}. Хороший удар.`, `Минус ${NAMES[taken]}. Придётся отыгрываться.`])
          : "Пешка ваша." });
      } else if (value >= 3) {
        events.push({ weight, text: pick([`Забираю ${NAMES[taken]}.`, `Спасибо за ${NAMES[taken]}.`,
          `Забираю ${NAMES[taken]}. Не стоило оставлять без защиты.`]) });
      }
    }
    if (Chess.isCheck(after)) {
      events.push({ weight: wasPlayer ? 2 : 3, text: wasPlayer ? pick(["Шах мне? Вижу.", "Неприятный шах."])
        : pick(["Шах.", "Шах. Берегите короля.", "Шах вашему королю."]) });
    }
    if (piece === "q" && wasPlayer && after.board.filter((item) => item !== ".").length > 28) {
      events.push({ weight: 1, text: "Ферзь так рано? Его легко загнать." });
    }
    return events;
  }

  // Наблюдения о позиции: перевес, эндшпиль, отставание в развитии, король в центре.
  function positionEvents({ after, playerWhite, records }) {
    const events = [];
    const mine = material(after.board, !playerWhite);
    const theirs = material(after.board, playerWhite);
    const difference = theirs - mine;
    if (Math.abs(difference) >= 3 && Math.sign(difference) !== Math.sign(saidBalance)) {
      saidBalance = difference;
      events.push({ weight: 2, text: difference > 0 ? `Вы впереди на ${difference}. Держите темп.`
        : `У меня перевес в ${-difference}. Но партия ещё не кончена.` });
    }
    const pieces = after.board.filter((item) => item !== "." && !"pPkK".includes(item)).length;
    if (!saidEndgame && pieces <= 6) {
      saidEndgame = true;
      events.push({ weight: 2, text: "Начинается эндшпиль. Теперь важны короли и пешки." });
    }
    const side = playerWhite ? "white" : "black";
    const homeMinors = MINOR_HOMES[side].filter((square) => "NBnb".includes(after.board[square])
      && (after.board[square] === after.board[square].toUpperCase()) === playerWhite).length;
    if (!saidDevelop && records.length >= 14 && homeMinors >= 3) {
      saidDevelop = true;
      events.push({ weight: 1, text: "Совет: выводите коней и слонов, они ещё дома." });
    }
    const king = after.board.indexOf(playerWhite ? "K" : "k");
    if (!saidKing && records.length >= 20 && [3, 4, 59, 60].includes(king) && pieces > 8) {
      saidKing = true;
      events.push({ weight: 1, text: "Ваш король всё ещё в центре. Подумайте о рокировке." });
    }
    return events;
  }

  return {
    start() {
      quietFor = 99;
      saidEndgame = false;
      saidBalance = 0;
      saidDevelop = false;
      saidKing = false;
    },
    // info: before, move, after, wasPlayer, playerWhite, records.
    afterMove(info) {
      quietFor += 1;
      const events = [...moveEvents(info), ...positionEvents(info)];
      const opening = openingEvent(info.records);
      if (opening) events.push(opening);
      speak(events);
    },
    longThink() {
      speak([{ weight: 1, text: pick(["Дайте подумать…", "Интересная позиция. Считаю…"]) }]);
    },
    undo() {
      speak([{ weight: 2, text: pick(["Передумали? Можно.", "Возвращаем. Попробуйте иначе."]) }]);
    },
  };
}
