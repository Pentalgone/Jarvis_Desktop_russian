"""Проверки клона голоса. Вместо настоящей модели работает маленькая подделка."""

import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from app.settings import SettingsStore
from app.voice.clone_voice import CHUNK_LIMIT, CloneVoice, split_for_clone
from app.voice.phrases import PhraseLibrary
from app.voice.speaker import Speaker, prepare_ahead
from tests.test_voice_pack import make_wav

# Подделка отвечает так же, как настоящий процесс: по строке JSON на запрос.
FAKE_WORKER = """
import base64, json, sys
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    request = json.loads(line)
    if request["text"] == "упади":
        sys.exit(1)
    if request["text"] == "ошибка":
        print(json.dumps({"error": "boom"}), flush=True)
        continue
    audio = bytes(2 * len(request["text"]))
    print(json.dumps({"rate": 24000, "audio": base64.b64encode(audio).decode()}), flush=True)
"""


def make_clone(tmp_path, script: str = FAKE_WORKER) -> CloneVoice:
    (tmp_path / "model").mkdir()
    (tmp_path / "model" / "model.pth").write_bytes(b"")
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "one.wav").write_bytes(b"")
    worker = tmp_path / "worker.py"
    worker.write_text(textwrap.dedent(script), encoding="utf-8")
    return CloneVoice(tmp_path, worker, python=sys.executable)


@pytest.fixture
def clone(tmp_path):
    voice = make_clone(tmp_path)
    yield voice
    voice.stop()


def test_short_text_is_one_part():
    assert split_for_clone("Добрый вечер, сэр.") == ["Добрый вечер, сэр."]


def test_long_text_is_split_without_losing_words():
    text = "Первое предложение довольно длинное. " * 12 + "слово " * 60
    parts = split_for_clone(text)
    assert len(parts) > 1
    assert all(0 < len(part) <= CHUNK_LIMIT for part in parts)
    assert " ".join(parts).split() == text.split()


def test_endless_word_is_cut():
    parts = split_for_clone("а" * (CHUNK_LIMIT * 2 + 5))
    assert [len(part) for part in parts] == [CHUNK_LIMIT, CHUNK_LIMIT, 5]


@pytest.mark.parametrize("text", ["", "   ", "...", "— !"])
def test_text_without_words_gives_nothing(text):
    assert split_for_clone(text) == []


def test_missing_installation_is_noticed(tmp_path):
    clone = CloneVoice(tmp_path, tmp_path / "worker.py")
    assert not clone.is_installed
    assert clone.synthesize("привет", 1.0) is None


def test_synthesis_returns_sound(clone):
    clone.start()
    assert clone.wait_until_ready(20)
    audio, rate = clone.synthesize("привет", 1.0)
    assert rate == 24000 and audio.dtype == np.int16 and len(audio) == 6


SLOW_WORKER = "import time\ntime.sleep(1.5)\n" + FAKE_WORKER


def test_first_phrase_waits_for_loading_model(tmp_path):
    # Подмена голоса на Piper выглядела бы так, будто клон звучит чужим голосом.
    clone = make_clone(tmp_path, SLOW_WORKER)
    try:
        assert clone.synthesize("привет", 1.0) is not None
    finally:
        clone.stop()


def test_stop_ends_waiting_for_model(tmp_path):
    clone = make_clone(tmp_path, "import time\ntime.sleep(60)\n")
    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(clone.synthesize, "привет", 1.0)
        time.sleep(0.5)
        clone.stop()
        assert waiting.result(timeout=5) is None


def test_broken_loading_does_not_make_phrase_wait(tmp_path):
    clone = make_clone(tmp_path, "raise SystemExit(1)\n")
    started = time.monotonic()
    assert clone.synthesize("привет", 1.0) is None
    assert time.monotonic() - started < 20


def test_one_failed_phrase_keeps_process(clone):
    clone.start()
    assert clone.wait_until_ready(20)
    assert clone.synthesize("ошибка", 1.0) is None
    assert clone.synthesize("привет", 1.0) is not None


def test_crashed_process_is_not_restarted_forever(clone):
    clone.start()
    assert clone.wait_until_ready(20)
    assert clone.synthesize("упади", 1.0) is None
    clone.start()
    assert not clone.wait_until_ready(0.5)
    # Повторный выбор голоса даёт новую попытку.
    clone.stop()
    clone.start()
    assert clone.wait_until_ready(20)


class FakeClone:
    def __init__(self, results):
        self.results, self.requests, self.stopped = list(results), [], False

    def synthesize(self, text, speed, cancelled):
        self.requests.append((text, speed))
        return self.results.pop(0)

    def stop(self):
        self.stopped = True


def make_speaker(tmp_path, voice, other, clone) -> Speaker:
    speaker = Speaker.__new__(Speaker)
    speaker._get_voice = lambda: (voice, "normal")
    speaker._get_other_voice = lambda: other
    speaker._recordings = PhraseLibrary(tmp_path)
    speaker._clone = clone
    speaker._synthesize = lambda text, voice, speed: (np.ones(5, dtype=np.int16), text)
    return speaker


