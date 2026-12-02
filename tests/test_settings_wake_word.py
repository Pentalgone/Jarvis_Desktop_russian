"""Слово, на которое откликается помощник, можно заменить своим."""

import pytest

from app.settings import SettingsStore
from app.understanding import text_tools
from app.voice.listener import ListeningSession


@pytest.fixture(autouse=True)
def restore_wake_word():
    yield
    text_tools.set_wake_word(text_tools.DEFAULT_WAKE_WORD)


@pytest.mark.parametrize("word", ["пятница", "ок робот", "alice"])
def test_own_word_is_saved(tmp_path, word):
    settings = SettingsStore(tmp_path)
    settings.update({"wake_word": word})
    assert SettingsStore(tmp_path).get("wake_word") == word


@pytest.mark.parametrize("word", ["", "а", "робот123", "Пятница", "три слова тут", "x" * 21])
def test_wrong_word_is_refused(tmp_path, word):
    with pytest.raises(ValueError):
        SettingsStore(tmp_path).update({"wake_word": word})


def test_listener_answers_to_own_word_in_any_case():
    text_tools.set_wake_word("пятница")
    session = ListeningSession()
    assert session.accept("пятницу открой блокнот", 0) == "пятницу открой блокнот"
    assert text_tools.remove_wake_word("Пятница, открой блокнот") == (True, "открой блокнот")
    # Старое имя больше не срабатывает, а чужие разговоры пропускаются.
    assert session.accept("джарвис открой блокнот", 100) is None


def test_only_word_waits_for_command():
    text_tools.set_wake_word("робот")
    session = ListeningSession()
    assert session.accept("робот", 0) == "робот"
    assert session.is_waiting(1)


class FakeRecognizer:
    """Отдаёт заранее заданную фразу вместо настоящего распознавания."""

    def __init__(self, phrase):
        self.phrase = phrase
        self.was_reset = False

    def AcceptWaveform(self, block):
        return False

    def PartialResult(self):
        return '{"partial": "%s"}' % self.phrase

    def Reset(self):
        self.was_reset = True


def test_name_stops_speech_and_waits_for_command():
    from app.voice.listener import Listener
    stopped = []
    listener = Listener(lambda: None, lambda: True, lambda command: None, lambda *args: None,
                        lambda level: None, lambda text: None, on_interrupt=lambda: stopped.append(1))
    listener._listen_for_name(FakeRecognizer("стоп джарвис"), b"")
    assert stopped == [1] and listener._session.is_waiting(__import__("time").monotonic())
    listener._listen_for_name(FakeRecognizer("сегодня хорошая погода"), b"")
    assert stopped == [1]
