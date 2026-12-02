"""Копирование речевых моделей в папку, путь к которой записан латиницей.

Piper и Vosk написаны на C++ и не открывают файлы, если в пути есть
русские буквы. Поэтому при первом запуске нужные файлы копируются.
"""

import shutil
from pathlib import Path


def is_latin_path(path: Path) -> bool:
    """Проверяет, что в пути нет русских и других нелатинских букв."""
    return str(path).isascii()


def copy_to_latin_path(source: Path, possible_folders: list[Path]) -> Path:
    """Возвращает папку с моделью, которую смогут открыть Piper и Vosk."""
    if is_latin_path(source):
        return source

    parent = next((folder for folder in possible_folders if is_latin_path(folder)), None)
    if parent is None:
        raise OSError("Нет папки с латинским путём для речевых моделей")

    # Название исходной папки тоже может быть русским, тогда берём запасное.
    target = parent / (source.name if source.name.isascii() else "speech_model")
    for source_file in source.rglob("*"):
        if not source_file.is_file():
            continue
        target_file = target / source_file.relative_to(source)
        size = source_file.stat().st_size
        if target_file.exists() and target_file.stat().st_size == size:
            continue
        target_file.parent.mkdir(parents=True, exist_ok=True)
        # Файл получает своё имя только после полного копирования. Если копирование
        # прервётся, при следующем запуске оно продолжится.
        temporary_file = target_file.with_name(target_file.name + ".part")
        shutil.copyfile(source_file, temporary_file)
        temporary_file.replace(target_file)
    return target
