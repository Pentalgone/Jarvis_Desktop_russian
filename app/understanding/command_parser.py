"""Поиск деталей команды: названий, текста, чисел и времени.

Модель отвечает на вопрос «что сделать», а этот модуль — «с чем именно».
"""

import re
from datetime import datetime
from typing import Any, Callable

from app.understanding.text_tools import words_to_digits
from app.understanding.time_parser import parse_when

MAX_SLIDES = 20

# Слова, после которых идёт текст для презентации или документа.
TEXT_MARKER = re.compile(
    r"(?:,?\s*(?:и\s+)?(?:где|в\s+котор\w+|на\s+котор\w+)\s+(?:будет\s+)?(?:написано|текст)"
    r"|,?\s*(?:и\s+)?напиши(?:\s+(?:там|туда|на\s+н[её]м|в\s+н[её]м|в\s+ней))?"
    r"|\s+с\s+(?:текстом|надписью)|\s+написано)"
    r"\s*[:—-]?\s+(?P<text>.+)$",
    re.IGNORECASE,
)
SLIDE_COUNT = re.compile(
    r"(?:\b(?:на|с|со|из)\s+)?\b(?P<count>\d+)(?:\s+|-)?(?:ю|мя|ти|м)?\s*слайд\w*", re.IGNORECASE
)
TOPIC = re.compile(
    r"\b(?:на\s+тему|по\s+теме|про|об|о)\s+(?P<topic>.+?)"
    r"(?=\s+(?:на|с|из)\s+\d+\s+слайд|,|$)",
    re.IGNORECASE,
)

# Во фразе «напиши там» это указание места, а не сам текст.
PLACE_WORDS = {"там", "туда", "на нём", "на нем", "в нём", "в нем", "в ней"}

POLITE_WORDS = r"(?:(?:пожалуйста|плиз|ка|мне|мой|мою|мое|давай|быстро)\s+)*"
OPEN_VERBS = r"(?:открой|открыть|запусти|запустить|включи|вруби|зайди|перейди|хочу\s+открыть)"
CLOSE_VERBS = r"(?:закрой|закрыть|заверши|выключи|выруби|выйди\s+из)"

# Глаголы, с которых может начинаться отдельная команда.
COMMAND_VERBS = (
    r"(?:открой|запусти|закрой|включи|выключи|вруби|выруби|сделай|создай|найди|загугли|"
    r"поищи|поставь|покажи|скажи|посчитай|убавь|прибавь|заблокируй|напомни|запиши|запомни)"
)
COMMAND_SEPARATOR = re.compile(
    rf"\s*(?:,\s*(?:а\s+)?(?:потом|затем)|\s(?:а\s+)?(?:потом|затем)|\sи\s+(?:потом\s+)?|,\s*)\s*"
    rf"(?={COMMAND_VERBS}\b)",
    re.IGNORECASE,
)
# Начиная с этих слов идёт свободный текст, и делить его на команды нельзя.
FREE_TEXT_START = re.compile(
    r"\b(?:напиши|написано|запиши|запомни|напомни|с\s+текстом|с\s+надписью|заметк\w*|"
    r"загугли|поищи|найди)\b",
    re.IGNORECASE,
)


def _strip_prefix(text: str, pattern: str) -> str:
    return re.sub(rf"^\s*{pattern}\s*", "", text, count=1, flags=re.IGNORECASE).strip(" ,.!?:«»\"")


def _document_slots(text: str) -> dict[str, Any]:
    marker = TEXT_MARKER.search(text)
    content = marker["text"].strip(" «»\"") if marker else ""
    if content.lower().strip(" .!") in PLACE_WORDS:
        content = ""
    # Тему ищем только до текста, чтобы не спутать её со словами внутри него.
    heading = words_to_digits(text[:marker.start()] if marker else text)
    topic = TOPIC.search(heading)
    return {
        "heading": heading,
        "text": content,
        "topic": topic["topic"].strip(" .!?«»\"") if topic else "",
    }


def _presentation_slots(text: str, now: datetime) -> dict[str, Any]:
    details = _document_slots(text)
    count = SLIDE_COUNT.search(details["heading"])
    slide_count = int(count["count"]) if count else 1
    return {
        "slide_count": max(1, min(slide_count, MAX_SLIDES)),
        "text": details["text"],
        "topic": details["topic"],
    }


def _text_document_slots(text: str, now: datetime) -> dict[str, Any]:
    details = _document_slots(text)
    return {"text": details["text"], "topic": details["topic"]}


def _open_program_slots(text: str, now: datetime) -> dict[str, Any]:
    name = _strip_prefix(text, rf"{POLITE_WORDS}{OPEN_VERBS}\s+{POLITE_WORDS}")
    return {"name": _strip_prefix(name, r"(?:программу|приложение|игру)\s+")}


def _close_program_slots(text: str, now: datetime) -> dict[str, Any]:
    name = _strip_prefix(text, rf"{POLITE_WORDS}{CLOSE_VERBS}\s+{POLITE_WORDS}")
    return {"name": _strip_prefix(name, r"(?:программу|приложение|игру)\s+")}


