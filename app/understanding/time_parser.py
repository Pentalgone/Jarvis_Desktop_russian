"""Поиск времени в обычной фразе: «через 10 минут», «завтра в 9 утра», «5 декабря в 10:00»."""

import re
from datetime import date, datetime, timedelta

from app.understanding.text_tools import words_to_digits

RELATIVE_PATTERN = re.compile(
    r"\bчерез\s+(?:(?P<half>полчаса)|(?P<hour_and_half>полтора\s+часа)|"
    r"(?:(?P<amount>\d+)\s+)?(?P<unit>секунд\w*|минут\w*|час\w*|д(?:ень|ня|ней)|недел\w*))",
    re.IGNORECASE,
)
CLOCK_PATTERN = re.compile(
    r"\b(?:в|на|к)\s+(?P<hour>\d{1,2})(?:[:.\s](?P<minute>\d{2}))?"
    r"(?:\s+час\w*)?(?:\s+(?P<part>утра|дня|вечера|ночи))?(?=\s|,|$)",
    re.IGNORECASE,
)
DAY_PATTERN = re.compile(r"\b(?P<day>сегодня|послезавтра|завтра)\b", re.IGNORECASE)
DAY_OFFSETS = {"сегодня": 0, "завтра": 1, "послезавтра": 2}
DEFAULT_HOUR = 9
MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)
MONTH_DATE_PATTERN = re.compile(
    r"\b(?:(?:на|к|до)\s+)?(?P<day>\d{1,2})(?:-?го)?\s+"
    rf"(?P<month>{'|'.join(MONTHS)})"
    r"(?:\s+(?P<year>\d{4})(?:\s+год[а-я]*)?)?\b",
    re.IGNORECASE,
)
ISO_DATE_PATTERN = re.compile(r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?:T|\b)")
# Без года и после предлога это время: «в 18.10». С двузначным месяцем и без предлога — дата.
DOT_DATE_PATTERN = re.compile(
    r"\b(?P<day>\d{1,2})\.(?P<month>\d{2})\.(?P<year>\d{4})\b|"
    r"(?<!\bв )(?<!\bна )(?<!\bк )\b(?P<short_day>\d{1,2})\.(?P<short_month>0[1-9]|1[0-2])(?=\s|,|$)"
)
WEEKDAY_STARTS = ("понед", "вторн", "сред", "четв", "пятни", "субб", "воскр")
# В начале строки предлога может не быть: так дату иногда передаёт ИИ.
WEEKDAY_PATTERN = re.compile(
    r"(?:^|\b(?:в|во|на|к)\s+)(?:(?P<next>следующ\w+)\s+|(?:эт\w+|ближайш\w+)\s+)?"
    r"(?P<weekday>понедельник|вторник|сред[ау]|четверг|пятниц[ау]|суббот[ау]|воскресенье)\b",
    re.IGNORECASE,
)
WEEKDAY_NAMES = r"понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье"
NEXT_WEEK_PATTERNS = (
    re.compile(
        rf"\bна\s+следующей\s+неделе\s+(?:в|во)\s+(?P<weekday>{WEEKDAY_NAMES})\b", re.IGNORECASE),
    re.compile(
        rf"\b(?:в|во)\s+(?P<weekday>{WEEKDAY_NAMES})\s+на\s+следующей\s+неделе\b", re.IGNORECASE),
)
# Часть дня рядом со временем и без него: «вечером в 7», «завтра вечером».
DAYTIME_CLOCK_PATTERN = re.compile(
    r"\b(?P<part>утром|дн[её]м|вечером)\s+(?P<clock>(?:в|к)\s+\d{1,2}(?:[:.]\d{2})?)(?=\s|,|$)",
    re.IGNORECASE,
)
DAYTIME_PATTERN = re.compile(r"\b(?P<part>утром|дн[её]м|вечером)\b", re.IGNORECASE)
DAYTIME_WORDS = {"у": ("утра", "в 9 утра"), "д": ("дня", "в 2 дня"), "в": ("вечера", "в 7 вечера")}
# Такие даты мы не считаем. Если их пропустить, событие встанет не на тот день.
UNKNOWN_DATE = re.compile(
    r"\bчерез\s+(?:\d+\s+|пару\s+|несколько\s+)?(?:месяц\w*|год\w*|лет)\b|"
    r"\b(?:на|в)\s+(?:следующ\w+|будущ\w+)\s+(?:недел\w+|месяц\w*|году?)\b|"
    r"\bв\s+(?:конце|начале|середине)\s+(?:недел\w+|месяц\w*|год\w*)|"
    r"\b\d{1,2}(?:-?го)?\s+числа\b|\bна\s+выходных\b|\bв\s+выходные\b",
    re.IGNORECASE,
)
# Эти слова могут остаться после разбора, дату они не меняют.
EXTRA_WORDS = re.compile(
    r"\b(?:в|во|на|к|ровно|время|времени|час\w*|год\w*|и|начало|"
    r"понедельник|вторник|сред[ау]|четверг|пятниц[ау]|суббот[ау]|воскресенье)\b|[\s,.:;—-]+",
    re.IGNORECASE,
)
# Рядом с точной датой время пишут и без предлога: «05.12.2026 10:00».
BARE_CLOCK_PATTERN = re.compile(
    r"(?<![\d:.])(?P<hour>\d{1,2}):(?P<minute>\d{2})(?::\d{2})?(?P<part>)(?![\d:])"
)
# 29 февраля бывает не чаще, чем раз в восемь лет.
MAX_YEARS_AHEAD = 8


