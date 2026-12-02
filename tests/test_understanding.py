"""Проверки того, как Джарвис понимает фразы."""

from datetime import datetime

import pytest

from app.understanding.command_parser import extract_slots, split_commands
from app.understanding.intent_model import IntentModel
from app.understanding.text_tools import remove_wake_word, words_to_digits
from app.understanding.time_parser import parse_when
from app.understanding.training_phrases import TRAINING_PHRASES


@pytest.fixture(scope="module")
def trained_model():
    model = IntentModel()
    model.train(TRAINING_PHRASES)
    return model


# ---------- Слова и числа ----------

@pytest.mark.parametrize("phrase, expected", [
    ("Джарвис, открой браузер", (True, "открой браузер")),
    ("эй джарвис который час", (True, "который час")),
    ("Jarvis включи музыку", (True, "включи музыку")),
    ("открой браузер", (False, "открой браузер")),
    ("джарвис", (True, "")),
])
def test_wake_word_is_removed(phrase, expected):
    assert remove_wake_word(phrase) == expected


@pytest.mark.parametrize("phrase, expected", [
    ("с одним слайдом", "с 1 слайдом"),
    ("через двадцать пять минут", "через 25 минут"),
    ("сто сорок два плюс восемь", "142 плюс 8"),
    ("десять двадцать", "10 20"),
    ("открой блокнот", "открой блокнот"),
])
def test_number_words_become_digits(phrase, expected):
    assert words_to_digits(phrase) == expected


# ---------- Время ----------

NOW = datetime(2026, 11, 29, 15, 0)


@pytest.mark.parametrize("phrase, expected_time, expected_rest", [
    ("через 10 минут выключить чайник", datetime(2026, 11, 29, 15, 10), "выключить чайник"),
    ("через полчаса позвонить маме", datetime(2026, 11, 29, 15, 30), "позвонить маме"),
    ("через час сделать уроки", datetime(2026, 11, 29, 16, 0), "сделать уроки"),
    ("в 18:30 тренировка", datetime(2026, 11, 29, 18, 30), "тренировка"),
    ("в 6 вечера тренировка", datetime(2026, 11, 29, 18, 0), "тренировка"),
    ("завтра в 9 утра контрольная", datetime(2026, 11, 30, 9, 0), "контрольная"),
    # Без уточнения берём ближайшее будущее время: сейчас 15:00, значит «в 6» это 18:00.
    ("в 6 про тренировку", datetime(2026, 11, 29, 18, 0), "про тренировку"),
    # Время уже прошло, поэтому напоминание переносится на завтра.
    ("в 14:00 обед", datetime(2026, 11, 30, 14, 0), "обед"),
])
def test_time_is_found_in_phrase(phrase, expected_time, expected_rest):
    assert parse_when(phrase, NOW) == (expected_time, expected_rest)


def test_phrase_without_time_returns_none():
    assert parse_when("купить молоко", NOW) == (None, "купить молоко")


def test_impossible_time_is_not_accepted():
    assert parse_when("в 25:70 обед", NOW)[0] is None


# ---------- Намерения ----------

# Этих фраз нет среди обучающих примеров, иначе проверка ничего бы не показала.
UNSEEN_PHRASES = [
    ("сделай презу на один слайд напиши там привет", "create_presentation"),
    ("создать презентацию с одним слайдов где написано придёт", "create_presentation"),
    ("мне бы презентацию про космос на пять слайдов", "create_presentation"),
    ("сделай мне вордовский документ с текстом план", "create_document"),
    ("запусти пожалуйста телеграм", "open_program"),
    ("вруби стим", "open_program"),
    ("закрой ка блокнот", "close_program"),
    ("загугли рецепт блинов", "search_web"),
    ("напомни мне через десять минут про чайник", "set_reminder"),
    ("какие у меня есть напоминания", "list_reminders"),
    ("запиши в заметки купить хлеб", "add_note"),
    ("сколько сейчас времени", "tell_time"),
    ("сколько будет двенадцать умножить на восемь", "calculate"),
    ("сделай звук погромче", "volume_up"),
    ("звук потише сделай", "volume_down"),
    ("насколько загружен процессор", "system_status"),
    ("сделай скриншот экрана", "take_screenshot"),
    ("какая погода в москве", "get_weather"),
    ("запомни что мне нравится горный велосипед", "remember_fact"),
    ("а что ты уже успел обо мне запомнить", "recall_facts"),
    ("привет как делишки", "how_are_you"),
    ("что ты умеешь делать", "help"),
    ("спасибо тебе", "thanks"),
    ("выключи мой компьютер", "shutdown"),
]


def test_unseen_phrases_are_not_in_training_data():
    known = {phrase.lower() for phrases in TRAINING_PHRASES.values() for phrase in phrases}
    assert not [phrase for phrase, _ in UNSEEN_PHRASES if phrase in known]


@pytest.mark.parametrize("phrase, intent", UNSEEN_PHRASES)
def test_model_understands_unseen_phrase(trained_model, phrase, intent):
    assert trained_model.predict(phrase).intent == intent


