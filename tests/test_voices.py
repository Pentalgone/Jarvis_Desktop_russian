"""Проверки выбора голоса и эффекта. Звук не проигрывается."""

import numpy as np
import pytest

from app.paths import app_folder
from app.settings import SettingsStore
from app.voice.voices import DEFAULT_VOICE, VOICES, add_room_effect

RATE = 22050


def test_every_voice_has_model_file():
    available = [
        (app_folder() / voice.model_path).is_file()
        and (app_folder() / f"{voice.model_path}.json").is_file()
        for voice in VOICES.values()
    ]
    if not any(available):
        pytest.skip("Голосовые модели поставляются отдельно от исходного кода.")
    assert all(available)


def test_jarvis_style_is_default_voice():
    assert DEFAULT_VOICE == "jarvis_radio"
    assert VOICES[DEFAULT_VOICE].has_room_effect


def test_denis_voice_is_removed():
    assert not any("denis" in voice.model_path for voice in VOICES.values())


def test_effect_keeps_speech_and_adds_short_tail():
    speech = (np.sin(np.arange(RATE) / 20) * 12000).astype(np.int16)
    result = add_room_effect(speech, RATE)
    assert result.dtype == np.int16
    assert len(speech) < len(result) < len(speech) + RATE // 2
    similarity = np.corrcoef(speech, result[:len(speech)])[0, 1]
    assert similarity > 0.8


def test_effect_does_not_distort_loud_speech():
    loud = np.full(RATE, 32767, dtype=np.int16)
    loud[::2] = -32768
    result = add_room_effect(loud, RATE).astype(np.int32)
    assert np.abs(result).max() <= 32767
    # При переполнении соседние отсчёты внезапно сменили бы знак.
    assert np.array_equal(np.sign(result[200:400:2]), np.full(100, -1))


def test_effect_accepts_empty_audio():
    assert len(add_room_effect(np.array([], dtype=np.int16), RATE)) == 0


def test_voice_choice_is_saved(tmp_path):
    SettingsStore(tmp_path).update({"voice": "ruslan", "voice_speed": "fast"})
    restored = SettingsStore(tmp_path)
    assert (restored.get("voice"), restored.get("voice_speed")) == ("ruslan", "fast")


@pytest.mark.parametrize("change", [{"voice": "unknown"}, {"voice_speed": "very fast"}])
def test_unknown_voice_or_speed_is_rejected(tmp_path, change):
    with pytest.raises(ValueError):
        SettingsStore(tmp_path).update(change)


def test_removed_voice_in_old_settings_is_replaced(tmp_path):
    (tmp_path / "settings.json").write_text('{"voice": "removed"}', encoding="utf-8")
    assert SettingsStore(tmp_path).get("voice") == DEFAULT_VOICE
