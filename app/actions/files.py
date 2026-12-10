"""Безопасная работа с файлами в личных папках пользователя."""

import os
import re
import shutil
from pathlib import Path
from typing import Callable

from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

from app.memory.word_roots import meaningful_roots
from app.understanding.text_tools import normalize_text

MAX_FOUND_FILES = 15
MAX_SCANNED_ITEMS = 60_000
MAX_TEXT_LENGTH = 12_000
MAX_FILE_SIZE = 20 * 1024 * 1024
MAX_PDF_PAGES = 20

TEXT_TYPES = {".txt", ".md", ".csv", ".json", ".py", ".html", ".css", ".js", ".log", ".srt"}
# Открываем только типы из списка: файлы других типов могут запустить чужой код.
OPENABLE_TYPES = {
    ".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".rtf",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".mp3", ".wav", ".flac", ".ogg", ".m4a",
    ".mp4", ".mkv", ".avi", ".mov", ".webm",
}
NEW_FILE_TYPES = {".txt", ".md", ".csv", ".json", ".py"}
MAX_TABLE_ROWS = 300
SKIPPED_FOLDERS = {
    "node_modules", ".git", ".venv", "venv", "__pycache__", "appdata", "$recycle.bin",
}
SECRET_NAME = re.compile(
    r"парол|секрет|passw|secret|credential|token|api[_-]?key|private[_-]?key|id_rsa|id_ed25519|"
    r"wallet|seed[_-]?phrase|^\.env|\.(?:pem|key|pfx|p12|kdbx|ppk)$",
    re.IGNORECASE,
)


class FileProblem(Exception):
    """С этим файлом нельзя выполнить действие."""


def move_to_recycle_bin(path: Path) -> None:
    """Перемещает файл в корзину, откуда его можно вернуть."""
    from win32com.shell import shell, shellcon

    flags = (
        shellcon.FOF_ALLOWUNDO | shellcon.FOF_NOCONFIRMATION | shellcon.FOF_SILENT
        # Если файл не помещается в корзину, Windows спросит, прежде чем удалить его навсегда.
        | shellcon.FOF_WANTNUKEWARNING
    )
    code, was_cancelled = shell.SHFileOperation(
        (0, shellcon.FO_DELETE, str(path), None, flags, None, None)
    )
    if code or was_cancelled:
        raise FileProblem("Windows не переместила файл в корзину")


def get_user_folders() -> list[Path]:
    """Находит личные папки, даже если они перенесены на другой диск."""
    from win32com.shell import shell, shellcon

    downloads_id = "{374DE290-123F-4565-9164-39C4925E467B}"
    folders = [
        shell.SHGetFolderPath(0, folder_id, None, 0)
        for folder_id in (
            shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_PERSONAL, shellcon.CSIDL_MYPICTURES,
            shellcon.CSIDL_MYMUSIC, shellcon.CSIDL_MYVIDEO,
        )
    ]
    folders.append(shell.SHGetKnownFolderPath(downloads_id, 0, 0))
    return [Path(folder) for folder in folders]


