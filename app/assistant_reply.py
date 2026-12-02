"""Ответ помощника и вопрос, на который он ждёт ответа."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.actions.pictures import Picture


class ActionProblem(Exception):
    """Действие нельзя выполнить. Текст объясняет пользователю почему."""


@dataclass(frozen=True)
class Reply:
    """Ответ Джарвиса и всё, что нужно окну, чтобы его показать."""

    text: str
    needs_confirmation: bool = False
    suggestions: list[str] = field(default_factory=list)
    expects_answer: bool = False
    # Показать кнопку, которая открывает настройки ИИ.
    needs_ai_setup: bool = False
    # Какая готовая запись подходит к ответу по смыслу. Пустая строка — никакая.
    phrase: str = ""
    # Показать ответ только на экране.
    is_silent: bool = False
    # Код или другие подробности. Их видно на экране, но вслух они не читаются.
    details: str = ""
    # Картинки, которые нужно показать вместе с ответом.
    pictures: list[Picture] = field(default_factory=list)


@dataclass(frozen=True)
class PendingQuestion:
    """Вопрос, на который Джарвис ждёт ответ."""

    kind: str
    intent: str
    phrase: str
    slots: dict[str, Any]
    expires_at: datetime