@pytest.mark.parametrize("phrase", [
    "абвгд клмн",
    "синхрофазотрон квантует бозоны",
    "почему небо голубое",
])
def test_model_is_not_confident_about_unknown_phrase(trained_model, phrase):
    assert not trained_model.predict(phrase).is_confident


def test_dangerous_action_is_not_chosen_for_similar_phrase(trained_model):
    prediction = trained_model.predict("выключи музыку")
    assert prediction.intent != "shutdown" or not prediction.is_confident


@pytest.mark.parametrize("phrase", ["выключи свет", "выключи телевизор", "выруби чайник"])
def test_other_devices_do_not_shut_down_computer(trained_model, phrase):
    prediction = trained_model.predict(phrase)
    assert prediction.intent not in ("shutdown", "restart") or not prediction.is_confident


@pytest.mark.parametrize("phrase", ["открой фотошоп", "открой доту", "открой твич"])
def test_unknown_program_or_site_is_opened_without_question(trained_model, phrase):
    prediction = trained_model.predict(phrase)
    assert prediction.intent in ("open_program", "open_website") and prediction.is_confident


def test_model_learns_new_user_phrase(trained_model):
    model = IntentModel()
    phrase = "погнали кодить"
    assert model.train(TRAINING_PHRASES) is None
    assert model.predict(phrase).intent != "open_program" or not model.predict(phrase).is_confident
    model.train(TRAINING_PHRASES, user_examples=[(phrase, "open_program")])
    learned = model.predict(phrase)
    assert learned.intent == "open_program" and learned.is_confident


def test_saved_model_gives_same_answer(trained_model, tmp_path):
    cache_file = tmp_path / "model.npz"
    trained_model.save(cache_file, "версия 1")
    restored = IntentModel()
    assert restored.load(cache_file, "версия 1")
    phrase = "запусти пожалуйста телеграм"
    assert restored.predict(phrase) == trained_model.predict(phrase)


def test_outdated_or_broken_model_file_is_ignored(trained_model, tmp_path):
    cache_file = tmp_path / "model.npz"
    trained_model.save(cache_file, "версия 1")
    assert not IntentModel().load(cache_file, "версия 2")
    cache_file.write_bytes(b"broken")
    assert not IntentModel().load(cache_file, "версия 1")
    assert not IntentModel().load(tmp_path / "missing.npz", "версия 1")


# ---------- Детали команды ----------

@pytest.mark.parametrize("phrase, intent, expected", [
    ("создай презентацию с одним слайдом где написано Привет", "create_presentation",
     {"slide_count": 1, "text": "Привет", "topic": ""}),
    ("сделай презентацию про космос на 5 слайдов", "create_presentation",
     {"slide_count": 5, "text": "", "topic": "космос"}),
    ("создай презентацию и напиши там Привет, мир", "create_presentation",
     {"slide_count": 1, "text": "Привет, мир", "topic": ""}),
    ("создай документ с текстом План на неделю", "create_document",
     {"text": "План на неделю", "topic": ""}),
    ("открой пожалуйста телеграм", "open_program", {"name": "телеграм"}),
    ("закрой блокнот", "close_program", {"name": "блокнот"}),
    ("загугли рецепт блинов", "search_web", {"query": "рецепт блинов"}),
    ("найди в интернете как собрать пк", "search_web", {"query": "как собрать пк"}),
    ("открой сайт github.com", "open_website", {"address": "github.com"}),
    ("запиши в заметки купить хлеб", "add_note", {"text": "купить хлеб"}),
    ("какая погода в Москве", "get_weather", {"city": "Москве"}),
    ("громкость на 30", "set_volume", {"level": 30}),
    ("запомни что я люблю космос", "remember_fact", {"fact": "я люблю космос"}),
    ("сколько будет 12 умножить на 8", "calculate", {"expression": "12 умножить на 8"}),
])
def test_command_details_are_extracted(phrase, intent, expected):
    assert extract_slots(phrase, intent, NOW) == expected


def test_reminder_details_include_time_and_text():
    slots = extract_slots("напомни мне через десять минут про чайник", "set_reminder", NOW)
    assert slots == {"when": datetime(2026, 11, 29, 15, 10), "text": "чайник"}


# ---------- Несколько команд подряд ----------

@pytest.mark.parametrize("phrase, expected", [
    ("открой блокнот и сделай звук потише", ["открой блокнот", "сделай звук потише"]),
    ("открой хром потом запусти стим", ["открой хром", "запусти стим"]),
    # «Напиши» относится к презентации, отдельной командой она не становится.
    ("создай презентацию и напиши там привет", ["создай презентацию и напиши там привет"]),
    # Текст заметки нельзя разрезать, даже если в нём есть глагол.
    ("запиши купить хлеб и открой дверь", ["запиши купить хлеб и открой дверь"]),
    ("найди фильм про кошек и собак", ["найди фильм про кошек и собак"]),
])
def test_compound_phrase_is_split_safely(phrase, expected):
    assert split_commands(phrase) == expected
