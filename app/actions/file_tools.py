"""Архивы, перевод файлов в другие форматы и порядок в папках.

Модуль получает уже проверенные пути. Исходные файлы он не меняет и не удаляет.
При сортировке файлы только перемещаются, и это можно отменить.
"""

import hashlib
import os
import re
import shutil
import zipfile
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError

from app.actions.files import FileProblem
from app.actions.pictures import PictureProblem, open_picture

MAX_ARCHIVE_FILES = 2000
MAX_ARCHIVE_BYTES = 1024 ** 3
COPY_BLOCK = 1024 * 1024
MAX_PDF_FILES = 30
MAX_PDF_PAGES = 1000
MAX_COMPARED_FILES = 20_000
MAX_DUPLICATE_GROUPS = 20

PICTURE_FORMATS = {"png": "PNG", "jpg": "JPEG", "webp": "WEBP", "pdf": "PDF"}
PICTURE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
WORD_TYPES = {".docx", ".odt", ".rtf"}
POWERPOINT_TYPES = {".pptx", ".odp"}
EXCEL_TYPES = {".xlsx", ".ods"}
# Константы Office из документации Microsoft.
WORD_PDF, POWERPOINT_PDF, EXCEL_PDF = 17, 32, 0
MACROS_DISABLED = 3

SORT_GROUPS = {
    "картинки": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".svg"},
    "видео": {".mp4", ".mkv", ".avi", ".mov", ".webm"},
    "музыка": {".mp3", ".wav", ".flac", ".ogg", ".m4a"},
    "документы": {
        ".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".xls", ".xlsx", ".csv",
        ".ods", ".ppt", ".pptx", ".odp",
    },
    "архивы": {".zip", ".rar", ".7z", ".tar", ".gz"},
}


def clean_name(title: str) -> str:
    """Оставляет в названии только то, что разрешено в имени файла Windows."""
    name = re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", "", title)).strip()[:50].strip()
    is_reserved = re.fullmatch(r"(?:con|prn|aux|nul|(?:com|lpt)\d)", name, re.IGNORECASE)
    return "Файл Джарвиса" if not name or is_reserved else name


def free_path(path: Path) -> Path:
    """Подбирает свободное имя, чтобы не заменить старый файл."""
    result, number = path, 2
    while result.exists():
        result = path.with_name(f"{path.stem} {number}{path.suffix}")
        number += 1
    return result


# ---------- Архивы ----------

def create_archive(sources: list[Path], target: Path) -> Path:
    """Собирает файлы и папки в новый ZIP."""
    files: list[tuple[Path, str]] = []
    for source in sources:
        found = [source] if source.is_file() else source.rglob("*")
        for path in found:
            # Ссылка могла бы добавить в архив файл из закрытой папки.
            if path.is_file() and not path.is_symlink() \
                    and path.resolve().is_relative_to(source.resolve()):
                files.append((path, str(path.relative_to(source.parent))))
            if len(files) > MAX_ARCHIVE_FILES:
                raise FileProblem("для одного архива здесь слишком много файлов")
    if not files:
        raise FileProblem("архивировать нечего")
    if sum(path.stat().st_size for path, _ in files) > MAX_ARCHIVE_BYTES:
        raise FileProblem("файлы занимают больше 1 ГБ")
    target = free_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as archive:
        for path, name in files:
            archive.write(path, name)
    return target


def extract_archive(source: Path, folder: Path) -> Path:
    """Распаковывает ZIP в новую папку и проверяет каждый путь внутри архива."""
    target = free_path(folder / source.stem)
    try:
        with zipfile.ZipFile(source) as archive:
            items = [item for item in archive.infolist() if not item.is_dir()]
            if len(items) > MAX_ARCHIVE_FILES:
                raise FileProblem("в архиве слишком много файлов")
            target.mkdir(parents=True)
            root = target.resolve()
            remaining = MAX_ARCHIVE_BYTES
            for item in items:
                path = (root / item.filename).resolve()
                # В архиве бывают пути вроде «..\\..\\файл», которые ведут в чужую папку.
                # Двоеточие записало бы данные в скрытую часть другого файла.
                if not path.is_relative_to(root) or ":" in item.filename or path.exists():
                    raise FileProblem("в архиве есть опасный путь")
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as packed, path.open("xb") as unpacked:
                    # Размер в описании архива можно подделать, поэтому считаем настоящие байты.
                    while block := packed.read(COPY_BLOCK):
                        remaining -= len(block)
                        if remaining < 0:
                            raise FileProblem("после распаковки файлы займут больше 1 ГБ")
                        unpacked.write(block)
    except FileProblem:
        shutil.rmtree(target, ignore_errors=True)
        raise
    except (OSError, RuntimeError, NotImplementedError, ValueError, zipfile.BadZipFile) as error:
        shutil.rmtree(target, ignore_errors=True)
        raise FileProblem("архив повреждён, защищён паролем или это не ZIP") from error
    return target


