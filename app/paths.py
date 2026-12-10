"""Расположение файлов приложения и личных данных."""

import os
import sys
from pathlib import Path


def app_folder() -> Path:
    """Папка с файлами программы: отдельная для exe и для запуска из кода."""
    bundled_folder = getattr(sys, "_MEIPASS", None)
    return Path(bundled_folder) if bundled_folder else Path(__file__).resolve().parent.parent


def data_folder() -> Path:
    """Папка с памятью и настройками. JARVIS_DATA_DIR позволяет её поменять."""
    custom_folder = os.environ.get("JARVIS_DATA_DIR")
    default_folder = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "jarvis"
    folder = Path(custom_folder) if custom_folder else default_folder

    # Не позволяем SQLite незаметно создать новую пустую память при смене пути
    # или исчезновении базы из уже настроенного профиля.
    database = folder / "memory.db"
    settings = folder / "settings.json"
    if not database.exists():
        if settings.exists():
            raise FileNotFoundError(
                f"База памяти JARVIS не найдена в {folder}. "
                "Запуск остановлен, чтобы не создать пустую базу поверх прежнего профиля."
            )
        if custom_folder and (default_folder / "memory.db").exists():
            raise FileNotFoundError(
                f"В профиле уже есть база памяти: {default_folder / 'memory.db'}. "
                "Указанный JARVIS_DATA_DIR не содержит базу; запуск остановлен."
            )
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def documents_folder() -> Path:
    """Папка для созданных презентаций, документов и снимков экрана."""
    custom_folder = os.environ.get("JARVIS_DOCUMENTS_DIR")
    if custom_folder:
        return Path(custom_folder)
    from win32com.shell import shell, shellcon

    # Windows знает настоящее место «Документов», даже если их перенесли в OneDrive.
    documents = shell.SHGetFolderPath(0, shellcon.CSIDL_PERSONAL, None, 0)
    return Path(documents) / "jarvis"


def latin_model_folders() -> list[Path]:
    """Папки, куда можно скопировать речевые модели."""
    return [
        data_folder() / "models",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "jarvis" / "models",
    ]


def system_program(name: str) -> str:
    """Возвращает полный путь к программе Windows.

    Так она найдётся и при изменённом PATH, а чужая программа
    с таким же названием вместо неё не запустится.
    """
    windows_folder = Path(os.environ.get("SYSTEMROOT", "C:/Windows"))
    return str(windows_folder / "System32" / name)
