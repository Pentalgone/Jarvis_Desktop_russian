"""Страницы, которые открываются в браузере: тесты, карточки и сайты от ИИ."""

import html
import json
import re
from typing import Any

MAX_PAGE_LENGTH = 60_000
MAX_ITEMS = 50
MAX_OPTIONS = 6

# Страница работает без интернета. Запрет не даёт коду ИИ загружать чужие файлы
# и отправлять данные на сайты или через формы.
SECURITY_RULES = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src data: blob:; media-src data: blob:; font-src data:; form-action 'none'; base-uri 'none'"
)
SECURITY_TAG = f'<meta http-equiv="Content-Security-Policy" content="{SECURITY_RULES}">'

PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
{security}
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin: 0; min-height: 100vh; padding: 24px 16px; background: #08131d; color: #e4eff5;
  font: 18px/1.5 "Segoe UI", sans-serif; }}
main {{ max-width: 720px; margin: auto; }}
h1 {{ margin: 0 0 8px; color: #ffe0a8; font-size: 1.7rem; }}
#progress {{ color: #9db4c2; }}
.card {{ width: 100%; margin: 18px 0; padding: 24px; border: 1px solid #294555; border-radius: 22px;
  background: #0f2130; color: inherit; font: inherit; overflow-wrap: anywhere; }}
.flip {{ min-height: 240px; font-size: 1.4rem; text-align: center; cursor: pointer; }}
button {{ min-height: 48px; padding: 10px 18px; border: 1px solid #294555; border-radius: 16px;
  background: #17303f; color: inherit; font: inherit; cursor: pointer; }}
button:focus-visible {{ outline: 3px solid #8fd3ff; }}
.option {{ display: block; width: 100%; margin-top: 10px; text-align: left; }}
.right {{ border-color: #6ee7a8; background: #164634; }}
.wrong {{ border-color: #ff8b78; background: #4a2420; }}
.main {{ border-color: #ffb454; background: #ffb454; color: #08131d; font-weight: 600; }}
.answer {{ display: block; width: 100%; min-height: 48px; margin: 14px 0; padding: 10px 14px;
  border: 1px solid #294555; border-radius: 14px; background: #08131d; color: inherit; font: inherit; }}
.row {{ display: flex; flex-wrap: wrap; gap: 10px; }}
</style>
</head>
<body>
<main><h1></h1><p id="progress" aria-live="polite"></p><div id="content"></div></main>
<script>
const data = {data};
document.querySelector("h1").textContent = data.title;
const content = document.querySelector("#content");
const progress = document.querySelector("#progress");
function add(parent, tag, text, className = "") {{
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = className;
  parent.append(item);
  return item;
}}
{script}
</script>
</body>
</html>
"""

QUIZ_SCRIPT = """
let number = 0, score = 0;
function showQuestion() {
  content.replaceChildren();
  if (number === data.items.length) {
    progress.textContent = "Тест пройден";
    const card = add(content, "div", `Правильных ответов: ${score} из ${number}`, "card");
    card.style.fontSize = "1.4rem";
    add(content, "button", "Пройти ещё раз", "main").onclick = () => {
      number = score = 0;
      showQuestion();
    };
    return;
  }
  const item = data.items[number];
  progress.textContent = `Вопрос ${number + 1} из ${data.items.length}`;
  const card = add(content, "div", "", "card");
  add(card, "strong", item.question);
  const buttons = item.options.map((text) => add(card, "button", text, "option"));
  buttons.forEach((button, index) => {
    button.onclick = () => {
      buttons.forEach((other) => { other.disabled = true; });
      buttons[item.answer].classList.add("right");
      if (index === item.answer) score += 1;
      else button.classList.add("wrong");
      add(card, "p", (index === item.answer ? "Верно! " : "Неверно. ") + item.explanation);
      const next = add(content, "button", "Дальше", "main");
      next.onclick = () => { number += 1; showQuestion(); };
      next.focus();
    };
  });
}
showQuestion();
"""

CARDS_SCRIPT = """
let number = 0, isBack = false;
function showCard() {
  const item = data.items[number];
  progress.textContent =
    `Карточка ${number + 1} из ${data.items.length}. Нажмите на неё, чтобы перевернуть`;
  content.replaceChildren();
  const card = add(content, "button", isBack ? item.back : item.front, "card flip");
  card.onclick = () => { isBack = !isBack; showCard(); };
  const row = add(content, "div", "", "row");
  const move = (step) => () => {
    number = (number + step + data.items.length) % data.items.length;
    isBack = false;
    showCard();
  };
  add(row, "button", "Назад").onclick = move(-1);
  add(row, "button", "Дальше", "main").onclick = move(1);
  card.focus();
}
showCard();
"""


TRAINER_SCRIPT = """
let queue = [], score = 0, mistakes = 0;
// Е и ё, заглавные буквы и лишние пробелы ошибкой не считаются.
const simplify = (text) => text.toLowerCase().replaceAll("ё", "е")
  .replace(/[\\s]+/g, " ").trim().replace(/[ .!?]+$/, "");
function start() {
  queue = [...data.items];
  for (let i = queue.length - 1; i > 0; i -= 1) {
    const other = Math.floor(Math.random() * (i + 1));
    [queue[i], queue[other]] = [queue[other], queue[i]];
  }
  score = mistakes = 0;
  showQuestion();
}
function showQuestion() {
  content.replaceChildren();
  if (!queue.length) {
    progress.textContent = "Тренировка закончена";
    add(content, "div", `Ошибок: ${mistakes}`, "card").style.fontSize = "1.4rem";
    add(content, "button", "Начать заново", "main").onclick = start;
    return;
  }
  const item = queue.shift();
  progress.textContent = `Осталось: ${queue.length + 1}. Выучено: ${score}`;
  const form = add(content, "form", "", "card");
  add(form, "strong", item.question);
  const input = add(form, "input", "", "answer");
  input.setAttribute("aria-label", "Ваш ответ");
  input.autocomplete = "off";
  const button = add(form, "button", "Проверить", "main");
  const message = add(form, "p", "");
  message.setAttribute("role", "status");
  input.focus();
  form.onsubmit = (event) => {
    event.preventDefault();
    if (input.disabled) {
      showQuestion();
      return;
    }
    if (!input.value.trim()) return;
    const isRight = item.answers.some((answer) => simplify(answer) === simplify(input.value));
    if (isRight) score += 1;
    else {
      mistakes += 1;
      // Трудный вопрос появится ещё раз.
      queue.push(item);
    }
    message.textContent = isRight ? "Верно!" : `Правильный ответ: ${item.answers[0]}`;
    input.classList.add(isRight ? "right" : "wrong");
    input.disabled = true;
    button.textContent = "Дальше";
    button.focus();
  };
}
start();
"""


def _build_page(title: str, items: list[dict], script: str) -> str:
    data = json.dumps({"title": title, "items": items}, ensure_ascii=False)
    # Без этой замены текст вопроса мог бы закрыть тег script и стать кодом.
    data = data.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return PAGE.format(security=SECURITY_TAG, title=html.escape(title), data=data, script=script)


def _check_items(items: Any) -> None:
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        raise ValueError(f"нужно от 1 до {MAX_ITEMS} элементов")
    if not all(isinstance(item, dict) for item in items):
        raise ValueError("каждый элемент должен быть объектом")


def build_quiz(title: str, questions: list) -> str:
    """Создаёт тест, который сам проверяет ответы."""
    _check_items(questions)
    items = []
    for item in questions:
        options, answer = item.get("options"), item.get("answer")
        is_valid = (
            isinstance(item.get("question"), str) and isinstance(options, list)
            and 2 <= len(options) <= MAX_OPTIONS
            and all(isinstance(option, str) for option in options)
            and type(answer) is int and 1 <= answer <= len(options)
        )
        if not is_valid:
            raise ValueError("нужны question, от 2 до 6 options и answer — номер верного ответа с 1")
        explanation = item.get("explanation")
        items.append({
            "question": item["question"], "options": options, "answer": answer - 1,
            "explanation": explanation if isinstance(explanation, str) else "",
        })
    return _build_page(title, items, QUIZ_SCRIPT)


def build_flashcards(title: str, cards: list) -> str:
    """Создаёт карточки для запоминания."""
    _check_items(cards)
    if not all(isinstance(card.get(side), str) for card in cards for side in ("front", "back")):
        raise ValueError("у каждой карточки должны быть front и back")
    items = [{"front": card["front"], "back": card["back"]} for card in cards]
    return _build_page(title, items, CARDS_SCRIPT)


def build_trainer(title: str, items: list) -> str:
    """Создаёт тренажёр, в котором ответ нужно написать самому."""
    _check_items(items)
    prepared = []
    for item in items:
        question, answers = item.get("question"), item.get("answers")
        is_valid = (
            isinstance(question, str) and isinstance(answers, list) and 1 <= len(answers) <= 10
            and all(isinstance(answer, str) and answer.strip() for answer in answers)
        )
        if not is_valid:
            raise ValueError("нужны question и answers — список правильных ответов")
        prepared.append({"question": question, "answers": answers})
    return _build_page(title, prepared, TRAINER_SCRIPT)


def protect_page(page: str) -> str:
    """Добавляет правила безопасности в самое начало страницы, написанной ИИ."""
    if not page.strip() or len(page) > MAX_PAGE_LENGTH:
        raise ValueError(f"страница должна быть не пустой и не длиннее {MAX_PAGE_LENGTH} символов")
    # Правила действуют только на то, что стоит после них. Поэтому начало страницы
    # пишем сами, а из кода ИИ убираем только его собственный doctype.
    page = re.sub(r"^\s*<!doctype[^>]*>", "", page, count=1, flags=re.IGNORECASE)
    return f'<!DOCTYPE html>\n<meta charset="utf-8">\n{SECURITY_TAG}\n{page.strip()}\n'