# ---------- Другой формат ----------

def _office_to_pdf(source: Path, target: Path) -> None:
    """Открывает документ только для чтения и без макросов, затем сохраняет PDF."""
    import pythoncom
    from win32com.client import dynamic

    pythoncom.CoInitialize()
    application = document = None
    file_type = source.suffix.lower()
    try:
        if file_type in WORD_TYPES:
            application = dynamic.Dispatch("Word.Application")
            items = application.Documents
        elif file_type in POWERPOINT_TYPES:
            application = dynamic.Dispatch("PowerPoint.Application")
            items = application.Presentations
        else:
            application = dynamic.Dispatch("Excel.Application")
            items = application.Workbooks
        # Если Office уже открыт, после работы возвращаем его прежнюю настройку.
        was_empty = items.Count == 0
        previous_security = application.AutomationSecurity
        application.AutomationSecurity = MACROS_DISABLED
        try:
            if file_type in WORD_TYPES:
                document = items.Open(str(source), False, True, False)
                document.ExportAsFixedFormat(str(target), WORD_PDF)
                document.Close(False)
            elif file_type in POWERPOINT_TYPES:
                document = items.Open(str(source), True, False, False)
                document.SaveAs(str(target), POWERPOINT_PDF)
                document.Close()
            else:
                # Ноль запрещает обновлять данные из других файлов и интернета.
                document = items.Open(str(source), 0, True)
                document.ExportAsFixedFormat(EXCEL_PDF, str(target))
                document.Close(False)
            document = None
        finally:
            application.AutomationSecurity = previous_security
            if document is not None:
                if file_type in POWERPOINT_TYPES:
                    document.Close()
                else:
                    document.Close(False)
            # Закрываем только ту программу, которую открыли сами.
            if was_empty and items.Count == 0:
                application.Quit()
    except pythoncom.com_error as error:
        raise FileProblem("Office не смог сохранить этот файл в PDF") from error
    finally:
        application = document = items = None
        pythoncom.CoUninitialize()


def convert_file(source: Path, new_format: str, folder: Path) -> Path:
    """Создаёт копию в другом формате: картинку в новом формате или PDF."""
    new_format = new_format.lower().lstrip(".")
    file_type = source.suffix.lower()
    folder.mkdir(parents=True, exist_ok=True)
    target = free_path(folder / f"{source.stem}.{new_format}")
    if file_type in PICTURE_TYPES and new_format in PICTURE_FORMATS:
        try:
            image = open_picture(source.read_bytes())
        except PictureProblem as error:
            raise FileProblem(str(error)) from error
        if new_format in ("jpg", "pdf"):
            # В этих форматах прозрачности нет, поэтому подкладываем белый фон.
            rgba = image.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba)
        image.info = {}
        image.save(target, PICTURE_FORMATS[new_format])
        return target
    if new_format == "pdf" and file_type in WORD_TYPES | POWERPOINT_TYPES | EXCEL_TYPES:
        _office_to_pdf(source, target)
        return target
    raise FileProblem(f"перевести {file_type or 'этот файл'} в {new_format} я не умею")


# ---------- Порядок в папке ----------

def plan_sorting(folder: Path) -> list[tuple[Path, Path]]:
    """Решает, куда переместить файлы. Вложенные папки, ярлыки и программы не трогает."""
    moves = []
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.is_symlink() or path.name.startswith((".", "~$")):
            continue
        for group, types in SORT_GROUPS.items():
            if path.suffix.lower() in types:
                moves.append((path, folder / group / path.name))
                break
    return moves


