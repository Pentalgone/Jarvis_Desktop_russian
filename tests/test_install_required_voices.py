"""Проверки установщика двух дополнительных голосов Piper."""

import json

from tools.install_required_voices import VOICES, valid_config


def test_installer_targets_the_two_missing_voice_models():
    assert VOICES["irina"]["model"] == "ru_RU-irina-medium.onnx"
    assert VOICES["ruslan"]["model"] == "ru_RU-ruslan-medium.onnx"
    assert VOICES["irina"]["size"] == VOICES["ruslan"]["size"]


def test_voice_config_validation(tmp_path):
    path = tmp_path / "voice.onnx.json"
    config = {
        "audio": {"sample_rate": 22050},
        "language": {"code": "ru_RU"},
        "dataset": "irina",
    }
    path.write_text(json.dumps(config), encoding="utf-8")
    assert valid_config(path, "irina")
    assert not valid_config(path, "ruslan")


def test_vosk_installer_uses_the_official_small_russian_model():
    from tools.install_vosk_model import SHA256, URL

    assert URL == "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
    assert len(SHA256) == 64
