"""Свои сервисы ИИ: любой сервис, который принимает запросы в формате OpenAI.

Пользователь вводит адрес, модели, ключ и заголовки, как в настройках других программ.
Здесь они проверяются и превращаются в обычный Provider.
"""

import re
from typing import Any
from urllib.parse import urlparse

from app.brain.cloud_brain import PROVIDERS, Provider

PROVIDER_ID = re.compile(r"[a-z0-9_-]{2,32}")
MODEL_ID = re.compile(r"[\x21-\x7e]{1,120}")
HEADER_NAME = re.compile(r"[A-Za-z0-9-]{1,60}")
HEADER_VALUE = re.compile(r"[\x20-\x7e]{1,500}")
API_KEY = re.compile(r"[\x21-\x7e]{1,500}")
MAX_TITLE_LENGTH = 40
MAX_MODELS = 20
MAX_HEADERS = 10
# Эти заголовки Джарвис ставит сам. Если их заменить, запрос сломается.
OWN_HEADERS = {"authorization", "content-type", "content-length", "host", "user-agent"}
# Обычный http допустим только для сервиса на этом же компьютере, например Ollama.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
CHAT_PATH = "/chat/completions"


def _check_url(text: Any) -> str:
    if not isinstance(text, str) or len(text) > 300:
        raise ValueError("Укажите базовый адрес сервиса, например https://api.example.com/v1.")
    address = text.strip().rstrip("/")
    parts = urlparse(address)
    is_local = parts.hostname in LOCAL_HOSTS
    if parts.scheme != "https" and not (parts.scheme == "http" and is_local):
        raise ValueError("Адрес должен начинаться с https://. Обычный http можно только "
                         "для сервиса на этом компьютере.")
    if not parts.hostname or parts.query or parts.fragment or parts.username:
        raise ValueError("В адресе нет имени сайта или есть лишние части. Скопируйте его ещё раз.")
    return address


def _check_models(items: Any) -> list[dict[str, str]]:
    if not isinstance(items, list) or not items:
        raise ValueError("Добавьте хотя бы одну модель.")
    if len(items) > MAX_MODELS:
        raise ValueError(f"Моделей можно добавить не больше {MAX_MODELS}.")
    models = []
    for item in items:
        model_id = str(item.get("id", "")).strip() if isinstance(item, dict) else ""
        name = str(item.get("name", "")).strip() if isinstance(item, dict) else ""
        if not MODEL_ID.fullmatch(model_id):
            raise ValueError("ID модели — латинские буквы, цифры и знаки, без пробелов.")
        if len(name) > 60:
            raise ValueError("Название модели длиннее 60 знаков.")
        if model_id not in [model["id"] for model in models]:
            models.append({"id": model_id, "name": name or model_id})
    return models


def _check_headers(items: Any) -> dict[str, str]:
    if items in (None, ""):
        return {}
    if not isinstance(items, list) or len(items) > MAX_HEADERS:
        raise ValueError(f"Заголовков можно добавить не больше {MAX_HEADERS}.")
    headers = {}
    for item in items:
        name = str(item.get("name", "")).strip() if isinstance(item, dict) else ""
        value = str(item.get("value", "")).strip() if isinstance(item, dict) else ""
        if not name and not value:
            continue
        if not HEADER_NAME.fullmatch(name):
            raise ValueError("Имя заголовка — латинские буквы, цифры и дефис, например X-Api-Key.")
        if name.lower() in OWN_HEADERS:
            raise ValueError(f"Заголовок {name} Джарвис ставит сам. Ключ впишите в поле «API ключ».")
        if not HEADER_VALUE.fullmatch(value):
            raise ValueError(f"У заголовка {name} пустое или неверное значение.")
        headers[name] = value
    return headers


def check_custom_provider(data: Any, taken_ids: set[str]) -> tuple[dict, dict]:
    """Проверяет форму. Возвращает открытую часть настроек и секретную: ключ и заголовки."""
    if not isinstance(data, dict):
        raise ValueError("Форма передана не полностью. Заполните её ещё раз.")
    provider_id = str(data.get("id", "")).strip()
    if not PROVIDER_ID.fullmatch(provider_id):
        raise ValueError("ID провайдера — 2–32 строчные латинские буквы, цифры, дефисы или "
                         "подчёркивания.")
    if provider_id in PROVIDERS or provider_id in taken_ids:
        raise ValueError("Такой ID уже занят. Придумайте другой.")
    title = str(data.get("title", "")).strip() or provider_id
    if len(title) > MAX_TITLE_LENGTH:
        raise ValueError(f"Название длиннее {MAX_TITLE_LENGTH} знаков.")
    api_key = str(data.get("key", "")).strip()
    if api_key and not API_KEY.fullmatch(api_key):
        raise ValueError("Ключ — латинские буквы, цифры и знаки, без пробелов.")
    headers = _check_headers(data.get("headers"))
    config = {
        "id": provider_id, "title": title, "base_url": _check_url(data.get("base_url")),
        "models": _check_models(data.get("models")), "header_names": list(headers),
    }
    return config, {"key": api_key, "headers": headers}


def build_provider(config: dict, secret: dict) -> Provider:
    """Создаёт сервис из сохранённых настроек. Первая модель — основная."""
    base = config["base_url"]
    url = base if base.endswith(CHAT_PATH) else base + CHAT_PATH
    models = [model["id"] for model in config["models"]]
    return Provider(
        config["id"], config["title"], url, models[0], alternatives=tuple(models[1:]),
        headers=dict(secret.get("headers") or {}),
        # Без ключа заголовок Authorization не отправляется.
        auth_type="Bearer" if secret.get("key") else "",
    )
