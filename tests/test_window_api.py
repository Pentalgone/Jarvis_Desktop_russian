"""Проверки связи между окном и логикой Джарвиса."""

import json
from datetime import datetime, timedelta

import pytest

from app.assistant import Assistant
from app.assistant_reply import Reply
from app.brain.cloud_brain import BrainError
from app.memory.memory_store import MemoryStore
from app.settings import SettingsStore
from app.understanding.model_trainer import ModelTrainer
from app.window_api import MAX_MESSAGE_LENGTH, WindowApi

SMALL_PHRASES = {
    "open_program": ["открой блокнот", "запусти стим", "открой хром"],
    "tell_time": ["который час", "сколько времени", "скажи время"],
    "unknown": ["почему небо голубое", "расскажи про космос", "мне грустно"],
}


class FakeVoice:
    """Запоминает вызовы вместо работы с динамиками и микрофоном."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))


@pytest.fixture
def parts(tmp_path):
    memory = MemoryStore(tmp_path / "memory.db")
    trainer = ModelTrainer(memory, tmp_path / "model.npz", SMALL_PHRASES)
    settings = SettingsStore(tmp_path)
    assistant = Assistant(memory, trainer.load_or_train(), FakeVoice(), get_brain=lambda: None)
    events = []
    api = WindowApi(
        assistant, memory, settings, trainer, FakeVoice(), FakeVoice(), FakeVoice(),
        emit=lambda kind, **data: events.append((kind, data)),
    )
    api.test_events = events
    yield api, assistant, memory, settings, trainer
    memory.close()


def test_message_returns_reply_and_is_spoken(parts):
    api, *_ = parts
    reply = api.send_message("который час")
    assert reply["text"].startswith("Сэр, сейчас")
    assert api._speaker.calls[-1] == ("say", reply["text"], "")


def test_reply_is_not_spoken_when_voice_is_off(parts):
    api, *_ = parts
    api.change_setting("voice_enabled", False)
    api._speaker.calls.clear()
    api.send_message("который час")
    assert "say" not in [call[0] for call in api._speaker.calls]


@pytest.mark.parametrize("message", ["", "   ", None, 5, "а" * (MAX_MESSAGE_LENGTH + 1)])
def test_bad_message_is_rejected_with_explanation(parts, message):
    api, _, memory, *_ = parts
    assert "error" in api.send_message(message)
    assert memory.recent_messages(5) == []


def test_state_contains_memory_but_not_api_key(parts):
    api, *_ = parts
    api.save_api_key("deepseek", "sk-secret")
    api.send_message("я люблю космос")
    state = api.get_state()
    assert [fact["text"] for fact in state["facts"]] == ["ваши интересы — космос"]
    assert state["settings"]["api_keys"]["deepseek"] is True
    assert "sk-secret" not in json.dumps(state)


@pytest.mark.parametrize("provider, api_key", [("unknown", "key"), ("groq", 5), ("groq", "a b")])
def test_wrong_key_is_rejected_with_explanation(parts, provider, api_key):
    api, *_ = parts
    assert "error" in api.save_api_key(provider, api_key)


def test_connection_check_reports_each_service(parts, monkeypatch):
    api, *_ = parts
    api.save_api_key("deepseek", "key-one")
    api.save_api_key("groq", "key-two")

    def chat(brain, messages, tools):
        provider, _ = brain._providers[0]
        if provider.id == "deepseek":
            raise BrainError("DeepSeek: сработал лимит запросов")
        return {"role": "assistant", "content": "ок"}

    monkeypatch.setattr("app.brain.cloud_brain.CloudBrain.chat", chat)
    report = api.check_brain()["text"]
    assert "лимит" in report and "Groq: работает" in report and "key-" not in report


def test_connection_check_without_key_explains_next_step(parts):
    api, *_ = parts
    assert "ключ" in api.check_brain()["error"].lower()


def test_microphone_setting_starts_and_stops_listener(parts):
    api, *_ = parts
    api.change_setting("microphone_enabled", True)
    api.change_setting("microphone_enabled", False)
    assert [call[0] for call in api._listener.calls] == ["start", "stop"]


def test_voice_command_is_shown_in_window(parts):
    api, *_ = parts
    api.handle_voice_command("джарвис который час")
    kind, data = [event for event in api.test_events if event[0] == "voice_message"][0]
    assert data["question"] == "который час"
    assert data["reply"]["text"].startswith("Сэр, сейчас")


def test_any_question_can_be_answered_without_name(parts):
    api, *_ = parts
    api._speak(Reply("Сэр, когда напомнить?", expects_answer=True))
    assert ("expect_answer",) in api._listener.calls


def test_due_reminder_is_shown_and_spoken(parts):
    api, _, memory, *_ = parts
    now = datetime.now()
    memory.add_reminder("чайник", now - timedelta(seconds=1))
    api.check_reminders(now)
    assert "чайник" in [data["text"] for kind, data in api.test_events if kind == "reminder"][0]
    assert "чайник" in api._speaker.calls[-1][1]


def test_erasing_memory_also_erases_learned_phrases(parts):
    api, assistant, memory, _, trainer = parts
    memory.add_example("погнали", "open_program")
    assistant.model = trainer.load_or_train()
    assert assistant.model.predict("погнали").confidence == 1.0
    api.erase_memory()
    assert assistant.model.predict("погнали").confidence < 1.0
    # В сохранённом файле модели личных фраз тоже быть не должно.
    assert trainer.load_or_train().predict("погнали").confidence < 1.0


def test_model_is_loaded_from_file_second_time(parts, monkeypatch):
    *_, trainer = parts

    def fail(*args, **kwargs):
        raise AssertionError("модель обучается заново")

    monkeypatch.setattr("app.understanding.intent_model.IntentModel.train", fail)
    assert trainer.load_or_train().intents == sorted(SMALL_PHRASES)


# ---------- Чаты сохраняются и продолжаются после перезапуска ----------

def test_chat_is_saved_and_continues_after_restart(parts, tmp_path):
    api, assistant, memory, settings, trainer = parts
    api.send_message("который час")
    [chat] = api.get_chats()["chats"]
    assert chat["title"] == "который час" and chat["count"] == 2
    # Новый экземпляр окна — как после перезапуска программы.
    restarted = WindowApi(assistant, memory, settings, trainer, FakeVoice(), FakeVoice(),
                          FakeVoice(), emit=lambda kind, **data: None)
    assert restarted.get_chats()["current"] == chat["id"]
    opened = restarted.open_chat(chat["id"])
    assert [message["author"] for message in opened["messages"]] == ["user", "assistant"]
    assert opened["messages"][1]["text"].startswith("Сэр, сейчас")
    assert [author for author, *_ in assistant._conversation] == ["user", "assistant"]


def test_new_chat_starts_clean_and_old_one_stays(parts):
    api, assistant, *_ = parts
    api.send_message("который час")
    first = api.get_chats()["current"]
    api.new_chat()
    assert api.get_chats()["current"] is None and assistant._conversation == []
    api.send_message("сколько времени")
    chats = api.get_chats()
    assert len(chats["chats"]) == 2 and chats["current"] != first


def test_chat_can_be_renamed_and_deleted(parts):
    api, *_ = parts
    api.send_message("который час")
    chat_id = api.get_chats()["current"]
    assert api.rename_chat(chat_id, "  Про  время ")["chats"][0]["title"] == "Про время"
    assert "error" in api.rename_chat(chat_id, "   ")
    assert api.delete_chat(chat_id)["chats"] == []
    assert api.get_chats()["current"] is None
    assert "error" in api.open_chat(chat_id)


def test_voice_command_is_saved_to_open_chat(parts):
    api, *_ = parts
    api.handle_voice_command("джарвис который час")
    [chat] = api.get_chats()["chats"]
    messages = api.open_chat(chat["id"])["messages"]
    assert messages[0]["text"] == "который час"


def test_erasing_memory_removes_chats(parts):
    api, *_ = parts
    api.send_message("который час")
    api.erase_memory()
    assert api.get_chats() == {"current": None, "chats": []}
