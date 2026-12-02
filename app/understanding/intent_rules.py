"""Точные правила поверх догадки модели.

Модель сравнивает фразу с примерами, поэтому может принять вопрос за похожую команду:
«Почему выключается компьютер?» похоже на «выключи компьютер». Правила отклоняют
такие догадки. Тогда фразу разбирает ИИ, а без него Джарвис переспрашивает.
"""

import re

POLITE = r"(?:(?:джарвис|пожалуйста|давай|а|теперь|сейчас|быстро|срочно)\s+)*"
DEVICE = (
    r"(?:(?:мой|этот|наш)\s+)?"
    r"(?:компьютера?|комп|пк|ноутбук|ноут|систему|виндовс|винду|windows)"
)
ENDING = r"(?:\s+(?:пожалуйста|сейчас|прямо|немедленно|быстро|срочно))*"
TURN_OFF = r"(?:выключи|выключай|выруби|вырубай|отключи|отключай)(?:те)?"
RESTART = r"(?:перезагрузи|перезагружай|перезапусти|перезапускай)(?:те)?"

# Ошибка здесь стоит несохранённых файлов, поэтому должна совпасть вся фраза.
# Так не сработают вопросы, отрицания и просьбы сделать это позже.
EXACT_COMMANDS = {
    "shutdown": re.compile(
        rf"{POLITE}(?:{TURN_OFF}\s+{DEVICE}|{DEVICE}\s+{TURN_OFF}|"
        rf"заверши(?:те)?\s+работу(?:\s+{DEVICE})?){ENDING}"
    ),
    "restart": re.compile(
        rf"{POLITE}(?:{RESTART}\s+{DEVICE}|{DEVICE}\s+{RESTART}|"
        rf"(?:(?:сделай|выполни)\s+)?перезагрузк[ау](?:\s+{DEVICE})?|ребут(?:ни\s+{DEVICE})?)"
        rf"{ENDING}"
    ),
}

# Эти действия меняют что-то на компьютере. Вопрос о них — это ещё не просьба.
ACTION_INTENTS = {
    "open_program", "close_program", "open_website", "set_reminder", "add_note",
    "volume_up", "volume_down", "set_volume", "mute", "play_pause", "next_track",
    "previous_track", "take_screenshot", "lock_computer", "create_presentation",
    "create_document",
}
NOT_A_REQUEST = re.compile(
    r"(?:(?:а|и|но)\s+)?(?:как|почему|зачем|отчего|что|кто|где|когда|чем|сколько|"
    r"как(?:ой|ая|ое|ие)|расскажи|объясни|не)\b"
)

# Фраза о времени и дате состоит только из этих слов.
TIME_WORDS = set("""
а джарвис пожалуйста скажи подскажи мне сколько который какое сейчас щас уже у нас там точное
время времени час часов на часах
""".split())
DATE_WORDS = set("""
а джарвис пожалуйста скажи подскажи мне какое какая какой какого сегодня сейчас у нас
число числа дата дату день недели месяц год
""".split())

STATUS_ACTION = re.compile(
    r"\b(?:состояни|статус|диагностик|загруз|загруж|нагрузк|провер|насколько|сколько|"
    r"как\s+там|какой\s+заряд)"
)
STATUS_SUBJECT = re.compile(
    r"\b(?:компьютер|комп\b|пк\b|ноутбук|процессор|памят|оператив|диск|батаре|заряд|"
    r"систем[ауы]\b|диагностик)"
)
# «Сколько заряда у электрона» — вопрос не о компьютере.
OTHER_OWNER = re.compile(r"\bу\s+(?!меня\b|нас\b|компьютера\b|ноутбука\b)\w+")

# О прошлом, других планетах и климате прогноз погоды не знает.
NOT_CURRENT_WEATHER = re.compile(
    r"\b(?:быва\w+|был[аои]?|марс\w*|лун[аеы]|венер\w*|юпитер\w*|сатурн\w*|меркури\w*|"
    r"планет\w*|климат\w*|век\w*|почему|зависит|влияет|слов[ао]|переведи|что\s+такое)\b|\d{3,}"
)
ABOUT_USER = re.compile(
    r"\b(?:обо\s+мне|про\s+меня|мне|меня|мо[ийеяю]\w*|мы|я|запомнил[аи]?|память)\b"
)


def _is_about_computer(text: str) -> bool:
    return bool(
        STATUS_ACTION.search(text) and STATUS_SUBJECT.search(text)
        and not OTHER_OWNER.search(text)
    )


def fits_intent(intent: str, text: str) -> bool:
    """Проверяет, что фраза действительно может означать это действие.

    Текст должен быть уже обработан функцией normalize_text.
    """
    text = text.strip(" .,!?")
    if intent in EXACT_COMMANDS:
        return EXACT_COMMANDS[intent].fullmatch(text) is not None
    if intent in ACTION_INTENTS:
        return NOT_A_REQUEST.match(text) is None
    if intent == "tell_time":
        return set(text.split()) <= TIME_WORDS
    if intent == "tell_date":
        return set(text.split()) <= DATE_WORDS
    if intent == "system_status":
        return _is_about_computer(text)
    if intent == "get_weather":
        return NOT_CURRENT_WEATHER.search(text) is None
    if intent == "recall_facts":
        return text == "что ты помнишь" or ABOUT_USER.search(text) is not None
    return True
