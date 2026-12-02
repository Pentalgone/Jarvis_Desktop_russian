"""Проверки установки голоса Джарвиса из звукового пака."""

import json
import wave
from pathlib import Path

import numpy as np

from app.voice.phrases import PHRASE_KINDS
from tools.install_voice_pack import (
    MAX_RECORDING_SECONDS, PHRASE_FILES, activate, install_recordings, write_recording,
)


def make_wav(path: Path, seconds: float = 1.0, rate: int = 8000) -> Path:
    samples = (np.sin(np.arange(int(rate * seconds)) / 10) * 1000).astype(np.int16)
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(samples.tobytes())
    return path


def test_every_phrase_kind_has_a_jarvis_reply():
    # Группа quote собирается из всех остальных записей пака.
    assert set(PHRASE_FILES) | {"quote"} == set(PHRASE_KINDS)


def test_long_recording_is_shortened_and_kept_16_bit(tmp_path):
    source = make_wav(tmp_path / "long.wav", seconds=MAX_RECORDING_SECONDS + 5, rate=1000)
    target = tmp_path / "short.wav"
    write_recording(source, target)
    with wave.open(str(target), "rb") as file:
        assert file.getsampwidth() == 2
        assert file.getnframes() == 1000 * MAX_RECORDING_SECONDS


def test_installer_maps_clips_and_removes_old_ones(tmp_path):
    source = tmp_path / "pack"
    source.mkdir()
    make_wav(source / "Да сэр.wav")
    make_wav(source / "Доброе утро.wav")
    output = tmp_path / "voice_phrases"
    output.mkdir()
    make_wav(output / "called_9.wav")

    written, missing = install_recordings(
        {"Да сэр.wav": source / "Да сэр.wav", "Доброе утро.wav": source / "Доброе утро.wav"},
        output,
    )

    assert (output / "called_1.wav").is_file()
    assert (output / "morning_1.wav").is_file()
    # «Да сэр» подходит и для обращения, и для отмены, и для начала работы.
    assert (output / "accepted_1.wav").is_file()
    assert not (output / "called_9.wav").exists()
    assert (output / "working_2.wav").is_file()
    assert len(written) == 4
    assert "Загружаю сэр.wav" in missing


def test_activation_keeps_other_settings(tmp_path):
    (tmp_path / "settings.json").write_text(
        json.dumps({"microphone_enabled": True, "voice": "dmitri"}), encoding="utf-8"
    )
    path = activate(tmp_path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved == {"microphone_enabled": True, "voice": "recordings", "other_voice": "jarvis_radio"}
