"""Рекорды, настройки и незаконченные партии игр.

Страница игры сама решает, что хранить. Здесь данные только проверяются и записываются.
"""

import json
import threading
from pathlib import Path
from typing import Any

from app.actions.games import GAMES, POMODORO

# В common лежит общее для всех игр, например включён ли звук.
NAMES = {*GAMES, POMODORO, "common"}
MAX_RECORD_LENGTH = 50_000


class GameStore:
    """Хранит данные игр в одном файле."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / "games.json"
        self._lock = threading.Lock()
        self._values = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(saved, dict):
            return {}
        return {name: value for name, value in saved.items()
                if name in NAMES and isinstance(value, dict)}

    def read(self) -> dict[str, Any]:
        """Возвращает данные всех игр."""
        with self._lock:
            return dict(self._values)

    def save(self, name: Any, value: Any) -> None:
        """Проверяет и сохраняет данные одной игры."""
        if not isinstance(name, str) or name not in NAMES:
            raise ValueError("такой игры нет")
        if not isinstance(value, dict):
            raise ValueError("игра передала данные в неверном виде")
        if len(json.dumps(value, ensure_ascii=False)) > MAX_RECORD_LENGTH:
            raise ValueError("данных игры слишком много")
        with self._lock:
            changed = {**self._values, name: value}
            temporary_path = self._path.with_suffix(".tmp")
            temporary_path.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
            temporary_path.replace(self._path)
            # Меняем данные в памяти только после удачной записи на диск.
            self._values = changed

    def clear(self) -> None:
        """Удаляет рекорды и незаконченные партии."""
        with self._lock:
            self._path.unlink(missing_ok=True)
            self._values = {}
