"""Проверки голоса, путей к моделям и настроек. Микрофон и динамики не нужны."""

import json
from pathlib import Path

import numpy as np
import pytest

from app.settings import SettingsStore
from app.voice.listener import ListeningSession
from app.voice.model_files import copy_to_latin_path, is_latin_path
from app.voice.speaker import loudness_levels, prepare_for_speech


# ---------- Путь без русских букв ----------

def test_latin_path_is_recognized():
    assert is_latin_path(Path("C:/Users/alex/models"))
    assert not is_latin_path(Path("C:/Рабочий стол/models"))


def test_models_are_copied_out_of_russian_folder(tmp_path):
    source = tmp_path / "модели"
    source.mkdir()
    (source / "model.bin").write_bytes(b"model")
    target = copy_to_latin_path(source, [tmp_path / "папка", tmp_path / "safe"])
    assert target.parent == tmp_path / "safe"
    assert (target / "model.bin").read_bytes() == b"model"


def test_interrupted_copy_is_repaired(tmp_path):
    source = tmp_path / "модели"
    source.mkdir()
    (source / "a.bin").write_bytes(b"first")
    (source / "b.bin").write_bytes(b"second")
    target = copy_to_latin_path(source, [tmp_path / "safe"])
    # Так выглядит папка, если компьютер выключился во время копирования.
    (target / "a.bin").write_bytes(b"fi")
    (target / "b.bin").unlink()
    copy_to_latin_path(source, [tmp_path / "safe"])
    assert (target / "a.bin").read_bytes() == b"first"
    assert (target / "b.bin").read_bytes() == b"second"


# ---------- Речь ----------

@pytest.mark.parametrize("text, expected", [
    ("Сэр, загрузка 30%", "Сэр, загрузка 30 процентов"),
    ("Москва: -5°, ветер 3 м/с", "Москва: минус 5 градусов, ветер 3 метров в секунду"),
    ("Москва: +5°", "Москва: плюс 5 градусов"),
    ("Открываю «Блокнот»", "Открываю Блокнот"),
    ("сохранён: C:\\Users\\a\\Снимок.png.", "сохранён: Снимок."),
])
def test_text_is_prepared_for_speech(text, expected):
    assert prepare_for_speech(text) == expected


def test_loudness_follows_sound():
    rate = 1000
    silence = np.zeros(rate, dtype=np.int16)
    loud = np.full(rate, 20000, dtype=np.int16)
    levels = loudness_levels(np.concatenate([silence, loud]), rate, levels_per_second=10)
    assert len(levels) == 20
    assert max(levels[:10]) == 0 and min(levels[10:]) > 0.5
    assert all(0 <= level <= 1 for level in levels)


# ---------- Когда слушать команду ----------

def test_phrase_without_name_is_ignored():
    session = ListeningSession()
    assert session.accept("открой блокнот", now=0) is None


def test_phrase_with_name_becomes_command():
    session = ListeningSession()
    assert session.accept("джарвис открой блокнот", now=0) == "джарвис открой блокнот"


def test_command_after_name_does_not_need_name_again():
    session = ListeningSession()
    assert session.accept("джарвис", now=0) == "джарвис"
    assert session.accept("открой блокнот", now=3) == "открой блокнот"
    assert session.accept("ещё какой-то разговор", now=4) is None


def test_waiting_for_command_ends_after_timeout():
    session = ListeningSession()
    session.accept("джарвис", now=0)
    assert session.accept("разговор в комнате", now=60) is None


def test_answer_to_question_does_not_need_name():
    session = ListeningSession()
    session.expect_answer(now=0)
    assert session.accept("да", now=5) == "да"


def test_name_is_found_inside_phrase():
    session = ListeningSession()
    assert session.accept("так джарвис который час", now=0) == "джарвис который час"


@pytest.mark.parametrize("heard", ["джерри", "жары", "джарви"])
def test_misheard_name_at_start_is_accepted(heard):
    assert ListeningSession().accept(f"{heard} который час", now=0) == "джарвис который час"


@pytest.mark.parametrize("phrase", ["летом много жары", "смотрели том и джерри", "жарыш"])
def test_similar_word_in_conversation_is_ignored(phrase):
    assert ListeningSession().accept(phrase, now=0) is None


# ---------- Настройки ----------

def test_settings_are_saved(tmp_path):
    SettingsStore(tmp_path).update({"voice_enabled": False})
    assert SettingsStore(tmp_path).get("voice_enabled") is False


def test_microphone_is_off_by_default(tmp_path):
    assert SettingsStore(tmp_path).get("microphone_enabled") is False


def test_unknown_or_wrong_setting_is_rejected(tmp_path):
    settings = SettingsStore(tmp_path)
    with pytest.raises(ValueError):
        settings.update({"unknown": True})
    with pytest.raises(ValueError):
        settings.update({"voice_enabled": "да"})


def test_broken_settings_file_is_replaced_with_defaults(tmp_path):
    (tmp_path / "settings.json").write_text("{сломано", encoding="utf-8")
    assert SettingsStore(tmp_path).get("voice_enabled") is True


def test_api_keys_are_separate_encrypted_and_hidden(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_api_key("deepseek", "sk-secret-one")
    settings.save_api_key("groq", "gsk-secret-two")
    saved = b"".join(path.read_bytes() for path in tmp_path.iterdir())
    assert b"secret" not in saved
    assert "secret" not in json.dumps(settings.public_values())
    assert settings.public_values()["api_keys"] == {
        "deepseek": True, "gigachat": False, "groq": True, "yandex": False,
        "tokenrouter": False, "coarena": False,
    }
    restored = SettingsStore(tmp_path)
    assert restored.load_api_key("deepseek") == "sk-secret-one"
    assert restored.load_api_key("groq") == "gsk-secret-two"


def test_deleting_one_key_keeps_the_other(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_api_key("deepseek", "one")
    settings.save_api_key("groq", "two")
    settings.save_api_key("deepseek", "")
    assert settings.load_api_key("deepseek") is None
    assert settings.load_api_key("groq") == "two"


@pytest.mark.parametrize("provider", ["unknown", "../evil", ""])
def test_key_for_unknown_service_is_rejected(tmp_path, provider):
    with pytest.raises(ValueError):
        SettingsStore(tmp_path).save_api_key(provider, "secret")


@pytest.mark.parametrize("api_key", ["ключ", "two words", "line\nbreak", "a" * 600])
def test_wrong_key_format_is_rejected(tmp_path, api_key):
    # Перенос строки в ключе мог бы добавить в запрос посторонний заголовок.
    with pytest.raises(ValueError):
        SettingsStore(tmp_path).save_api_key("deepseek", api_key)


def test_main_service_goes_first(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_api_key("deepseek", "one")
    settings.save_api_key("groq", "two")
    settings.update({"brain_provider": "groq"})
    chosen = [(provider.id, key) for provider, key in settings.list_providers()]
    assert chosen == [("groq", "two"), ("deepseek", "one")]


def test_service_without_key_is_skipped(tmp_path):
    settings = SettingsStore(tmp_path)
    assert settings.list_providers() == []
    settings.save_api_key("groq", "two")
    assert [provider.id for provider, _ in settings.list_providers()] == ["groq"]
