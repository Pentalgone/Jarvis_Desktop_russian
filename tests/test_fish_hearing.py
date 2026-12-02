"""Точное распознавание команды через Fish Audio. Настоящие запросы тесты не отправляют."""

import io
import json
import threading
from urllib.error import HTTPError, URLError

from app.voice.fish_hearing import FishHearing, make_wav
from app.voice.listener import Listener

SECOND = b"\x00\x00" * 16000


def make_hearing(answers, enabled=True):
    sent = []

    def open_url(request, **details):
        sent.append(request)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps(answer).encode())

    return FishHearing(lambda: ["key-one-000000000", "key-two-000000000"], lambda: enabled, open_url), sent


def test_command_text_comes_from_service():
    hearing, sent = make_hearing([{"text": "Джарвис, сделай презентацию про вулканы."}])
    assert hearing.refine(SECOND, "джарвис сделай презентацию прогулка") == "Джарвис, сделай презентацию про вулканы."
    request = sent[0]
    assert request.full_url == "https://api.fish.audio/v1/asr"
    assert request.get_header("Model") == "transcribe-1-pro"
    assert b'name="language"\r\n\r\nru' in request.data and b"RIFF" in request.data


def test_offline_text_stays_when_service_fails_or_is_off():
    hearing, _ = make_hearing([URLError("нет сети")])
    assert hearing.refine(SECOND, "офлайн") == "офлайн"
    hearing, sent = make_hearing([], enabled=False)
    assert hearing.refine(SECOND, "офлайн") == "офлайн" and sent == []
    # Слишком короткий звук не отправляется.
    hearing, sent = make_hearing([])
    assert hearing.refine(b"\x00\x00" * 100, "офлайн") == "офлайн" and sent == []


def test_broken_key_is_skipped_next_time():
    hearing, sent = make_hearing([HTTPError("", 402, "", None, None), {"text": "открой блокнот"},
                                  {"text": "который час"}])
    assert hearing.refine(SECOND, "") == "открой блокнот"
    assert hearing.refine(SECOND, "") == "который час"
    keys = [request.get_header("Authorization") for request in sent]
    assert keys == ["Bearer key-one-000000000", "Bearer key-two-000000000", "Bearer key-two-000000000"]


def test_wav_has_header():
    assert make_wav(SECOND)[:4] == b"RIFF"


class FinalRecognizer:
    def AcceptWaveform(self, block):
        return True

    def Result(self):
        return '{"text": "джарвис сделай презентацию прогулка"}'


def test_listener_sends_refined_command():
    done = threading.Event()
    commands = []

    def on_command(text):
        commands.append(text)
        done.set()

    listener = Listener(lambda: None, lambda: False, on_command, lambda *args: None,
                        lambda level: None, lambda text: None,
                        refine=lambda sound, text: f"точно: {len(sound)} байт")
    listener._process_block(FinalRecognizer(), b"\x01\x00" * 800)
    assert done.wait(2) and commands == ["точно: 1600 байт"]