def _website_slots(text: str, now: datetime) -> dict[str, Any]:
    address = _strip_prefix(text, rf"{POLITE_WORDS}{OPEN_VERBS}\s+{POLITE_WORDS}(?:(?:на|в)\s+)?")
    return {"address": _strip_prefix(address, r"(?:сайт|страницу)\s+")}


def _search_slots(text: str, now: datetime) -> dict[str, Any]:
    verbs = r"(?:найди|загугли|погугли|поищи|посмотри)\s*"
    places = r"(?:(?:в\s+(?:интернете|гугле|яндексе|сети)|информацию|мне)\s+)*"
    return {"query": _strip_prefix(text, rf"{POLITE_WORDS}{verbs}{places}")}


def _reminder_slots(text: str, now: datetime) -> dict[str, Any]:
    # У таймера время стоит после «на»: «таймер на 5 минут». Приводим к «через 5 минут».
    prepared = re.sub(
        r"\b(таймер\s+на|засеки)\s+(?=\S+(?:\s+\S+)?\s+(?:секунд|минут|час))",
        "таймер через ", text, flags=re.IGNORECASE,
    )
    when, rest = parse_when(prepared, now)
    rest = _strip_prefix(
        rest,
        r"(?:напомни(?:ть)?|(?:поставь|создай|запусти|включи)?\s*"
        r"(?:напоминание|таймер|будильник)|разбуди(?:\s+меня)?|засеки)",
    )
    rest = _strip_prefix(rest, r"(?:(?:мне|что|про|о|об|чтобы)\s+)+")
    return {"when": when, "text": rest}


def _note_slots(text: str, now: datetime) -> dict[str, Any]:
    verbs = r"(?:запиши|создай|добавь|сделай|занеси|новая)\s*"
    places = r"(?:(?:в\s+(?:заметки|список)|заметку|заметка|идею|мысль)\s*[:,]?\s*)?"
    return {"text": _strip_prefix(text, rf"{POLITE_WORDS}{verbs}{places}")}


def _weather_slots(text: str, now: datetime) -> dict[str, Any]:
    city = re.search(r"\b(?:в|во)\s+(?:городе\s+)?([А-ЯЁа-яёA-Za-z][\w -]*)", text)
    name = city[1] if city else ""
    name = re.sub(r"\s*\b(?:сегодня|сейчас|завтра)\b.*$", "", name, flags=re.IGNORECASE)
    return {"city": name.strip()}


def _volume_slots(text: str, now: datetime) -> dict[str, Any]:
    number = re.search(r"\d+", words_to_digits(text))
    if number:
        return {"level": min(100, int(number[0]))}
    is_maximum = re.search(r"максимум|полную", text, re.IGNORECASE)
    return {"level": 100 if is_maximum else None}


def _remember_slots(text: str, now: datetime) -> dict[str, Any]:
    return {"fact": _strip_prefix(text, r"(?:запомни|учти|имей\s+в\s+виду)[\s,:]*(?:что\s+)?")}


def _forget_slots(text: str, now: datetime) -> dict[str, Any]:
    verbs = r"(?:забудь|(?:удали|сотри)\s+из\s+памяти|больше\s+не\s+помни)"
    return {"query": _strip_prefix(text, rf"{verbs}[\s,:]*(?:(?:что|про|о|об)\s+)?")}


def _calculation_slots(text: str, now: datetime) -> dict[str, Any]:
    prefix = r"(?:(?:посчитай|вычисли|реши|пример|сколько\s+(?:будет|получится))\s*)*"
    return {"expression": words_to_digits(_strip_prefix(text, prefix))}


SLOT_EXTRACTORS: dict[str, Callable[[str, datetime], dict[str, Any]]] = {
    "create_presentation": _presentation_slots,
    "create_document": _text_document_slots,
    "open_program": _open_program_slots,
    "close_program": _close_program_slots,
    "open_website": _website_slots,
    "search_web": _search_slots,
    "set_reminder": _reminder_slots,
    "add_note": _note_slots,
    "get_weather": _weather_slots,
    "set_volume": _volume_slots,
    "remember_fact": _remember_slots,
    "forget_fact": _forget_slots,
    "calculate": _calculation_slots,
}


def extract_slots(text: str, intent: str, now: datetime) -> dict[str, Any]:
    """Возвращает детали команды. Если они не нужны, словарь будет пустым."""
    extractor = SLOT_EXTRACTORS.get(intent)
    return extractor(text.strip(), now) if extractor else {}


def split_commands(text: str) -> list[str]:
    """Делит фразу на команды, не разрезая текст заметок и документов."""
    free_text = FREE_TEXT_START.search(text)
    limit = free_text.start() if free_text else len(text)

    commands: list[str] = []
    start = 0
    for separator in COMMAND_SEPARATOR.finditer(text):
        # Команда «…и запомни» начинается ровно на границе свободного текста,
        # поэтому такой разделитель ещё подходит, а всё, что дальше, уже нет.
        if separator.end() > limit:
            break
        commands.append(text[start:separator.start()].strip())
        start = separator.end()
    commands.append(text[start:].strip())
    return [command for command in commands if command]
