"""Проверки безопасного доступа к явно указанным путям Windows."""

import tempfile
from pathlib import Path

import pytest

from app.actions.files import FileManager, FileProblem


def test_explicit_absolute_project_path_is_accessible(tmp_path):
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
        project = Path(temporary) / "AI-Office"
        project.mkdir()
        source = project / "README.md"
        source.write_text("проект доступен", encoding="utf-8")
        manager = FileManager([], tmp_path / "Jarvis")
        assert manager.read(str(source)) == "проект доступен"


def test_explicit_absolute_system_path_remains_blocked(tmp_path):
    manager = FileManager([], tmp_path / "Jarvis")
    with pytest.raises(FileProblem):
        manager.check("C:/Windows/win.ini")
