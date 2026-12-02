"""Проверки архива, который получит жюри."""

import zipfile

import pytest

from tools.create_release import INSTRUCTION_NAME, REQUIRED_FILES, create_release


@pytest.fixture
def project(tmp_path):
    for name in REQUIRED_FILES:
        path = tmp_path / "dist" / "jarvis" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("программа", encoding="utf-8")
    for name in (
        "main.py", "app/assistant.py", "app/__pycache__/assistant.pyc",
        "shared_key/gigachat_key.txt", "voice_phrases/done_1.wav", "ключ.txt", "memory.db",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("файл", encoding="utf-8")
    return tmp_path


def test_release_has_program_code_and_instruction(project):
    with zipfile.ZipFile(create_release("Иванов_Иван_15_Десктоп", project)) as archive:
        names = set(archive.namelist())
        assert archive.testzip() is None
        assert archive.read(INSTRUCTION_NAME).decode("utf-8-sig").startswith("Джарвис")
    assert {f"jarvis/{name}" for name in REQUIRED_FILES} <= names
    # В исходном коде нет ключа, записей и личных файлов.
    assert {name for name in names if name.startswith("source/")} == {
        "source/main.py", "source/app/assistant.py",
    }


def test_release_does_not_replace_old_one(project):
    create_release("Архив", project)
    with pytest.raises(FileExistsError):
        create_release("Архив", project)


def test_release_needs_built_program_and_safe_name(project):
    with pytest.raises(ValueError):
        create_release("../Архив", project)
    (project / "dist" / "jarvis" / "script_runner.exe").unlink()
    with pytest.raises(ValueError, match="script_runner.exe"):
        create_release("Архив", project)
