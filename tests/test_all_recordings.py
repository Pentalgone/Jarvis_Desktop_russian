"""Проверки того, что звучат все записи пака. Звук не проигрывается."""

import wave
from datetime import datetime
from pathlib import Path

import pytest

from app.assistant import Assistant
from app.memory.memory_store import MemoryStore
from app.understanding.intent_model import IntentModel
from app.understanding.training_phrases import TRAINING_PHRASES
from app.voice.phrases import PHRASE_KINDS, PhraseLibrary
from tests.test_voice_pack import make_wav
from tools.install_voice_pack import PHRASE_FILES, SONG_FILE, install_recordings

NOW = datetime(2026, 11, 30, 15, 0)


def pack(tmp_path: Path) -> dict[str, Path]:
    names = {name for files in PHRASE_FILES.values() for name in files}
    names |= {"Энергия 13%.wav", "Рассказ про Ивана Ванко.wav", "Что-то новое.wav"}
    source = tmp_path / "pack"
    source.mkdir()
    return {name: make_wav(source / name, seconds=0.01 * number)
            for number, name in enumerate(sorted(names), start=1)}


def frames(path: Path) -> int:
    with wave.open(str(path), "rb") as file:
        return file.getnframes()


def test_every_recording_of_pack_is_installed(tmp_path):
    source = pack(tmp_path)
    written, missing = install_recordings(source, tmp_path / "out")
    assert not missing
    # Длина у каждой записи своя, поэтому по ней видно, какие файлы скопированы.
    assert {frames(path) for path in written} == {frames(path) for path in source.values()}


def test_unmapped_recordings_become_quotes(tmp_path):
    source = pack(tmp_path)
    install_recordings(source, tmp_path / "out")
    quotes = {frames(path) for path in (tmp_path / "out").glob("quote_*.wav")}
    assert frames(source["Энергия 13%.wav"]) in quotes
    assert frames(source["Что-то новое.wav"]) in quotes
    assert frames(source[SONG_FILE]) not in quotes


@pytest.mark.parametrize("kind, seconds", [("song", 190), ("quote", 19)])
def test_long_recording_is_played_whole(tmp_path, kind, seconds):
    make_wav(tmp_path / "source.wav", seconds=seconds, rate=1000)
    source = {SONG_FILE if kind == "song" else "Длинная.wav": tmp_path / "source.wav"}
    install_recordings(source, tmp_path / "out")
    audio, rate = PhraseLibrary(tmp_path / "out").load(kind)
    assert len(audio) == seconds * rate


def test_every_kind_is_described():
    assert set(PHRASE_FILES) | {"quote"} == set(PHRASE_KINDS)


@pytest.fixture(scope="module")
def base_model():
    model = IntentModel()
    model.train(TRAINING_PHRASES)
    return model


class Computer:
    """Ничего не находит, а проверка системы ломается."""

    def get_status(self):
        raise RuntimeError("сломалось")

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


@pytest.fixture
def assistant(tmp_path, base_model):
    memory = MemoryStore(tmp_path / "memory.db")
    yield Assistant(memory, base_model, Computer(), get_brain=lambda: None, get_time=lambda: NOW)
    memory.close()


@pytest.mark.parametrize("request_text", [
    "скажи фразу", "Джарвис, скажи фразу из фильма", "процитируй фильм", "цитата из фильма",
])
def test_quote_can_be_asked(assistant, request_text):
    assert assistant.handle(request_text).phrase == "quote"


@pytest.mark.parametrize("request_text", ["спой песню", "Джарвис, включи приветственную песню"])
def test_song_can_be_asked(assistant, request_text):
    assert assistant.handle(request_text).phrase == "song"


def test_longer_request_is_not_taken_for_quote(assistant):
    assert assistant.handle("скажи фразу на английском языке").phrase != "quote"


def test_missing_program_has_recording(assistant):
    assert assistant.handle("открой фотошоп").phrase == "nothing"


def test_broken_action_has_recording(assistant):
    assert assistant.handle("проверь систему").phrase == "failed"


def test_unknown_correction_has_recording(assistant):
    assistant.handle("открой фотошоп")
    assert assistant.handle("нет, я имел в виду фывапролдж").phrase == "unknown"


def test_question_without_answer_has_recording(assistant):
    assert assistant.handle("почему небо зелёное по вторникам?").phrase == "nothing"
