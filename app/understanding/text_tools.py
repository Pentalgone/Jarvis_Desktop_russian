"""Подготовка текста: нормализация, слово для вызова и числа словами."""

import re

DEFAULT_WAKE_WORD = "джарвис"
# Варианты, в которые распознавание речи превращает имя «Джарвис».
JARVIS_VARIANTS = "джарвис|джарвиз|жарвис|джервис|джарвес|jarvis"
# Слово для вызова: одно или два слова из букв.
WAKE_WORD_FORMAT = re.compile(r"[а-яёa-z]{2,20}(?:[ -][а-яёa-z]{2,20})?")
VOWELS = "аеёиоуыэюяaeiouy"


def _build_variants(word: str) -> str:
    """Варианты слова, которые может услышать распознавание речи."""
    if word == DEFAULT_WAKE_WORD:
        return JARVIS_VARIANTS
    base = word.replace("ё", "е")
    ending = ""
    # Падеж меняет окончание: «пятница» звучит и как «пятницу», поэтому ловим основу слова.
    if len(base) > 4 and base[-1] in VOWELS:
        base, ending = base[:-1], r"\w{0,2}"
    parts = [re.escape(part).replace("е", "[её]") for part in re.split(r"[ -]", base)]
    return r"[\s-]?".join(parts) + ending


def _compile(word: str) -> tuple[re.Pattern, re.Pattern]:
    variants = _build_variants(word)
    at_start = re.compile(
        r"^\s*(?:(?:эй|привет|слушай|окей|ок)[\s,]+)?"
        rf"(?:{variants})\b[\s,.!?:—-]*", re.IGNORECASE)
    in_phrase = re.compile(rf"\b(?:{variants})\b.*", re.IGNORECASE)
    return at_start, in_phrase


_wake_word = DEFAULT_WAKE_WORD
WAKE_WORD_PATTERN, NAME_IN_PHRASE = _compile(DEFAULT_WAKE_WORD)


def set_wake_word(word: str) -> None:
    """Меняет слово, на которое откликается помощник. Неверное слово не принимается."""
    global _wake_word, WAKE_WORD_PATTERN, NAME_IN_PHRASE
    cleaned = word.strip().lower()
    if not WAKE_WORD_FORMAT.fullmatch(cleaned):
        raise ValueError("Слово для вызова — одно или два слова из 2–20 букв.")
    _wake_word = cleaned
    WAKE_WORD_PATTERN, NAME_IN_PHRASE = _compile(cleaned)


def get_wake_word() -> str:
    """Возвращает текущее слово для вызова."""
    return _wake_word


def find_name(text: str) -> re.Match | None:
    """Находит слово для вызова в любом месте фразы."""
    return NAME_IN_PHRASE.search(text)

UNITS = {
    "ноль": 0, "один": 1, "одна": 1, "одну": 1, "одно": 1, "одним": 1, "одного": 1, "одной": 1,
    "два": 2, "две": 2, "двумя": 2, "двух": 2, "три": 3, "тремя": 3, "трех": 3,
    "четыре": 4, "четырьмя": 4, "четырех": 4, "пять": 5, "пятью": 5, "пяти": 5,
    "шесть": 6, "шестью": 6, "шести": 6, "семь": 7, "семью": 7, "семи": 7,
    "восемь": 8, "восемью": 8, "восьми": 8, "девять": 9, "девятью": 9, "девяти": 9,
}
TEENS = {
    "десять": 10, "десятью": 10, "десяти": 10, "одиннадцать": 11, "двенадцать": 12,
    "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16,
    "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19,
}
TENS = {
    "двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50,
    "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90,
}
HUNDREDS = {
    "сто": 100, "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500,
    "шестьсот": 600, "семьсот": 700, "восемьсот": 800, "девятьсот": 900,
}


def normalize_text(text: str) -> str:
    """Приводит фразу к единому виду: строчные буквы, «е» вместо «ё», без пунктуации."""
    lowered = text.lower().replace("ё", "е")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s+%]", " ", lowered)).strip()


def remove_wake_word(text: str) -> tuple[bool, str]:
    """Возвращает признак обращения по имени и оставшуюся часть фразы."""
    match = WAKE_WORD_PATTERN.match(text)
    if not match:
        return False, text.strip()
    return True, text[match.end():].strip()


def _number_rank(word: str) -> tuple[int, int] | None:
    """Возвращает значение числительного и его разряд: 3 — сотни, 2 — десятки, 1 — единицы."""
    if word in HUNDREDS:
        return HUNDREDS[word], 3
    if word in TENS:
        return TENS[word], 2
    if word in TEENS:
        return TEENS[word], 1
    if word in UNITS:
        return UNITS[word], 1
    return None


def words_to_digits(text: str) -> str:
    """Заменяет числа словами на цифры: «двадцать пять минут» -> «25 минут»."""
    result: list[str] = []
    current_value: int | None = None
    current_rank = 0

    for token in text.split():
        core = token.rstrip(",.!?;:")
        tail = token[len(core):]
        parsed = _number_rank(core.lower().replace("ё", "е"))

        # Число продолжается, только пока разряды убывают: «сто» -> «сорок» -> «два».
        # После десяти–девятнадцати и единиц всегда начинается новое число. Форму
        # «двадцать двенадцать» тоже нельзя складывать: это два разных числа.
        continues_number = (
            parsed is not None
            and current_value is not None
            and parsed[1] < current_rank
            and not (current_rank == 2 and core.lower() in TEENS)
        )

        if continues_number:
            current_value += parsed[0]
            current_rank = parsed[1]
        else:
            if current_value is not None:
                result.append(str(current_value))
                current_value = None
            if parsed is None:
                result.append(token)
                continue
            current_value, current_rank = parsed

        if tail:
            result.append(f"{current_value}{tail}")
            current_value = None

    if current_value is not None:
        result.append(str(current_value))
    return " ".join(result)
