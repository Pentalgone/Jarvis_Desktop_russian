"""Ограниченный read-only доступ JARVIS к двум рабочим репозиториям Windows."""
from __future__ import annotations

import re
import subprocess
import stat
from pathlib import Path
from typing import Mapping

MAX_FILE_BYTES = 256_000
MAX_OUTPUT_CHARS = 12_000
MAX_SEARCH_FILES = 400
MAX_MATCHES = 100
TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".toml", ".ini", ".cfg", ".yaml", ".yml",
    ".json", ".bat", ".ps1", ".sql", ".html", ".css", ".js", ".ts",
    ".tsx", ".jsx", ".xml", ".csv", ".gitignore",
}
DENIED_PARTS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "secrets", "credentials",
}
DENIED_NAMES = {
    ".env", ".env.local", ".env.production", "id_rsa", "id_ed25519",
}
SECRET_PATTERNS = (
    re.compile(
        r"(?im)(^\s*(?:[A-Z0-9_]*(?:API[_-]?KEY|CLIENT[_-]?SECRET|ACCESS[_-]?TOKEN|"
        r"REFRESH[_-]?TOKEN|CREDENTIALS?|PASSWORD|PASSWD|SECRET[_-]?KEY|PRIVATE[_-]?KEY|TOKEN))"
        r"\s*[=:]\s*)([^\r\n]+)"
    ),
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[A-Za-z0-9._~+/-]+=*"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
)


class WorkspaceError(Exception):
    """Безопасная ошибка доступа к рабочему проекту."""