def _clean_rest(text: str, *matches: re.Match) -> str:
    """Убирает из фразы найденное время и лишние пробелы."""
    for match in sorted(matches, key=lambda item: item.start(), reverse=True):
        text = text[:match.start()] + " " + text[match.end():]
    return re.sub(r"\s+", " ", text).strip(" ,.")


def _relative_delta(match: re.Match) -> timedelta:
    if match["half"]:
        return timedelta(minutes=30)
    if match["hour_and_half"]:
        return timedelta(minutes=90)
    amount = int(match["amount"] or 1)
    unit = match["unit"].lower()
    if unit.startswith("секунд"):
        return timedelta(seconds=amount)
    if unit.startswith("минут"):
        return timedelta(minutes=amount)
    if unit.startswith("час"):
        return timedelta(hours=amount)
    if unit.startswith("недел"):
        return timedelta(weeks=amount)
    return timedelta(days=amount)


def _resolve_clock(match: re.Match, day_offset: int | None, now: datetime) -> datetime | None:
    hour, minute = int(match["hour"]), int(match["minute"] or 0)
    if hour > 23 or minute > 59:
        return None

    part = (match["part"] or "").lower()
    if part in ("вечера", "дня") and hour < 12:
        hour += 12
    elif part in ("ночи", "утра") and hour == 12:
        hour = 0

    base = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    base += timedelta(days=day_offset or 0)
    if day_offset is not None or base > now:
        return base

    # Время уже прошло. Короткое «в 6» без уточнения может означать и вечер,
    # поэтому сначала пробуем сегодняшний вечер и только потом завтрашний день.
    is_ambiguous = not part and match["minute"] is None and hour < 12
    if is_ambiguous and base + timedelta(hours=12) > now:
        return base + timedelta(hours=12)
    return base + timedelta(days=1)


def _make_date(day: int, month: int, year: int | None, now: datetime) -> date | None:
    """Собирает дату. Если года нет, берёт ближайшую будущую."""
    years = [year] if year else range(now.year, now.year + MAX_YEARS_AHEAD + 1)
    for candidate in years:
        try:
            found = date(candidate, month, day)
        except ValueError:
            # Такого дня в этом году нет, например 29 февраля.
            continue
        if year or found >= now.date():
            return found
    return None


def _find_date(text: str, now: datetime) -> tuple[re.Match | None, date | None]:
    """Находит дату с числом и месяцем. Если она невозможна, вместо даты вернёт None."""
    match = MONTH_DATE_PATTERN.search(text)
    if match:
        number = MONTHS.index(match["month"].lower()) + 1
        year = int(match["year"]) if match["year"] else None
        return match, _make_date(int(match["day"]), number, year, now)
    match = ISO_DATE_PATTERN.search(text)
    if match:
        return match, _make_date(int(match["day"]), int(match["month"]), int(match["year"]), now)
    match = DOT_DATE_PATTERN.search(text)
    if match and match["year"]:
        return match, _make_date(int(match["day"]), int(match["month"]), int(match["year"]), now)
    if match:
        return match, _make_date(int(match["short_day"]), int(match["short_month"]), None, now)
    return None, None


