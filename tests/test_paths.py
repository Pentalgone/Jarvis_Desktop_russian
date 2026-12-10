"""Проверки защиты профиля от незаметного создания пустой базы."""

import pytest

from app.paths import data_folder


def test_first_run_creates_data_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("JARVIS_DATA_DIR", raising=False)
    assert data_folder() == tmp_path / "jarvis"
    assert (tmp_path / "jarvis").is_dir()


def test_existing_settings_without_database_stop_startup(monkeypatch, tmp_path):
    profile = tmp_path / "jarvis"
    profile.mkdir()
    (profile / "settings.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("JARVIS_DATA_DIR", raising=False)
    with pytest.raises(FileNotFoundError, match="База памяти"):
        data_folder()


def test_custom_empty_path_cannot_replace_existing_default_database(monkeypatch, tmp_path):
    default = tmp_path / "jarvis"
    default.mkdir()
    (default / "memory.db").write_bytes(b"existing")
    custom = tmp_path / "other-profile"
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_DATA_DIR", str(custom))
    with pytest.raises(FileNotFoundError, match="уже есть база памяти"):
        data_folder()
