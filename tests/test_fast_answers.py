"""Проверки быстрых ответов: подтверждение, работа без ИИ и точные записи."""

import threading
import time
from datetime import datetime

import pytest

from app.assistant import Assistant
from app.brain.cloud_brain import BrainError
from app.memory.memory_store import MemoryStore
from app.voice.phrases import PhraseLibrary
from app.voice.speaker import Speaker
from app.window_api import WindowApi
from tests.test_voice_dialog import Brain, Computer, base_model  # noqa: F401
from tests.test_voice_pack import make_wav
from tools.install_voice_pack import PHRASE_FILES


@pytest.fixture
def make(tmp_path, base_model):  # noqa: F811
    memory = MemoryStore(tmp_path / "memory.db")

    def create(brain=None):
        events = []
        jarvis = Assistant(
            memory, base_model, Computer(), get_brain=lambda: brain,
            get_time=lambda: datetime(2026, 11, 30, 16, 0),
            on_accepted=lambda: events.append("accepted"),
        )
        jarvis.events = jarvis.computer.calls = events
        return jarvis

    yield create
    memory.close()


# ---------- Подтверждение ----------

@pytest.mark.parametrize("text", [
    "открой блокнот", "сделай звук потише", "сделай скриншот", "закрой блокнот",
])
def test_command_is_accepted_before_action(make, text):
    jarvis = make(Brain())
    jarvis.handle(text)
    assert jarvis.events[0] == "accepted" and len(jarvis.events) > 1
    assert jarvis.events.count("accepted") == 1


def test_ai_request_is_accepted_before_waiting(make):
    jarvis = make()

    class SlowBrain(Brain):
        def chat(self, messages, tools):
            assert jarvis.events == ["accepted"]
            return super().chat(messages, tools)

    brain = SlowBrain("жил-был робот.")
    jarvis._get_brain = lambda: brain
    assert "робот" in jarvis.handle("расскажи мне сказку").text


def test_two_commands_are_accepted_once(make):
    jarvis = make(Brain())
    jarvis.handle("открой блокнот и сделай звук потише")
    assert jarvis.events.count("accepted") == 1


@pytest.mark.parametrize("text", ["который час", "Джарвис", "выключи компьютер"])
def test_question_is_not_accepted_as_command(make, text):
    jarvis = make(Brain())
    jarvis.handle(text)
    assert "accepted" not in jarvis.events


def test_dangerous_command_is_accepted_after_yes(make):
    jarvis = make(Brain())
    jarvis.handle("выключи компьютер")
    jarvis.handle("да")
    assert jarvis.events == ["accepted", "shutdown"]


# ---------- Работа без ожидания ИИ ----------

@pytest.mark.parametrize("text", [
    "открой блокнот и сделай звук потише", "закрой блокнот", "сделай скриншот",
    "напомни через 10 минут про чай", "запиши купить хлеб", "загугли погоду в минске",
    "сделай звук погромче", "который час",
])
def test_clear_command_does_not_wait_for_ai(make, text):
    brain = Brain()
    make(brain).handle(text)
    assert brain.tools == []


@pytest.mark.parametrize("text", [
    "создай презентацию про космос", "открой мой реферат", "какая погода завтра",
    "если идёт дождь, открой блокнот", "найди мой реферат", "расскажи мне сказку",
    "почему браузер закрывается", "загугли котиков и сделай презентацию",
    "найди в интернете сказку и расскажи её",
])
def test_complex_request_goes_to_ai(make, text):
    brain = Brain("хорошо.")
    jarvis = make(brain)
    jarvis.handle(text)
    assert len(brain.tools) == 1
    assert jarvis.computer.calls == ["accepted"]


def test_presentation_with_exact_text_does_not_wait_for_ai(make):
    brain = Brain()
    jarvis = make(brain)
    jarvis._handlers["create_presentation"] = lambda slots, now: "презентация открыта."
    reply = jarvis.handle("создай презентацию где написано привет")
    assert brain.tools == [] and reply.phrase == "done"


def test_failed_action_is_not_repeated_by_ai(make):
    brain = Brain("не должен понадобиться.")
    jarvis = make(brain)

    def fail(name):
        raise OSError("сбой")

    jarvis.computer.open_program = fail
    assert jarvis.handle("открой блокнот").phrase == "failed"
    assert brain.tools == []