def sound(rate):
    return np.ones(3, dtype=np.int16), rate


@pytest.mark.parametrize("voice, other", [("clone", "none"), ("recordings", "clone")])
def test_speaker_uses_clone(tmp_path, voice, other):
    clone = FakeClone([sound(24000)])
    speaker = make_speaker(tmp_path, voice, other, clone)
    assert [rate for _, rate in speaker._prepare_sounds("Добрый вечер", "")] == [24000]
    assert clone.requests == [("Добрый вечер", 1.0)]


def test_piper_replaces_unready_clone(tmp_path):
    speaker = make_speaker(tmp_path, "clone", "none", FakeClone([None]))
    assert [text for _, text in speaker._prepare_sounds("Добрый вечер", "")] == ["Добрый вечер"]


def test_piper_finishes_phrase_if_clone_fails_midway(tmp_path):
    first, second = "Раз " * 40 + "конец.", "Два " * 40 + "конец."
    speaker = make_speaker(tmp_path, "clone", "none", FakeClone([sound(24000), None]))
    results = list(speaker._prepare_sounds(f"{first} {second}", ""))
    assert [rate for _, rate in results] == [24000, second]


def test_piper_is_used_when_clone_is_absent(tmp_path):
    speaker = make_speaker(tmp_path, "clone", "none", None)
    assert [text for _, text in speaker._prepare_sounds("Да", "")] == ["Да"]


def test_other_voice_frees_graphics_card(tmp_path):
    clone = FakeClone([])
    list(make_speaker(tmp_path, "dmitri", "none", clone)._prepare_sounds("Да", ""))
    assert clone.stopped


def test_next_part_is_prepared_while_current_one_plays():
    second_started = threading.Event()

    def parts():
        yield 1
        second_started.set()
        yield 2

    ready = prepare_ahead(parts())
    assert next(ready) == 1
    # Вторую часть никто ещё не просил, но она уже готовится.
    assert second_started.wait(5)
    assert list(ready) == [2]


def test_preparing_ahead_keeps_errors():
    def parts():
        yield 1
        raise ValueError("сбой")

    ready = prepare_ahead(parts())
    assert next(ready) == 1
    with pytest.raises(ValueError):
        next(ready)


def test_parallel_requests_get_their_own_answers(clone):
    clone.start()
    assert clone.wait_until_ready(20)
    texts = ["а" * size for size in range(1, 21)]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda text: clone.synthesize(text, 1.0), texts))
    assert [len(audio) for audio, _ in results] == list(range(1, 21))


@pytest.mark.parametrize("name", ["voice", "other_voice"])
def test_clone_choice_is_saved(tmp_path, name):
    SettingsStore(tmp_path).update({name: "clone"})
    assert SettingsStore(tmp_path).get(name) == "clone"


def test_cancel_ends_waiting_but_keeps_loading(tmp_path):
    clone = make_clone(tmp_path, SLOW_WORKER)
    try:
        assert clone.synthesize("привет", 1.0, cancelled=lambda: True) is None
        # Модель продолжает загружаться и пригодится для следующей фразы.
        assert clone.wait_until_ready(20)
    finally:
        clone.stop()


class SlowClone:
    """Клон, который долго готовит фразу, пока её не отменят."""

    is_installed = True

    def __init__(self):
        self.asked, self.answered = threading.Event(), threading.Event()

    def start(self):
        pass

    def stop(self):
        pass

    def synthesize(self, text, speed, cancelled):
        self.asked.set()
        deadline = time.monotonic() + 10
        while not cancelled() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.answered.set()
        return None


def start_speaker(tmp_path, clone, monkeypatch) -> tuple[Speaker, list]:
    played = []
    monkeypatch.setattr(Speaker, "_play", lambda self, audio, rate: played.append(rate))
    monkeypatch.setattr(Speaker, "_load_model", lambda self, voice: None)
    make_wav(tmp_path / "done_1.wav")
    speaker = Speaker(
        tmp_path, lambda: ("recordings", "normal"), lambda: "clone", PhraseLibrary(tmp_path),
        lambda: tmp_path, on_start=lambda levels: None, on_end=lambda: None, clone=clone,
    )
    return speaker, played


def test_microphone_works_while_clone_prepares(tmp_path, monkeypatch):
    clone = SlowClone()
    speaker, _ = start_speaker(tmp_path, clone, monkeypatch)
    speaker.say("долгий ответ")
    assert clone.asked.wait(5)
    # Джарвис ещё молчит, поэтому микрофон не должен его «пережидать».
    assert not speaker.is_speaking
    speaker.stop()


def test_new_phrase_interrupts_waiting_for_clone(tmp_path, monkeypatch):
    clone = SlowClone()
    speaker, played = start_speaker(tmp_path, clone, monkeypatch)
    speaker.say("долгий ответ")
    assert clone.asked.wait(5)
    speaker.say("готово", "done")
    assert clone.answered.wait(3)
    deadline = time.monotonic() + 3
    while not played and time.monotonic() < deadline:
        time.sleep(0.05)
    # Звучит только новая запись, а брошенный ответ запасной голос не читает.
    assert played == [8000]
