"""Проверки общего ключа GigaChat и ожидания, когда сервис занят."""

import base64
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from app.brain import gigachat
from app.brain.gigachat import GigaChatClient
from app.settings import SettingsStore
from app.shared_key import SHARED_KEY_FILE, load_shared_key
from app.voice.phrases import PhraseLibrary
from app.voice.voices import VOICES
from tools.prepare_shared_key import prepare_shared_key

PROJECT_FOLDER = Path(__file__).resolve().parent.parent


def make_key() -> str:
    """Создаёт случайный ключ правильного строения. Настоящий ключ тестам не нужен."""
    return base64.b64encode(f"{uuid.uuid4()}:{uuid.uuid4()}".encode()).decode()


def test_assistant_works_with_shared_key_right_after_install(tmp_path):
    shared = make_key()
    settings = SettingsStore(tmp_path, shared)
    providers = settings.list_providers()
    assert [(provider.id, key) for provider, key in providers] == [("gigachat", shared)]
    values = settings.public_values()
    assert "ключ уже встроен" in values["brain_status"]
    # Самого ключа в окне нет, и кнопки «Удалить ключ» для него тоже нет.
    assert shared not in str(values) and values["api_keys"]["gigachat"] is False


def test_own_key_replaces_shared_one(tmp_path):
    shared, own = make_key(), make_key()
    settings = SettingsStore(tmp_path, shared)
    settings.save_api_key("gigachat", own)
    assert settings.load_api_key("gigachat") == own
    settings.save_api_key("gigachat", "")
    assert settings.load_api_key("gigachat") == shared
    assert settings.load_api_key("deepseek") is None


def test_key_file_is_prepared_and_loaded(tmp_path):
    key = make_key()
    source = tmp_path / "key.txt"
    source.write_text(f"Мой ключ:\n{key}\n", encoding="utf-8")
    assert prepare_shared_key(source, tmp_path) == tmp_path / SHARED_KEY_FILE
    assert load_shared_key(tmp_path) == key


@pytest.mark.parametrize("content", ["", "не ключ", "sk-something"])
def test_missing_or_broken_shared_key_is_ignored(tmp_path, content):
    assert load_shared_key(tmp_path) is None
    path = tmp_path / SHARED_KEY_FILE
    path.parent.mkdir()
    path.write_text(content, encoding="utf-8")
    assert load_shared_key(tmp_path) is None


def make_client(monkeypatch) -> tuple[GigaChatClient, list[float]]:
    pauses: list[float] = []
    monkeypatch.setattr(gigachat.time, "sleep", pauses.append)
    client = GigaChatClient(make_key(), ("model",))
    monkeypatch.setattr(client, "_get_token", lambda: "token")
    return client, pauses


def test_busy_gigachat_is_asked_again(monkeypatch):
    client, pauses = make_client(monkeypatch)
    statuses = [429, 429, 200]
    assert client._with_token(lambda token: (statuses.pop(0), "ответ")) == (200, "ответ")
    assert len(pauses) == 2 and pauses[0] < pauses[1]


def test_waiting_for_busy_gigachat_ends(monkeypatch):
    client, pauses = make_client(monkeypatch)
    assert client._with_token(lambda token: (429, None)) == (429, None)
    assert len(pauses) == len(gigachat.BUSY_PAUSES_SECONDS)


def test_tokenrouter_is_absent_in_finished_program():
    code = (
        "import sys; sys.frozen = True; from app.brain.cloud_brain import PROVIDERS; "
        "print('tokenrouter' in PROVIDERS, 'gigachat' in PROVIDERS)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=PROJECT_FOLDER, capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(PROJECT_FOLDER)}, check=True,
    )
    assert result.stdout.split() == ["False", "True"]


def test_bundled_recordings_are_used_until_user_adds_own(tmp_path):
    own, bundled = tmp_path / "own", tmp_path / "bundled"
    own.mkdir()
    bundled.mkdir()
    (bundled / "done_1.wav").touch()
    library = PhraseLibrary(own, bundled)
    assert library.choose("done") == bundled / "done_1.wav"
    (own / "thanks_1.wav").touch()
    # Голоса из двух наборов в одном разговоре не смешиваются.
    assert library.choose("done") is None


def test_recordings_are_on_after_install_but_choice_is_kept(tmp_path):
    settings = SettingsStore(tmp_path, has_recordings=True)
    assert settings.get("voice") == "recordings"
    settings.update({"voice": "dmitri"})
    assert SettingsStore(tmp_path, has_recordings=True).get("voice") == "dmitri"
    assert SettingsStore(tmp_path / "other").get("voice") == "jarvis_radio"


def test_build_contains_every_voice_from_settings():
    spec = (PROJECT_FOLDER / "jarvis.spec").read_text(encoding="utf-8")
    folders = {Path(voice.model_path).parent.name for voice in VOICES.values()}
    assert all(f'"{folder}"' in spec for folder in folders)
    assert '"av"' not in spec
    assert "shared_key/gigachat_key.txt" not in spec
    assert '("shared_key", "shared_key")' not in spec