def test_ai_error_after_local_problem_is_shown(make):
    class BrokenBrain(Brain):
        def chat(self, messages, tools):
            raise BrainError("GigaChat: нет связи")

    jarvis = make(BrokenBrain())
    jarvis.computer.title = None
    assert "нет связи" in jarvis.handle("открой фотошоп").text
    assert jarvis.events.count("accepted") == 1


# ---------- Записи ----------

def test_recordings_match_situations():
    assert PHRASE_FILES["done"] == ["Запрос выполнен сэр.wav"]
    assert PHRASE_FILES["opening"] == ["Загружаю сэр.wav"]
    assert PHRASE_FILES["diagnostics"] == ["Проверка завершена.wav"]
    assert set(PHRASE_FILES["working"]) == {
        "Есть.wav", "Да сэр.wav", "Да сэр(второй).wav",
    }
    # На слух эта запись похожа на «Как поживаете».
    assert not any("Как пожелаете .wav" in names for names in PHRASE_FILES.values())


def start_speaker(tmp_path, monkeypatch, voice="recordings", other="none"):
    played, first = [], threading.Event()

    def play(self, audio, rate):
        played.append(rate)
        first.set()
        deadline = time.monotonic() + 0.4
        while time.monotonic() < deadline and not self._stop_requested.is_set():
            time.sleep(0.01)
        played.append("stopped" if self._stop_requested.is_set() else "finished")

    monkeypatch.setattr(Speaker, "_play", play)
    monkeypatch.setattr(Speaker, "_load_model", lambda self, voice: None)
    speaker = Speaker(
        tmp_path, lambda: (voice, "normal"), lambda: other, PhraseLibrary(tmp_path),
        lambda: tmp_path, on_start=lambda levels: None, on_end=lambda: None,
    )
    return speaker, played, first


def wait_for(played, count):
    deadline = time.monotonic() + 5
    while len(played) < count and time.monotonic() < deadline:
        time.sleep(0.02)
    return played


def test_result_waits_until_acceptance_is_said(tmp_path, monkeypatch):
    make_wav(tmp_path / "working_1.wav", rate=8000)
    make_wav(tmp_path / "done_1.wav", rate=9000)
    speaker, played, first = start_speaker(tmp_path, monkeypatch)
    speaker.acknowledge()
    assert first.wait(3)
    speaker.say_next("Готово", "done")
    assert wait_for(played, 4) == [8000, "finished", 9000, "finished"]


def test_new_command_interrupts_old_answer(tmp_path, monkeypatch):
    make_wav(tmp_path / "working_1.wav", rate=8000)
    make_wav(tmp_path / "done_1.wav", rate=9000)
    speaker, played, first = start_speaker(tmp_path, monkeypatch)
    speaker.say("Готово", "done")
    assert first.wait(3)
    speaker.acknowledge()
    assert wait_for(played, 4) == [9000, "stopped", 8000, "finished"]


def test_slow_clone_never_says_acceptance(tmp_path, monkeypatch):
    speaker, _, _ = start_speaker(tmp_path, monkeypatch, other="clone")
    assert [len(audio) for audio, _ in speaker._prepare_sounds("Принято.", "working")] == [0]


class FakeSpeaker:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *args: self.calls.append(name)


@pytest.mark.parametrize("voice_enabled, expected", [
    (True, ["stop", "acknowledge", "say_next"]), (False, ["stop"]),
])
def test_window_says_acceptance_then_result(make, voice_enabled, expected):
    speaker, jarvis = FakeSpeaker(), make(Brain())
    settings = {"voice_enabled": voice_enabled}
    api = WindowApi(jarvis, None, settings, None, speaker, FakeSpeaker(), None, None)
    jarvis._on_accepted = api._acknowledge
    api.send_message("открой блокнот")
    assert speaker.calls == expected
    speaker.calls.clear()
    api.send_message("который час")
    # Прошлое подтверждение не влияет на следующий ответ.
    assert speaker.calls == (["stop", "say"] if voice_enabled else ["stop"])
