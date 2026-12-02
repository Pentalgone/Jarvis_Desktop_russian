"""Проверки памяти: факты, темы, поправки, привычки и личные команды."""

from datetime import datetime, timedelta

import pytest

from app.memory.fact_finder import find_facts
from app.memory.memory_store import MemoryStore

NOW = datetime(2026, 11, 29, 15, 0)


@pytest.fixture
def store(tmp_path):
    memory = MemoryStore(tmp_path / "memory.db")
    yield memory
    memory.close()


@pytest.mark.parametrize("phrase, expected", [
    ("меня зовут Саша", [("name", "Саша")]),
    ("я живу в Минске", [("city", "Минск")]),
    ("я живу в Липецке", [("city", "Липецк")]),
    ("я люблю астрономию", [("like", "астрономию")]),
    ("мне нравится играть на гитаре", [("like", "играть на гитаре")]),
    ("я не люблю кофе", [("dislike", "кофе")]),
    ("мой любимый цвет синий", [("other", "мой любимый цвет синий")]),
    ("называй меня капитан", [("address", "капитан")]),
    ("открой блокнот", []),
    ("я люблю ли космос?", []),
])
def test_facts_are_found_in_conversation(phrase, expected):
    assert find_facts(phrase) == expected


def test_fact_survives_restart(tmp_path):
    path = tmp_path / "memory.db"
    first = MemoryStore(path)
    first.add_fact("like", "космос", NOW)
    first.close()
    second = MemoryStore(path)
    assert [fact.text for fact in second.list_facts()] == ["космос"]
    second.close()


def test_same_fact_is_not_saved_twice(store):
    assert store.add_fact("like", "космос", NOW)
    assert not store.add_fact("like", "Космос", NOW)
    assert len(store.list_facts()) == 1


def test_new_name_replaces_old_name(store):
    store.add_fact("name", "Саша", NOW)
    store.add_fact("name", "Женя", NOW)
    assert store.get_single_fact("name") == "Женя"
    assert len(store.list_facts()) == 1


def test_changed_preference_replaces_opposite_one(store):
    store.add_fact("like", "кофе", NOW)
    store.add_fact("dislike", "кофе", NOW)
    assert [(fact.kind, fact.text) for fact in store.list_facts()] == [("dislike", "кофе")]


def test_relevant_fact_is_found_despite_word_ending(store):
    store.add_fact("other", "контрольная по физике будет в пятницу", NOW)
    store.add_fact("like", "космос", NOW)
    found = store.search_facts("когда у меня контрольная по физике")
    assert found and found[0].text == "контрольная по физике будет в пятницу"


def test_unrelated_question_finds_nothing(store):
    store.add_fact("like", "космос", NOW)
    assert store.search_facts("как приготовить борщ") == []


def test_fact_can_be_deleted(store):
    store.add_fact("like", "космос", NOW)
    store.delete_fact(store.list_facts()[0].id)
    assert store.list_facts() == []


def test_frequent_topic_becomes_interest(store):
    for phrase in ("расскажи про космос", "я читал о космосе", "хочу увидеть космос"):
        store.record_topics(phrase, NOW)
    store.record_topics("сегодня смотрел фильм", NOW)
    interests = store.list_interests()
    assert interests[0].count == 3
    assert interests[0].title == "космос"
    assert "фильм" not in [interest.title for interest in interests]


def test_command_words_do_not_become_topics(store):
    for _ in range(3):
        store.record_topics("открой пожалуйста сделай напомни", NOW)
    assert store.list_interests() == []


def test_only_subject_of_command_becomes_topic(store):
    for phrase in ("Собери первые фото и добавь в слайд", "вырежи из видео пять секунд",
                   "сделай презентацию про вулканы", "Добавь слайд о вулканах"):
        store.record_topics(phrase, NOW)
        store.record_topics(phrase, NOW)
    assert {interest.title for interest in store.list_interests()} <= {"вулканы", "вулканах"}
    assert len(store.list_interests()) == 1


def test_topic_can_be_forgotten(store):
    for phrase in ("расскажи про космос", "я читал о космосе"):
        store.record_topics(phrase, NOW)
    assert store.delete_topics("про космос") == 1
    assert store.list_interests() == []


def test_correction_is_remembered_and_can_change(store):
    store.add_example("погнали кодить", "open_program")
    store.add_example("погнали кодить", "open_website")
    assert store.list_examples() == [("погнали кодить", "open_website")]


def test_custom_command_is_found_regardless_of_case(store):
    store.save_custom_command("Рабочий режим", "открой блокнот и сделай звук потише")
    assert store.find_custom_command("рабочий режим!") == "открой блокнот и сделай звук потише"
    assert store.find_custom_command("рабочий") is None


def test_habit_is_suggested_at_usual_hour(store):
    for day in range(3):
        store.record_action("открой стим", NOW - timedelta(days=day))
    store.record_action("открой блокнот", NOW)
    assert store.suggest_habits(NOW) == ["открой стим"]
    assert store.suggest_habits(NOW.replace(hour=3)) == []


def test_repeating_action_in_one_day_is_not_a_habit(store):
    for minute in range(5):
        store.record_action("открой стим", NOW + timedelta(minutes=minute))
    assert store.suggest_habits(NOW) == []


def test_due_reminder_is_returned_once(store):
    store.add_reminder("чайник", NOW)
    store.add_reminder("тренировка", NOW + timedelta(hours=3))
    assert [item.text for item in store.take_due_reminders(NOW)] == ["чайник"]
    assert store.take_due_reminders(NOW) == []
    assert [item.text for item in store.list_reminders()] == ["тренировка"]


def test_notes_are_saved_and_deleted(store):
    store.add_note("купить хлеб", NOW)
    note = store.list_notes()[0]
    assert note.text == "купить хлеб"
    store.delete_note(note.id)
    assert store.list_notes() == []


def test_erase_all_removes_personal_data(store):
    store.add_fact("like", "космос", NOW)
    store.add_message("user", "привет", NOW)
    store.record_topics("космос космос", NOW)
    store.add_example("погнали", "open_program")
    store.save_custom_command("старт", "открой блокнот")
    store.record_action("открой стим", NOW)
    store.add_note("заметка", NOW)
    store.add_reminder("чай", NOW)
    store.erase_all()
    assert store.list_facts() == [] and store.recent_messages(10) == []
    assert store.list_examples() == [] and store.list_custom_commands() == []
    assert store.list_notes() == [] and store.list_reminders() == []
    assert store.list_interests(min_count=1) == []