def move_files(moves: list[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
    """Перемещает файлы, не заменяя старые, и возвращает настоящие перемещения."""
    done = []
    for source, target in moves:
        try:
            target.parent.mkdir(exist_ok=True)
            target = free_path(target)
            # rename не копирует файл и не удаляет исходный, если что-то пошло не так.
            source.rename(target)
            done.append((source, target))
        except OSError:
            # Файл может быть открыт в другой программе, тогда оставляем его на месте.
            continue
    return done


def undo_moves(moves: list[tuple[Path, Path]]) -> int:
    """Возвращает файлы на прежние места. Занятые места не трогает."""
    restored = 0
    for source, target in reversed(moves):
        try:
            if target.is_file() and not source.exists():
                target.rename(source)
                restored += 1
        except OSError:
            continue
    for folder in {target.parent for _, target in moves}:
        try:
            # Удалится только пустая папка, остальные Windows сохранит.
            folder.rmdir()
        except OSError:
            continue
    return restored


# ---------- PDF и одинаковые файлы ----------

def parse_pages(text: str, total: int) -> list[int]:
    """Разбирает запись вроде «1-3, 5» и возвращает номера страниц с нуля."""
    pages: list[int] = []
    for part in text.replace("–", "-").replace("—", "-").split(","):
        found = re.fullmatch(r"\s*(\d{1,5})\s*(?:-\s*(\d{1,5})\s*)?", part)
        if not found:
            raise FileProblem("страницы нужно записать так: 1-3, 5")
        first, last = int(found[1]), int(found[2] or found[1])
        if not 1 <= first <= last <= total:
            raise FileProblem(f"таких страниц нет, всего их {total}")
        pages += range(first - 1, last)
    return pages


def _open_pdf(path: Path) -> PdfReader:
    if path.suffix.lower() != ".pdf":
        raise FileProblem(f"«{path.name}» — не PDF")
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise FileProblem(f"файл «{path.name}» защищён паролем")
        # Повреждения часто видны только при чтении страниц.
        len(reader.pages)
        return reader
    except (PyPdfError, OSError, ValueError, KeyError, RecursionError) as error:
        raise FileProblem(f"файл «{path.name}» повреждён") from error


def _save_pages(pages: list, target: Path) -> Path:
    if not 1 <= len(pages) <= MAX_PDF_PAGES:
        raise FileProblem(f"в новом файле может быть от 1 до {MAX_PDF_PAGES} страниц")
    target = free_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        writer = PdfWriter()
        for page in pages:
            writer.add_page(page)
        with target.open("xb") as file:
            writer.write(file)
    except (PyPdfError, ValueError, KeyError, RecursionError) as error:
        target.unlink(missing_ok=True)
        raise FileProblem("не получилось собрать новый PDF") from error
    return target


def merge_pdfs(sources: list[Path], target: Path) -> Path:
    """Сохраняет страницы всех PDF по порядку в новый файл."""
    if not 2 <= len(sources) <= MAX_PDF_FILES:
        raise FileProblem(f"можно объединить от 2 до {MAX_PDF_FILES} файлов")
    return _save_pages([page for source in sources for page in _open_pdf(source).pages], target)


def extract_pdf_pages(source: Path, pages: str, target: Path) -> Path:
    """Сохраняет выбранные страницы PDF в новый файл."""
    reader = _open_pdf(source)
    chosen = parse_pages(pages, len(reader.pages))
    return _save_pages([reader.pages[number] for number in chosen], target)


def _hash_file(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(COPY_BLOCK):
            result.update(block)
    return result.hexdigest()


def find_duplicates(folder: Path, skipped: set[str]) -> list[list[Path]]:
    """Находит файлы с одинаковым содержимым. Самые большие идут первыми."""
    by_size: dict[int, list[Path]] = {}
    count = 0
    for current, folder_names, file_names in os.walk(folder):
        folder_names[:] = [name for name in folder_names if name.lower() not in skipped]
        for name in file_names:
            path = Path(current) / name
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size and not path.is_symlink():
                by_size.setdefault(size, []).append(path)
                count += 1
        if count > MAX_COMPARED_FILES:
            raise FileProblem("в этой папке слишком много файлов, выберите папку поменьше")
    groups: list[list[Path]] = []
    for size in sorted(by_size, reverse=True):
        # Содержимое читаем, только если размеры совпали: так поиск намного быстрее.
        if len(by_size[size]) < 2:
            continue
        by_content: dict[str, list[Path]] = {}
        for path in by_size[size]:
            try:
                by_content.setdefault(_hash_file(path), []).append(path)
            except OSError:
                continue
        groups += [paths for paths in by_content.values() if len(paths) > 1]
        if len(groups) >= MAX_DUPLICATE_GROUPS:
            break
    return groups[:MAX_DUPLICATE_GROUPS]
