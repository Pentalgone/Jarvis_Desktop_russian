"""Проверки живого разговора: имя, быстрые команды, сказки и чистый звук."""

import json
from datetime import datetime

import numpy as np
import pytest

from app.assistant import Assistant
from app.memory.memory_store import MemoryStore
from app.understanding.intent_model import IntentModel
from app.understanding.training_phrases import TRAINING_PHRASES
from app.voice import listener as listener_module
from app.voice.clone_voice import clean_edges, is_plausible, split_for_clone
from app.voice.listener import CALL_DELAY_SECONDS, Listener
from tools import install_voice_pack as installer
from tools.install_voice_pack import PHRASE_FILES, activate

RATE = 24000


# ---------- Имя «Джарвис» ----------

class Recognizer:
    """Возвращает заранее заданные результаты: (фраза закончена, текст)."""

    def __init__(self):
        self.step = (False, "")

    def AcceptWaveform(self, block):
        return self.step[0]

    def PartialResult(self):
        return json.dumps({"partial": self.step[1]})

    def Result(self):
        return json.dumps({"text": self.step[1]})


@pytest.fixture
def hear(monkeypatch):
    commands, clock, recognizer = [], {"now": 100.0}, Recognizer()
    monkeypatch.setattr(listener_module.time, "monotonic", lambda: clock["now"])
    listener = Listener(None, None, commands.append, lambda *a: None, lambda *a: None, None)

    def step(seconds, is_final, text):
        clock["now"] += seconds
        recognizer.step = (is_final, text)
        listener._process_block(recognizer, bytes(200))
        return commands

    return step


def test_command_after_pause_is_not_interrupted(hear):
    assert hear(0, True, "джарвис") == []
    assert hear(0.5, False, "расскажи") == []
    assert hear(CALL_DELAY_SECONDS + 1, False, "расскажи мне") == []
    assert hear(0.5, True, "расскажи мне сказку") == ["расскажи мне сказку"]
    assert len(hear(CALL_DELAY_SECONDS + 1, False, "")) == 1


def test_silence_after_name_gets_answer_once(hear):
    hear(0, True, "джарвис")
    assert hear(CALL_DELAY_SECONDS + 0.1, False, "") == ["джарвис"]
    assert hear(1, False, "") == ["джарвис"]


def test_full_command_is_sent_at_once(hear):
    assert hear(0, True, "джарвис открой блокнот") == ["джарвис открой блокнот"]


# ---------- Быстрые команды и сказки ----------

class Computer:
    def __init__(self):
        self.calls, self.title = [], "Блокнот"

    def open_program(self, name):
        self.calls.append("open_program")
        return self.title

    def open_website(self, address):
        return False

    def close_program(self, name):
        self.calls.append("close_program")
        return True

    def list_recent_files(self):
        return []

    def list_other_recent_files(self):
        return []

    def __getattr__(self, name):
        return lambda *args, **kwargs: self.calls.append(name)


