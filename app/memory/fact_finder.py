"""Поиск фактов о пользователе в обычном разговоре."""

import re

from app.memory.city_names import to_nominative

# Порядок важен: «не люблю» нужно проверить раньше, чем «люблю».
FACT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (kind, re.compile(pattern, re.IGNORECASE))
    for kind, pattern in [
        ("address", r"^(?:называй|зови)\s+меня\s+(?P<fact>[\w -]{2,30})$"),
        ("name", r"^(?:меня\s+зовут|мо[её]\s+имя)\s+(?P<fact>[\w-]{2,30})$"),
        ("city", r"^я\s+(?:живу|нахожусь)\s+в\s+(?:городе\s+)?(?P<fact>[\w -]{2,40})$"),
        ("dislike", r"^(?:я\s+(?:не\s+люблю|ненавижу)|мне\s+не\s+нрав[ия]тся)\s+(?P<fact>.{2,120})$"),
        ("like", r"^(?:я\s+(?:очень\s+)?(?:люблю|обожаю)|мне\s+(?:очень\s+)?нрав[ия]тся|"
                 r"я\s+(?:увлекаюсь|интересуюсь))\s+(?P<fact>.{2,120})$"),
        ("other", r"^(?P<fact>(?:мо[йяеёи]\s+(?:любим\w+|день\s+рождения)|"
                  r"у\s+меня\s+(?:есть|живет|живёт)|"
                  r"я\s+(?:учусь|работаю|занимаюсь|играю|изучаю))\s+.{2,120})$"),
    ]
]

# Так ИИ пересказывает слова пользователя о его вкусах.
RETOLD_TASTE = re.compile(
    r"^(?:пользователь|пользователю)\s+(?P<not>не\s+)?(?:очень\s+)?"
    r"(?:любит|обожает|нрав[ия]тся)\s+(?P<fact>.{2,120})$",
    re.IGNORECASE,
)
# Так ИИ пересказывает имя и город. Они должны попасть в досье, а не в общий список.
RETOLD_NAME = re.compile(
    r"^(?:имя\s+пользователя\s*(?:—|–|-|:|это)?|пользователя\s+зовут)\s+(?P<fact>[\w-]{2,30})$",
    re.IGNORECASE,
)
RETOLD_CITY = re.compile(
    r"^пользователь\s+(?:живёт|живет|находится)\s+в\s+(?:городе\s+)?"
    r"(?P<fact>[\w -]{2,40})$",
    re.IGNORECASE,
)


def simplify_fact(text: str) -> tuple[str, str]:
    """Возвращает вид и текст факта от ИИ, чтобы он не повторял уже сохранённый."""
    cleaned = text.strip().rstrip(" .!")
    # ИИ иногда передаёт слова пользователя как есть: «Меня зовут Алексей».
    said = find_facts(cleaned)
    if said and said[0][0] != "other":
        return said[0]
    if match := RETOLD_NAME.match(cleaned):
        return "name", match["fact"].strip()
    if match := RETOLD_CITY.match(cleaned):
        return "city", to_nominative(match["fact"].strip())
    match = RETOLD_TASTE.match(cleaned)
    if match:
        return ("dislike" if match["not"] else "like"), match["fact"].strip()
    return "other", cleaned


def find_facts(text: str) -> list[tuple[str, str]]:
    """Возвращает пары «вид факта, текст». В вопросах факты не ищет."""
    stripped = text.strip()
    if stripped.endswith("?"):
        return []
    cleaned = stripped.rstrip(" .!")
    for kind, pattern in FACT_PATTERNS:
        match = pattern.match(cleaned)
        if match:
            fact = match["fact"].strip()
            # Город храним в начальной форме: «в Липецке» -> «Липецк».
            return [(kind, to_nominative(fact) if kind == "city" else fact)]
    return []