class ProjectWorkspace:
    """Разрешает чтение только внутри двух заранее заданных корней."""

    def __init__(self, roots: Mapping[str, str | Path] | None = None):
        self.roots = {
            key: Path(value)
            for key, value in (roots or {
                "jarvis": r"C:\Jarvis_Desktop_russian",
                "ai_office": r"C:\AI-Office",
            }).items()
        }
        if set(self.roots) != {"jarvis", "ai_office"}:
            raise ValueError("Разрешены только корни jarvis и ai_office")

    @staticmethod
    def _is_reparse_point(path: Path) -> bool:
        try:
            info = path.lstat()
        except OSError:
            return True
        if stat.S_ISLNK(info.st_mode):
            return True
        attributes = getattr(info, "st_file_attributes", 0)
        return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))

    def _root(self, project: str) -> Path:
        if project not in self.roots:
            raise WorkspaceError("Неизвестный проект. Доступны jarvis и ai_office.")
        root = self.roots[project]
        if not root.exists() or not root.is_dir() or self._is_reparse_point(root):
            raise WorkspaceError("Рабочая папка проекта недоступна или является ссылкой.")
        return root.resolve(strict=True)

    @staticmethod
    def _relative(value: str) -> Path:
        if not isinstance(value, str) or not value or len(value) > 500:
            raise WorkspaceError("Укажи относительный путь внутри проекта.")
        path = Path(value)
        if path.is_absolute() or path.drive or any(part in ("..", "") for part in path.parts):
            raise WorkspaceError("Абсолютные пути и выход из папки проекта запрещены.")
        if any(part.lower() in DENIED_PARTS or part.lower() in DENIED_NAMES
               or part.lower().startswith(".env") for part in path.parts):
            raise WorkspaceError("Доступ к служебным папкам и файлам с секретами запрещён.")
        return path

    def _resolve(self, project: str, relative: str, *, must_exist: bool = True) -> Path:
        root = self._root(project)
        rel = self._relative(relative)
        candidate = root.joinpath(rel)
        try:
            resolved = candidate.resolve(strict=must_exist)
        except (OSError, RuntimeError, ValueError) as error:
            raise WorkspaceError("Путь не найден или недоступен.") from error
        try:
            resolved.relative_to(root)
        except ValueError as error:
            raise WorkspaceError("Выход за пределы папки проекта запрещён.") from error
        # Проверяем каждый компонент, чтобы не проходить через symlink/junction.
        current = root
        for part in rel.parts:
            current = current / part
            if current.exists() or current.is_symlink():
                if self._is_reparse_point(current):
                    raise WorkspaceError("Ссылки и junction points запрещены.")
        return resolved

    @staticmethod
    def _redact(text: str) -> str:
        result = text
        for pattern in SECRET_PATTERNS:
            if pattern.groups >= 2:
                result = pattern.sub(r"\1[СКРЫТО]", result)
            elif pattern.groups == 1:
                result = pattern.sub(r"\1[СКРЫТО]", result)
            else:
                result = pattern.sub("[БЛОК ЗАКРЫТОГО КЛЮЧА СКРЫТ]", result)
        suffix = "\n[вывод сокращён]" if len(result) > MAX_OUTPUT_CHARS else ""
        return result[:MAX_OUTPUT_CHARS] + suffix

    def list_directory(self, project: str, path: str = ".") -> str:
        """Перечисляет обычные элементы папки, скрывая служебные данные."""
        root = self._root(project)
        target = root if path in ("", ".") else self._resolve(project, path)
        if not target.is_dir():
            raise WorkspaceError("Указанный путь не является папкой.")
        entries = []
        for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            name = item.name.lower()
            if name in DENIED_PARTS or name in DENIED_NAMES or name.startswith(".env"):
                continue
            if self._is_reparse_point(item):
                continue
            kind = "папка" if item.is_dir() else "файл"
            entries.append(f"{kind}: {item.name}")
            if len(entries) >= 200:
                break
        if entries:
            return "\n".join(entries)
        return "Папка пуста или содержит только скрытые служебные элементы."

    def read_file(self, project: str, path: str) -> str:
        """Читает ограниченный текстовый файл и маскирует похожие на секреты значения."""
        target = self._resolve(project, path)
        if not target.is_file() or target.suffix.lower() not in TEXT_SUFFIXES:
            raise WorkspaceError(
                "Разрешено читать только обычные текстовые файлы поддерживаемых типов."
            )
        if target.stat().st_size > MAX_FILE_BYTES:
            raise WorkspaceError("Файл слишком большой для безопасного просмотра.")
        try:
            content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise WorkspaceError("Файл не является UTF-8 текстом.") from error
        return self._redact(content)

    def search_text(self, project: str, query: str, path: str = ".") -> str:
        """Ищет фразу в ограниченном наборе текстовых файлов проекта."""
        if not isinstance(query, str) or len(query.strip()) < 2 or len(query) > 200:
            raise WorkspaceError("Поисковая фраза должна содержать от 2 до 200 символов.")
        root = self._root(project)
        start = root if path in ("", ".") else self._resolve(project, path)
        if start.is_file():
            if start.suffix.lower() not in TEXT_SUFFIXES:
                raise WorkspaceError("Поиск разрешён только в поддерживаемых текстовых файлах.")
            candidates = [start]
        elif start.is_dir():
            candidates = []
            for item in start.rglob("*"):
                if len(candidates) >= MAX_SEARCH_FILES:
                    break
                if any(part.lower() in DENIED_PARTS or part.lower() in DENIED_NAMES
                       or part.lower().startswith(".env") for part in item.parts):
                    continue
                is_text = item.is_file() and item.suffix.lower() in TEXT_SUFFIXES
                if is_text and not self._is_reparse_point(item):
                    candidates.append(item)
        else:
            raise WorkspaceError("Путь поиска недоступен.")
        matches = []
        needle = query.casefold()
        for file in candidates:
            try:
                if file.stat().st_size > MAX_FILE_BYTES:
                    continue
                lines = file.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            for number, line in enumerate(lines, 1):
                if needle in line.casefold():
                    rel = file.relative_to(root).as_posix()
                    matches.append(f"{rel}:{number}: {self._redact(line).strip()}")
                    if len(matches) >= MAX_MATCHES:
                        return "\n".join(matches) + "\n[достигнут лимит совпадений]"
        return "\n".join(matches) if matches else "Совпадений не найдено."

    def _git(self, project: str, args: list[str]) -> str:
        root = self._root(project)
        try:
            result = subprocess.run(
                ["git", "-C", str(root), *args],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=15, shell=False, cwd=str(root),
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise WorkspaceError("Не удалось безопасно выполнить фиксированную Git-команду.") from error
        if result.returncode:
            raise WorkspaceError("Git не смог получить состояние репозитория.")
        return self._redact(result.stdout or "(нет изменений)")

    def git_status(self, project: str) -> str:
        """Возвращает краткое состояние Git без изменения репозитория."""
        return self._git(project, ["status", "--short", "--branch"])

    def git_diff(self, project: str) -> str:
        """Возвращает diff отслеживаемых файлов без выполнения команд записи."""
        return self._git(project, ["diff", "--no-ext-diff", "--unified=2", "--", "."])