class FileManager:
    """Работает только внутри разрешённых папок."""

    def __init__(
        self,
        folders: list[Path],
        new_files_folder: Path,
        open_file: Callable[[Path], None] = os.startfile,
        recycle_file: Callable[[Path], None] = move_to_recycle_bin,
    ) -> None:
        self._folders = [folder.resolve() for folder in folders]
        self._new_files_folder = new_files_folder
        self._open_file = open_file
        self._recycle_file = recycle_file

    def _resolve(self, path: str) -> Path:
        """Проверяет, что файл существует и находится в разрешённой папке."""
        try:
            # Имя без папки — это файл из папки Джарвиса.
            is_name = path == Path(path).name
            requested = self._new_files_folder / path if is_name else Path(path)
            # Не принимаем обход через ..: пользователь должен передать точный абсолютный путь.
            if ".." in requested.parts:
                raise FileProblem("укажи полный путь без переходов через '..'")
            resolved = requested.resolve(strict=True)
        except FileProblem:
            raise
        except (OSError, ValueError) as error:
            raise FileProblem("такого файла или папки нет") from error

        parents = [folder for folder in self._folders if resolved.is_relative_to(folder)]
        if parents:
            inner_parts = resolved.relative_to(parents[0]).parts
        elif Path(path).is_absolute():
            # Явно переданный абсолютный путь разрешён и вне стандартных папок.
            # Системные каталоги, профили приложений и корень диска остаются закрыты.
            parts = [part.lower() for part in resolved.parts]
            protected = {
                "windows", "program files", "program files (x86)", "programdata",
                "appdata", "$recycle.bin", "system volume information",
            }
            if len(parts) < 2 or any(part in protected for part in parts[1:]):
                raise FileProblem("это системная или служебная папка, доступ закрыт")
            inner_parts = resolved.parts[1:]
        else:
            raise FileProblem("укажи полный путь к существующему файлу или папке")
        if any(part.lower() in SKIPPED_FOLDERS for part in inner_parts):
            raise FileProblem("эта папка служебная, её лучше не трогать")
        return resolved

    def _resolve_item(self, path: str) -> Path:
        """Проверяет файл для изменения: сами личные папки менять нельзя."""
        resolved = self._resolve(path)
        if any(folder.is_relative_to(resolved) for folder in self._folders):
            raise FileProblem("главную папку нельзя переместить, переименовать или удалить")
        return resolved

    @staticmethod
    def _check_free(target: Path) -> None:
        if target.exists():
            raise FileProblem(f"«{target.name}» там уже есть, а заменять файлы я не буду")

    def check(self, path: str) -> Path:
        """Возвращает настоящий путь, если с этим файлом или папкой можно работать."""
        return self._resolve(path)

    def check_public(self, path: str) -> Path:
        """Так же проверяет файл и не пропускает секретные."""
        # Имя проверяем и до раскрытия ссылок, и после: ссылка может вести на секретный файл.
        requested_name = Path(path).name
        resolved = self._resolve(path)
        if SECRET_NAME.search(requested_name) or SECRET_NAME.search(resolved.name):
            raise FileProblem("похоже, в этом файле секретные данные, поэтому я не буду его читать")
        if not resolved.is_file() or resolved.stat().st_size > MAX_FILE_SIZE:
            raise FileProblem("это не файл, или он слишком большой")
        return resolved

    def _list_own_files(self) -> list[Path]:
        """Возвращает файлы из папки Джарвиса, новые идут первыми."""
        try:
            files = [path for path in self._new_files_folder.iterdir() if path.is_file()]
            files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        except OSError:
            return []
        return files[:MAX_FOUND_FILES]

    def find(self, query: str) -> list[Path]:
        """Ищет по названию в личных папках или проверяет явно указанный полный путь."""
        requested = Path(query.strip().strip('"'))
        if requested.is_absolute():
            if not requested.exists():
                return []
            return [self._resolve(str(requested))]
        words = normalize_text(query).split()
        roots = meaningful_roots(query)
        if query.strip() == "*":
            return self._list_own_files()
        if not words:
            return []
        found: dict[Path, float] = {}
        scanned = 0
        for folder in self._folders:
            # os.walk не заходит в папки по ссылкам и не зацикливается.
            for current, folder_names, file_names in os.walk(folder):
                folder_names[:] = [
                    name for name in folder_names
                    if name.lower() not in SKIPPED_FOLDERS and not name.startswith(".")
                ]
                for name in folder_names + file_names:
                    scanned += 1
                    if scanned > MAX_SCANNED_ITEMS:
                        break
                    normalized = normalize_text(name)
                    is_match = all(word in normalized for word in words)
                    if is_match or (roots and roots <= meaningful_roots(name)):
                        path = Path(current) / name
                        try:
                            found[path] = path.stat().st_mtime
                        except OSError:
                            continue
        return sorted(found, key=found.get, reverse=True)[:MAX_FOUND_FILES]

    def open(self, path: str) -> Path:
        """Открывает папку или файл безопасного типа."""
        resolved = self._resolve(path)
        if not resolved.is_dir() and resolved.suffix.lower() not in OPENABLE_TYPES:
            raise FileProblem(f"файлы {resolved.suffix or 'без типа'} я не открываю: это небезопасно")
        self._open_file(resolved)
        return resolved

    def read(self, path: str) -> str:
        """Читает текст из обычного файла, PDF, документа, таблицы или презентации."""
        resolved = self.check_public(path)
        file_type = resolved.suffix.lower()
        try:
            if file_type in TEXT_TYPES:
                with resolved.open(encoding="utf-8-sig", errors="replace") as file:
                    return file.read(MAX_TEXT_LENGTH)
            if file_type == ".docx":
                lines = (paragraph.text for paragraph in Document(resolved).paragraphs)
                return "\n".join(lines)[:MAX_TEXT_LENGTH]
            if file_type == ".pdf":
                pages = PdfReader(resolved).pages[:MAX_PDF_PAGES]
                return "\n".join(page.extract_text() or "" for page in pages)[:MAX_TEXT_LENGTH]
            if file_type == ".xlsx":
                return self._read_table(resolved)
            if file_type == ".pptx":
                lines = [
                    f"Слайд {number}: {shape.text_frame.text}"
                    for number, slide in enumerate(Presentation(resolved).slides, start=1)
                    for shape in slide.shapes
                    if shape.has_text_frame and shape.text_frame.text.strip()
                ]
                return "\n".join(lines)[:MAX_TEXT_LENGTH]
        except Exception as error:
            # Повреждённые документы вызывают в библиотеках самые разные ошибки.
            raise FileProblem("файл повреждён или защищён") from error
        raise FileProblem(f"я не умею читать файлы {file_type or 'без типа'}")

    @staticmethod
    def _read_table(path: Path) -> str:
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            lines = []
            for sheet in workbook.worksheets:
                lines.append(f"Лист «{sheet.title}»")
                for row in sheet.iter_rows(max_row=MAX_TABLE_ROWS, values_only=True):
                    if any(value is not None for value in row):
                        lines.append(" | ".join("" if value is None else str(value) for value in row))
            return "\n".join(lines)[:MAX_TEXT_LENGTH]
        finally:
            # В этом режиме файл остаётся занятым, пока его не закрыть.
            workbook.close()

    def create_text(self, name: str, text: str) -> Path:
        """Создаёт текстовый файл в папке Джарвиса и не заменяет старые."""
        if not name.strip() or re.search(r'[\\/:*?"<>|\x00-\x1f]', name):
            raise FileProblem("в названии файла есть недопустимые символы")
        requested = Path(name.strip())
        file_type = requested.suffix.lower() if requested.suffix.lower() in NEW_FILE_TYPES else ".txt"
        stem = requested.stem.strip(" .") or "Файл"
        self._new_files_folder.mkdir(parents=True, exist_ok=True)
        path = self._new_files_folder / f"{stem}{file_type}"
        number = 2
        while True:
            try:
                # Режим «x» создаёт только новый файл и никогда не заменяет старый.
                with path.open("x", encoding="utf-8") as file:
                    file.write(text)
                return path
            except FileExistsError:
                path = self._new_files_folder / f"{stem} {number}{file_type}"
                number += 1

    def create_folder(self, parent: str, name: str) -> Path:
        """Создаёт папку. Уже существующую не заменяет."""
        if not name.strip(" .") or re.search(r'[\\/:*?"<>|\x00-\x1f]', name):
            raise FileProblem("в названии папки есть недопустимые символы")
        target = self._resolve(parent) / name.strip()
        self._check_free(target)
        target.mkdir()
        return target

    def copy(self, path: str, folder: str) -> Path:
        """Копирует файл в папку. Другой файл с таким же именем не заменяет."""
        source, target_folder = self._resolve_item(path), self._resolve(folder)
        if not source.is_file() or not target_folder.is_dir():
            raise FileProblem("скопировать можно только файл и только в папку")
        target = target_folder / source.name
        self._check_free(target)
        shutil.copy2(source, target)
        return target

    def move(self, path: str, folder: str) -> Path:
        """Перемещает файл или папку. Другой файл с таким же именем не заменяет."""
        source, target_folder = self._resolve_item(path), self._resolve(folder)
        if not target_folder.is_dir() or target_folder.is_relative_to(source):
            raise FileProblem("сюда переместить не получится")
        target = target_folder / source.name
        self._check_free(target)
        shutil.move(source, target)
        return target

    def rename(self, path: str, new_name: str) -> Path:
        """Меняет название, но оставляет прежнюю папку и тип файла."""
        source = self._resolve_item(path)
        if not new_name.strip(" .") or re.search(r'[\\/:*?"<>|\x00-\x1f]', new_name):
            raise FileProblem("в новом названии есть недопустимые символы")
        requested = Path(new_name.strip())
        if source.is_file():
            if requested.suffix and requested.suffix.lower() != source.suffix.lower():
                raise FileProblem("тип файла менять нельзя")
            requested = Path(requested.stem + source.suffix)
        target = source.with_name(requested.name)
        self._check_free(target)
        source.rename(target)
        return target

    def recycle(self, path: str) -> Path:
        """Перемещает файл или папку в корзину."""
        source = self._resolve_item(path)
        self._recycle_file(source)
        return source