def _find_weekday(text: str, now: datetime) -> tuple[re.Match | None, date | None]:
    match = WEEKDAY_PATTERN.search(text)
    if match is None:
        return None, None
    name = match["weekday"].lower()
    number = next(
        index for index, start in enumerate(WEEKDAY_STARTS) if name.startswith(start)
    )
    if match["next"]:
        next_monday = now.date() + timedelta(days=7 - now.weekday())
        return match, next_monday + timedelta(days=number)
    return match, now.date() + timedelta(days=(number - now.weekday()) % 7)


def _parse_on_date(
    text: str, match: re.Match, day: date
) -> tuple[datetime | None, str]:
    """Ставит время на найденный день. Без времени берёт утро."""
    # Число из даты могло бы показаться часом: «на 5 декабря». Длину фразы сохраняем.
    without_date = text[:match.start()] + " " * (match.end() - match.start()) + text[match.end():]
    clock = CLOCK_PATTERN.search(without_date) or BARE_CLOCK_PATTERN.search(without_date)
    start_of_day = datetime.combine(day, datetime.min.time())
    if clock is None:
        return start_of_day.replace(hour=DEFAULT_HOUR), _clean_rest(text, match)
    moment = _resolve_clock(clock, 0, start_of_day)
    if moment is None:
        return None, text
    return moment, _clean_rest(text, match, clock)


def _parse_relative(
    text: str, match: re.Match, now: datetime
) -> tuple[datetime | None, str]:
    """Понимает «через 10 минут» и «через неделю в 12:00»."""
    try:
        moment = now + _relative_delta(match)
    except OverflowError:
        # Например, «через 999999999 недель»: такой даты не существует.
        return None, text
    counts_days = (match["unit"] or "").lower().startswith(("д", "недел"))
    if counts_days and CLOCK_PATTERN.search(text, match.end()):
        return _parse_on_date(text, match, moment.date())
    return moment, _clean_rest(text, match)


def _simplify(text: str) -> str:
    """Приводит разные способы назвать время к тем, которые понимает разбор."""
    for pattern in NEXT_WEEK_PATTERNS:
        text = pattern.sub(r"в следующую \g<weekday>", text)

    text = DAYTIME_CLOCK_PATTERN.sub(
        lambda match: f"{match['clock']} {DAYTIME_WORDS[match['part'][0].lower()][0]}", text)
    has_time = (
        RELATIVE_PATTERN.search(text) or CLOCK_PATTERN.search(text)
        or BARE_CLOCK_PATTERN.search(text)
    )
    if has_time:
        return text
    return DAYTIME_PATTERN.sub(
        lambda match: DAYTIME_WORDS[match["part"][0].lower()][1], text, count=1)


def parse_exact_when(text: str, now: datetime) -> datetime | None:
    """Разбирает строку, в которой нет ничего, кроме времени.

    Если часть строки непонятна, возвращает None. Иначе событие могло бы
    незаметно попасть на другой день.
    """
    moment, rest = parse_when(text, now)
    return moment if moment and not EXTRA_WORDS.sub("", rest) else None


def parse_when(text: str, now: datetime) -> tuple[datetime | None, str]:
    """Возвращает найденное время и фразу без него."""
    prepared = _simplify(words_to_digits(text))

    relative = RELATIVE_PATTERN.search(prepared)
    if relative:
        return _parse_relative(prepared, relative, now)

    match, found_date = _find_date(prepared, now)
    if match:
        if found_date is None:
            # Другую дату подставлять нельзя: человек мог бы пропустить важное событие.
            return None, text
        return _parse_on_date(prepared, match, found_date)

    # Точного числа в просьбе нет, поэтому пропускать такие слова нельзя.
    if UNKNOWN_DATE.search(prepared) and not DAY_PATTERN.search(prepared):
        return None, text

    match, found_date = _find_weekday(prepared, now)
    if match and found_date:
        moment, rest = _parse_on_date(prepared, match, found_date)
        if moment and moment <= now:
            moment += timedelta(weeks=1)
        return moment, rest

    day = DAY_PATTERN.search(prepared)
    day_offset = DAY_OFFSETS[day["day"].lower()] if day else None
    clock = CLOCK_PATTERN.search(prepared)
    if clock:
        moment = _resolve_clock(clock, day_offset, now)
        if moment is None:
            return None, text
        return moment, _clean_rest(prepared, *([clock, day] if day else [clock]))

    if day and day_offset:
        moment = now.replace(hour=DEFAULT_HOUR, minute=0, second=0, microsecond=0)
        return moment + timedelta(days=day_offset), _clean_rest(prepared, day)
    return None, text
