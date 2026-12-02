"""Проверки голоса Fish Audio. Настоящие запросы тесты не отправляют."""

import io
import json
from urllib.error import HTTPError, URLError

import numpy as np
import pytest

from app.settings import SettingsStore
from app.voice import fish_voice
from app.voice.fish_voice import FishError, FishVoice, find_voice_id
from app.voice.speaker import Speaker

VOICE = "0123456789abcdef0123456789abcdef"
KEY = "test-fish-key"


class Response:
    """Отдаёт звук частями неудобного размера, а потом может оборвать связь."""

    def __init__(self, content: bytes, is_broken: bool = False) -> None:
        self._file = io.BytesIO(content)
        self._is_broken = is_broken
        self.is_closed = False

    def read1(self, size: int) -> bytes:
        content = self._file.read(min(size, 1001))
        if not content and self._is_broken:
            raise ConnectionResetError
        return content

    def __enter__(self):
        return self

    def __exit__(self, *details):
        self.is_closed = True


def make_voice(answer, options=(KEY, VOICE)):
    sent = []

    def open_url(request, **details):
        sent.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return FishVoice(lambda: options, open_url), sent


def make_sound(seconds: float) -> np.ndarray:
    return (np.arange(int(seconds * fish_voice.SAMPLE_RATE)) % 3000).astype("<i2")


def test_sound_arrives_in_parts_without_losses():
    sound = make_sound(1.5)
    voice, sent = make_voice(Response(sound.tobytes()))
    parts = list(voice.stream("Привет", 1.2))
    assert len(parts) > 3 and np.array_equal(np.concatenate(parts), sound)
    body = json.loads(sent[0].data)
    assert body["text"] == "Привет" and body["reference_id"] == VOICE
    assert body["prosody"] == {"speed": 1.2} and body["format"] == "pcm"
    # Платная модель без ведома пользователя потратила бы деньги.
    assert sent[0].get_header("Model") == "s2.1-pro-free"
    assert sent[0].full_url.startswith("https://api.fish.audio/")


@pytest.mark.parametrize(("error", "message"), [
    (HTTPError("", 401, "", None, None), "ключ"), (HTTPError("", 402, "", None, None), "баланс"),
    (HTTPError("", 500, "", None, None), "500"), (URLError("нет сети"), "связи"),
])
def test_problem_before_speech_is_explained_and_another_voice_is_used(error, message):
    voice, _ = make_voice(error)
    with pytest.raises(FishError, match=message):
        list(voice.stream("Привет"))
    assert voice.start("Привет") is None


def test_empty_answer_needs_another_voice():
    assert make_voice(Response(b""))[0].start("Привет") is None


def test_lost_connection_keeps_sound_that_already_arrived():
    response = Response(make_sound(1).tobytes(), is_broken=True)
    sounds = make_voice(response)[0].start("Привет")
    assert len(next(sounds)) > 0
    list(sounds)
    assert response.is_closed


def test_stopped_speech_closes_connection():
    response = Response(make_sound(5).tobytes())
    sounds = make_voice(response)[0].start("Привет")
    next(sounds)
    sounds.close()
    assert response.is_closed


@pytest.mark.parametrize("options", [(None, VOICE), (KEY, "")])
def test_nothing_is_sent_without_key_or_voice(options):
    voice, sent = make_voice(Response(b""), options)
    assert not voice.is_ready and voice.start("Привет") is None and sent == []


@pytest.mark.parametrize(("text", "expected"), [
    (f"https://fish.audio/m/{VOICE}", VOICE), (f"https://fish.audio/ru/m/{VOICE}/?a=1", VOICE),
    (VOICE.upper(), VOICE), ("https://fish.audio/", ""), (VOICE + "00", ""),
])
def test_voice_is_found_in_link(text, expected):
    assert find_voice_id(text) == expected