class Brain:
    is_private = True

    def __init__(self, *answers):
        self.answers, self.tools = list(answers), []

    def chat(self, messages, tools):
        self.tools.append({tool["function"]["name"] for tool in tools})
        answer = self.answers.pop(0)
        if isinstance(answer, str):
            return {"role": "assistant", "content": answer}
        name, arguments = answer
        return {"role": "assistant", "content": "", "tool_calls": [{
            "id": "1", "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }]}


@pytest.fixture(scope="module")
def base_model():
    model = IntentModel()
    model.train(TRAINING_PHRASES)
    return model


@pytest.fixture
def make(tmp_path, base_model):
    memory = MemoryStore(tmp_path / "memory.db")
    yield lambda brain: Assistant(
        memory, base_model, Computer(), get_brain=lambda: brain,
        get_time=lambda: datetime(2026, 11, 30, 16, 0),
    )
    memory.close()


def test_simple_opening_does_not_wait_for_ai(make):
    brain = Brain()
    assert make(brain).handle("открой блокнот").phrase == "opening"
    assert brain.tools == []


def test_ai_helps_if_program_is_not_found(make):
    brain = Brain("не нашёл такую программу.")
    jarvis = make(brain)
    jarvis.computer.title = None
    jarvis.handle("открой фотошоп")
    assert len(brain.tools) == 1


@pytest.mark.parametrize("tool, arguments, kind", [
    ("open_program", {"name": "блокнот"}, "opening"), ("set_volume", {"level": 5}, "done"),
])
def test_ai_action_has_exact_recording(make, tool, arguments, kind):
    brain = Brain((tool, arguments), "Готово.")
    request = "будь добр подготовь мой компьютер к работе над большим проектом"
    assert make(brain).handle(request).phrase == kind


def test_story_is_told_and_not_searched(make):
    brain = Brain(("search_web", {"query": "сказка"}), "жил-был робот.")
    jarvis = make(brain)
    reply = jarvis.handle("расскажи мне сказку")
    assert "search_web" not in brain.tools[0] and "search_web" not in jarvis.computer.calls
    assert "жил-был робот" in reply.text and reply.phrase == ""


def test_search_is_allowed_when_asked(make):
    brain = Brain("хорошо.")
    make(brain).handle("найди в интернете сказку и расскажи мне её подробно пожалуйста")
    assert "search_web" in brain.tools[0]


# ---------- Звук клона ----------

def tone(seconds, volume=8000):
    return (np.cos(np.arange(int(RATE * seconds)) / 10) * volume).astype(np.int16)


def silence(seconds):
    return np.zeros(int(RATE * seconds), dtype=np.int16)


def test_knock_after_speech_is_removed():
    sound = np.concatenate([tone(1), silence(0.3), tone(0.05), silence(0.1)])
    result = clean_edges(sound, RATE)
    assert RATE <= len(result) < RATE * 1.3
    assert result[0] == 0 and result[-1] == 0


def test_several_knocks_are_removed():
    knock = [silence(0.3), tone(0.03)]
    sound = np.concatenate([*knock[::-1], tone(1), *knock, *knock, silence(0.1)])
    assert len(clean_edges(sound, RATE)) < RATE * 1.2


def test_short_word_after_small_pause_is_kept():
    sound = np.concatenate([tone(1), silence(0.08), tone(0.2)])
    assert len(clean_edges(sound, RATE)) == len(sound)


@pytest.mark.parametrize("sound", [silence(0), silence(0.5), tone(0.05)])
def test_unusual_sound_does_not_break_cleaning(sound):
    assert clean_edges(sound, RATE).dtype == np.int16


def test_long_first_sentence_starts_sooner():
    text = "Вот что я нашёл по вашему вопросу, сэр, " + "и это очень интересная история " * 4
    parts = split_for_clone(text.strip())
    assert len(parts[0]) <= 80 and parts[0].endswith(",")
    assert " ".join(parts).split() == text.split()


def test_installing_recordings_keeps_chosen_voice(tmp_path):
    (tmp_path / "settings.json").write_text('{"other_voice": "clone"}', encoding="utf-8")
    saved = json.loads(activate(tmp_path).read_text(encoding="utf-8"))
    assert saved == {"voice": "recordings", "other_voice": "clone"}


# ---------- Только подходящие записи ----------

def test_music_and_long_effects_are_not_in_usual_replies():
    usual = {name for kind, names in PHRASE_FILES.items() if kind != "song" for name in names}
    assert not usual & {
        "Джарвис - приветствие.wav", "Поздравляю сэр.wav",
        "Начинаю диагностику системы (второй).wav",
    }
    assert "Джарвис - приветствие.wav" in PHRASE_FILES["song"]


@pytest.mark.parametrize("request_text", [
    "выключи звук", "сделай звук громче", "громкость 30", "следующий трек", "заблокируй компьютер",
])
def test_every_simple_action_has_recording(make, request_text):
    assert make(Brain()).handle(request_text).phrase == "done"


def test_chain_with_note_has_recording(make):
    assert make(None).handle("открой блокнот и сделай звук потише").phrase == "done"


def test_too_long_clone_sound_is_rejected():
    # Сбой модели: на короткую фразу она отвечает долгим шумом.
    assert not is_plausible(tone(15), RATE, "Готово, сэр.", 1.0)
    assert is_plausible(tone(1.5), RATE, "Готово, сэр.", 1.0)
    # Такой темп был у нормального примера: 73 буквы за 11 секунд.
    assert is_plausible(tone(11), RATE, "а" * 73, 1.0)


# ---------- Установка записей при запуске ----------

def test_recordings_are_installed_once(tmp_path, monkeypatch):
    calls = []

    def install(archive, output, **options):
        calls.append(archive)
        output.mkdir(parents=True, exist_ok=True)
        (output / "done_1.wav").write_bytes(b"")
        return {"written": [output / "done_1.wav"], "missing": [], "settings": None}

    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(installer, "find_archive", lambda *args: tmp_path / "pack.rar")
    monkeypatch.setattr(installer, "import_voice_pack", install)
    assert installer.main(["--if-needed"]) == 0
    assert installer.main(["--if-needed"]) == 0
    assert len(calls) == 1
    (tmp_path / "voice_phrases" / "done_1.wav").unlink()
    installer.main(["--if-needed"])
    assert len(calls) == 2


def test_start_without_archive_is_not_an_error(tmp_path, monkeypatch):
    def missing(*args):
        raise FileNotFoundError("нет архива")

    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(installer, "find_archive", missing)
    assert installer.main(["--if-needed"]) == 0


def test_old_recordings_are_kept_in_backup(tmp_path):
    output = tmp_path / "voice_phrases"
    output.mkdir()
    (output / "done_9.wav").write_bytes(b"mine")
    installer.install_recordings({}, output)
    assert (tmp_path / "voice_phrases_old" / "done_9.wav").read_bytes() == b"mine"
