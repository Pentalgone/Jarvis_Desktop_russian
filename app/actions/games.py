"""Список игр для вкладки «Игры» и распознавание просьбы сыграть.

Сами игры лежат в user_interface/games. Интернет им не нужен.
"""

import re

GAMES = {
    "chess": "Шахматы", "checkers": "Русские шашки", "tic_tac_toe": "Крестики-нолики",
    "four_in_row": "Четыре в ряд", "memory": "Найди пары", "minesweeper": "Сапёр",
    "guess_word": "Угадай слово",
}
POMODORO = "pomodoro"
DESCRIPTIONS = {
    "chess": "Объёмная доска, четыре уровня и подсказки",
    "checkers": "Обязательное взятие, дамки и 3D-доска",
    "tic_tac_toe": "Поле 3 на 3 или 5 на 5",
    "four_in_row": "Фишки падают в столбцы, соберите линию",
    "memory": "Роботы-агенты: на время или против соперника",
    "minesweeper": "Три поля, флажки и лучшее время",
    "guess_word": "Десять тем и почти триста слов",
    POMODORO: "Работа и отдых, журнал занятий за неделю",
}

# По этим словам Джарвис узнаёт игру и без ИИ.
GAME_WORDS = {
    "chess": r"шахмат\w*", "checkers": r"шашк\w*", "tic_tac_toe": r"крестик\w*(?:[\s-]+нолик\w*)?",
    "four_in_row": r"четыре\s+в\s+ряд", "memory": r"(?:найди|искать)\s+пары|игру\s+пары",
    "minesweeper": r"сап[её]р\w*", "guess_word": r"угадай\s+слово|виселиц\w*",
}
PLAY_REQUEST = re.compile(
    r"^(?:давай\s+)?(?:сыграем|поиграем|играть|поиграть|хочу\s+(?:сыграть|поиграть)|открой|запусти|"
    r"включи)\b(?P<game>.*)$", re.IGNORECASE,
)
MAX_REQUEST_WORDS = 7
# «Открой таймер для учёбы» — свой таймер, а не программа Windows.
POMODORO_REQUEST = re.compile(
    r"^(?:открой|запусти|включи|покажи|поставь)?\s*(?:таймер\s+(?:для\s+)?уч[её]бы|"
    r"(?:таймер\s+)?помодоро|учебный\s+таймер)$", re.IGNORECASE,
)


def find_game(request: str) -> str | None:
    """Находит игру в короткой просьбе, например «давай сыграем в шахматы»."""
    text = request.strip(" .!?")
    found = PLAY_REQUEST.match(text)
    if not found or len(text.split()) > MAX_REQUEST_WORDS:
        return None
    for name, words in GAME_WORDS.items():
        # После названия ничего быть не должно: «шахматы с сайта» — уже другая просьба.
        if re.fullmatch(rf"\s*(?:в|игру)?\s*(?:игру\s+)?(?:{words})(?:\s+(?:с\s+тобой|вместе))?",
                        found["game"], re.IGNORECASE):
            return name
    return None


def is_pomodoro_request(request: str) -> bool:
    """Узнаёт просьбу открыть таймер для учёбы."""
    return POMODORO_REQUEST.fullmatch(request.strip(" .!?")) is not None


def list_pages() -> list[dict[str, str]]:
    """Возвращает страницы вкладки «Игры» в том порядке, в котором их нужно показать."""
    titles = {**GAMES, POMODORO: "Таймер для учёбы"}
    return [
        {"id": name, "title": title, "description": DESCRIPTIONS[name]}
        for name, title in titles.items()
    ]