def test_key_is_encrypted_and_hidden_from_window(tmp_path):
    settings = SettingsStore(tmp_path)
    assert settings.get_fish_options() == ([], "")
    settings.save_fish_key(KEY)
    settings.update({"fish_voice": VOICE})
    assert SettingsStore(tmp_path).get_fish_options() == ([KEY], VOICE)
    assert all(KEY.encode() not in path.read_bytes() for path in tmp_path.iterdir())
    values = settings.public_values()
    assert values["has_fish_key"] is True and KEY not in str(values)
    settings.save_fish_key("")
    assert settings.get_fish_options() == ([], VOICE)
    for wrong in ("ключ с пробелом", "gsk_example"):
        with pytest.raises(ValueError):
            settings.save_fish_key(wrong)


def make_speaker(fish):
    speaker = Speaker.__new__(Speaker)
    speaker._fish = fish
    speaker._get_voice = lambda: ("fish", "fast")
    speaker._get_other_voice = lambda: "jarvis_radio"
    speaker._synthesize = lambda text, voice, speed: (f"piper: {text}", voice.id)
    return speaker


def test_speaker_uses_stream_and_falls_back_to_piper():
    voice, _ = make_voice(Response(make_sound(1).tobytes()))
    sound, rate = next(make_speaker(voice)._prepare_sounds("Привет", ""))
    assert rate == fish_voice.SAMPLE_RATE and len(next(sound)) > 0
    for fish in (None, make_voice(URLError("нет сети"))[0]):
        assert next(make_speaker(fish)._prepare_sounds("Привет", "")) == (
            "piper: Привет", "jarvis_radio")


def test_preview_does_not_change_settings():
    speaker = make_speaker(None)
    assert next(speaker._prepare_sounds("Привет", "greeting", "irina")) == (
        "piper: Привет", "irina")
    assert speaker._get_voice() == ("fish", "fast")


# ---------- Встроенные ключи, которые сменяют друг друга ----------

def test_next_key_is_taken_when_one_is_broken_or_busy():
    answers = [HTTPError("", 402, "", None, None), HTTPError("", 429, "", None, None),
               Response(make_sound(0.5).tobytes())]
    used = []

    def open_url(request, **details):
        used.append(request.get_header("Authorization"))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    voice = FishVoice(lambda: (["first-key-0000000", "second-key-000000", "third-key-0000000"],
                               VOICE), open_url)
    assert list(voice.stream("Привет"))
    assert used == ["Bearer first-key-0000000", "Bearer second-key-000000",
                    "Bearer third-key-0000000"]
    # Ключ без денег больше не берётся, а занятый остаётся в очереди.
    assert voice._list_keys()[0] == ["second-key-000000", "third-key-0000000"]


def test_when_all_keys_are_broken_another_voice_is_used():
    voice = FishVoice(lambda: (["first-key-0000000", "second-key-000000"], VOICE),
                      lambda request, **details: (_ for _ in ()).throw(
                          HTTPError("", 401, "", None, None)))
    assert voice.start("Привет") is None
    assert not voice.is_ready


def test_built_in_keys_and_voice_are_read_from_files(tmp_path):
    from app.shared_key import load_fish_keys, load_fish_voice
    folder = tmp_path / "shared_key"
    folder.mkdir()
    (folder / "fish_keys.txt").write_text(
        "# пояснение\nfirst-key-0000000\n\n first-key-0000000 \nкороткий\nsecond-key-000000\n",
        encoding="utf-8")
    (folder / "fish_voice.txt").write_text(f"# голос\nhttps://fish.audio/m/{VOICE}\n", encoding="utf-8")
    assert load_fish_keys(tmp_path) == ["first-key-0000000", "second-key-000000"]
    assert load_fish_voice(tmp_path) == VOICE
    assert load_fish_keys(tmp_path / "нет") == [] and load_fish_voice(tmp_path / "нет") == ""


def test_own_key_goes_first_and_built_in_voice_is_used_by_default(tmp_path):
    settings = SettingsStore(tmp_path, fish_keys=("built-in-key-00000",), fish_voice=VOICE)
    assert settings.get_fish_options() == (["built-in-key-00000"], VOICE)
    assert settings.public_values()["fish_ready"] is True
    settings.save_fish_key("own-fish-key-00000")
    assert settings.get_fish_options()[0] == ["own-fish-key-00000", "built-in-key-00000"]
