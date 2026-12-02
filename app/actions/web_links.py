"""Адреса сайтов и поиск в интернете."""

import os
import re
from urllib.parse import quote_plus

from app.understanding.text_tools import normalize_text

KNOWN_SITES = {
    "ютуб": "https://www.youtube.com", "youtube": "https://www.youtube.com",
    "вк": "https://vk.com", "вконтакте": "https://vk.com",
    "гитхаб": "https://github.com", "github": "https://github.com",
    "википедию": "https://ru.wikipedia.org", "википедия": "https://ru.wikipedia.org",
    "яндекс": "https://ya.ru", "гугл": "https://www.google.com",
    "почту": "https://mail.google.com", "почта": "https://mail.google.com",
}
# Сайты программ на случай, если самой программы на компьютере нет.
WEB_VERSIONS = {
    "телеграм": "https://web.telegram.org/a/", "телеграмм": "https://web.telegram.org/a/",
    "телега": "https://web.telegram.org/a/", "telegram": "https://web.telegram.org/a/",
    "ватсап": "https://web.whatsapp.com", "вотсап": "https://web.whatsapp.com",
    "whatsapp": "https://web.whatsapp.com",
    "дискорд": "https://discord.com/app", "discord": "https://discord.com/app",
}
# Разрешены только обычные сайты. Ссылки file: и javascript: сюда не проходят.
WEB_ADDRESS = re.compile(
    r"^(?:https?://)?(?:[a-zа-яё0-9-]+\.)+[a-zа-яё]{2,}(?::\d+)?(?:[/?#]\S*)?$", re.IGNORECASE
)
SEARCH_ADDRESS = "https://www.google.com/search?q="
VIDEO_SEARCH_ADDRESS = "https://www.youtube.com/results?search_query="


def resolve_address(address: str) -> str | None:
    """Превращает название или адрес в ссылку. None — сайт неизвестен."""
    known = KNOWN_SITES.get(normalize_text(address))
    if known:
        return known
    cleaned = address.strip()
    if not WEB_ADDRESS.match(cleaned):
        return None
    return cleaned if cleaned.lower().startswith(("http://", "https://")) else f"https://{cleaned}"


def web_version(program: str) -> str | None:
    """Адрес сайта программы. None — у программы нет известной веб-версии."""
    return WEB_VERSIONS.get(normalize_text(program))


def open_address(url: str) -> None:
    """Открывает адрес в браузере."""
    os.startfile(url)


def search_video(query: str) -> None:
    """Открывает поиск видео на YouTube."""
    open_address(VIDEO_SEARCH_ADDRESS + quote_plus(query))


def search(query: str) -> None:
    """Открывает поиск в браузере."""
    open_address(SEARCH_ADDRESS + quote_plus(query))
