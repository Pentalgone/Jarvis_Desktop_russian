"""Настройки приложения и зашифрованные ключи ИИ."""

import json
import re
import threading
from pathlib import Path
from typing import Any

import pywintypes
import win32crypt

from app.brain.agent import PERMISSION_MODES
from app.brain.cloud_brain import PROVIDERS, Provider, find_key_owner
from app.brain.custom_providers import build_provider, check_custom_provider
from app.brain.gigachat import is_gigachat_key
from app.understanding.text_tools import DEFAULT_WAKE_WORD, WAKE_WORD_FORMAT
from app.voice.fish_voice import VOICE_ID
from app.voice.voices import (
    CLONE_VOICE, DEFAULT_OTHER_VOICE, DEFAULT_SPEED, DEFAULT_VOICE, FISH_AGENT_VOICES, FISH_VOICE,
    RECORDINGS_VOICE, SILENT_VOICE, SPEEDS, VOICES,
)

THEMES = ("graphite", "crimson", "plum")
DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "graphite",
    "intro_enabled": True,
    # Звуки заставки и интерфейса. Голос Джарвиса включается отдельно.
    "sounds_enabled": True,
    # Знакомство показывается только при первом запуске.
    "welcome_shown": False,
    # Номер голоса из библиотеки Fish Audio.
    "fish_voice": "",
    "voice_enabled": True,
    # Микрофон включает только сам пользователь.
    "microphone_enabled": False,
    "brain_enabled": True,
    "brain_provider": "gigachat",
    # Сколько разрешений спрашивать. ИИ эту настройку менять не может. Режим без
    # вопросов («allow») пользователь должен выбрать сам.
    "permissions": "most",
    "yandex_folder": "",
    "voice": DEFAULT_VOICE,
    "voice_speed": DEFAULT_SPEED,
    # Кто озвучивает ответы, для которых нет готовой записи.
    "other_voice": DEFAULT_OTHER_VOICE,
    # Команду после слова для вызова уточнять через Fish Audio. Само слово ловится офлайн.
    "cloud_hearing": True,
    # Слово, на которое откликается помощник. Его можно заменить своим.
    "wake_word": DEFAULT_WAKE_WORD,
}
# Для этих настроек подходят только значения из списка.
ALLOWED_VALUES = {
    "theme": set(THEMES),
    "voice": {RECORDINGS_VOICE, CLONE_VOICE, FISH_VOICE, *VOICES},
    "other_voice": {SILENT_VOICE, CLONE_VOICE, FISH_VOICE, *VOICES},
    "permissions": set(PERMISSION_MODES),
    "voice_speed": set(SPEEDS), "brain_provider": set(PROVIDERS),
}
# Ключ состоит только из латинских букв, цифр и знаков. Пробел или перенос
# строки испортил бы запрос к сервису.
# Каталог попадает в заголовок и название модели, поэтому разрешены только
# строчные латинские буквы и цифры.
FOLDER_ID = re.compile(r"[a-z0-9]{0,50}")
API_KEY = re.compile(r"[\x21-\x7e]{1,500}")
FISH_KEY_FILE = "fish_voice_key.bin"
# Свои сервисы ИИ: открытая часть лежит в этом файле, ключи и заголовки — зашифрованы.
CUSTOM_PROVIDERS_FILE = "custom_providers.json"


def extract_api_key(text: str, provider_id: str) -> str:
    """Находит ключ в тексте файла, даже если рядом есть пояснения."""
    words = re.findall(r"[\x21-\x7e]+", text)
    if provider_id == "gigachat":
        # Одинаковый ключ может встретиться в файле несколько раз.
        keys = {word for word in words if is_gigachat_key(word)}
    else:
        keys = set(words)
    if len(keys) != 1:
        raise ValueError("В файле должен быть ровно один ключ выбранного сервиса.")
    return keys.pop()


def _is_valid(name: str, value: Any) -> bool:
    if name not in DEFAULT_SETTINGS or type(value) is not type(DEFAULT_SETTINGS[name]):
        return False
    if name == "yandex_folder":
        return FOLDER_ID.fullmatch(value) is not None
    if name == "wake_word":
        return value == value.strip().lower() and WAKE_WORD_FORMAT.fullmatch(value) is not None
    if name == "fish_voice":
        return not value or VOICE_ID.fullmatch(value) is not None
    return name not in ALLOWED_VALUES or value in ALLOWED_VALUES[name]


class SettingsStore:
    """Хранит настройки в обычном файле, а ключи — отдельно и в зашифрованном виде."""

    def __init__(
        self, folder: Path, shared_key: str | None = None, has_recordings: bool = False,
        fish_keys: tuple[str, ...] = (), fish_voice: str = "",
    ) -> None:
        # Общий ключ GigaChat. Он нужен, пока пользователь не сохранил свой.
        self._shared_key = shared_key
        # Встроенные ключи и голос Fish Audio. Пользователю ничего вводить не нужно.
        self._fish_keys = tuple(fish_keys)
        self._fish_voice = fish_voice
        # Если записи уже есть в программе, они включены с первого запуска.
        self._defaults = {
            **DEFAULT_SETTINGS, "voice": RECORDINGS_VOICE if has_recordings else DEFAULT_VOICE,
        }
        self._settings_path = folder / "settings.json"
        self._folder = folder
        self._lock = threading.Lock()
        self._custom = self._load_custom()
        self._values = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            saved = json.loads(self._settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
        values = {
            name: saved[name] if self._is_allowed(name, saved.get(name)) else default
            for name, default in self._defaults.items()
        }
        # Отдельного агента Fish Audio больше нет: его голосом теперь говорит Джарвис.
        if values["voice"] == FISH_VOICE:
            values["voice"] = RECORDINGS_VOICE
        return values

    def _is_allowed(self, name: str, value: Any) -> bool:
        # Свой сервис тоже можно сделать основным.
        if name == "brain_provider" and value in self._custom:
            return True
        return _is_valid(name, value)

    def get(self, name: str) -> Any:
        """Возвращает значение настройки."""
        return self._values[name]

    def update(self, changes: dict[str, Any]) -> None:
        """Проверяет и сохраняет изменённые настройки."""
        for name, value in changes.items():
            if not self._is_allowed(name, value):
                raise ValueError(f"Неверная настройка: {name}")
        with self._lock:
            self._values.update(changes)
            temporary_path = self._settings_path.with_suffix(".tmp")
            temporary_path.write_text(json.dumps(self._values, indent=2), encoding="utf-8")
            temporary_path.replace(self._settings_path)

    def _key_path(self, provider_id: str) -> Path:
        # Проверка не даёт собрать путь к постороннему файлу из неправильного названия.
        if provider_id not in PROVIDERS:
            raise ValueError("Такого сервиса нет.")
        return self._folder / f"{provider_id}_key.bin"

    def _encrypt(self, path: Path, api_key: str) -> None:
        # DPAPI привязывает шифр к учётной записи Windows. На другом компьютере
        # или под другим пользователем расшифровать этот файл не получится.
        encrypted = win32crypt.CryptProtectData(api_key.encode(), "Jarvis", None, None, None, 0)
        path.write_bytes(encrypted)

    @staticmethod
    def _decrypt(path: Path) -> str | None:
        try:
            return win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 0)[1].decode()
        except (OSError, pywintypes.error, UnicodeDecodeError):
            return None

    def save_fish_key(self, api_key: str) -> None:
        """Сохраняет ключ Fish Audio. Пустая строка удаляет его."""
        path = self._folder / FISH_KEY_FILE
        cleaned = api_key.strip()
        if not cleaned:
            path.unlink(missing_ok=True)
            return
        if not API_KEY.fullmatch(cleaned) or find_key_owner(cleaned):
            raise ValueError("Это не похоже на ключ Fish Audio.")
        self._encrypt(path, cleaned)

    def get_own_fish_key(self) -> str | None:
        """Возвращает ключ Fish Audio, который сохранил сам пользователь."""
        return self._decrypt(self._folder / FISH_KEY_FILE)

    def fish_voice_for(self, agent: str) -> str:
        """Голос Fish Audio для агента. Джарвису можно задать свой голос в настройках."""
        if agent == RECORDINGS_VOICE:
            return self.get("fish_voice") or self._fish_voice or FISH_AGENT_VOICES[agent]
        return FISH_AGENT_VOICES.get(agent, "")

    def get_fish_options(self) -> tuple[list[str], str]:
        """Возвращает ключи Fish Audio по порядку и номер голоса.

        Сначала ключ пользователя, потом встроенные. Если голос не выбран, берётся встроенный.
        """
        own = self.get_own_fish_key()
        keys = [own] if own else []
        keys += [key for key in self._fish_keys if key != own]
        return keys, self.get("fish_voice") or self._fish_voice

    # ---------- Свои сервисы ИИ ----------

    def _load_custom(self) -> dict[str, dict]:
        try:
            saved = json.loads((self._folder / CUSTOM_PROVIDERS_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(saved, list):
            return {}
        return {item["id"]: item for item in saved if isinstance(item, dict) and "id" in item}

    def _custom_secret_path(self, provider_id: str) -> Path:
        # Номер проверен формой, поэтому путь не выйдет за папку настроек.
        return self._folder / f"custom_{provider_id}.bin"

    def _load_custom_secret(self, provider_id: str) -> dict:
        text = self._decrypt(self._custom_secret_path(provider_id))
        try:
            secret = json.loads(text) if text else {}
        except ValueError:
            return {}
        return secret if isinstance(secret, dict) else {}

    def _write_custom(self) -> None:
        path = self._folder / CUSTOM_PROVIDERS_FILE
        temporary_path = path.with_suffix(".tmp")
        temporary_path.write_text(
            json.dumps(list(self._custom.values()), ensure_ascii=False, indent=2), encoding="utf-8")
        temporary_path.replace(path)

    def save_custom_provider(self, data: Any, editing: str = "") -> str:
        """Сохраняет свой сервис. editing — ID сервиса, который правят. Возвращает ID."""
        old_secret = self._load_custom_secret(editing) if editing in self._custom else {}
        if isinstance(data, dict) and old_secret:
            # Пустые поля при правке значат «оставить как было»: ключ заново не вводят.
            data = dict(data)
            data["key"] = str(data.get("key") or "").strip() or old_secret.get("key", "")
            old_headers = old_secret.get("headers") or {}
            data["headers"] = [
                {**item, "value": item.get("value") or old_headers.get(item.get("name"), "")}
                for item in data.get("headers") or [] if isinstance(item, dict)
            ]
        taken = set(self._custom) - {editing}
        config, secret = check_custom_provider(data, taken)
        with self._lock:
            if editing and editing != config["id"]:
                self._custom.pop(editing, None)
                self._custom_secret_path(editing).unlink(missing_ok=True)
            self._custom[config["id"]] = config
            self._write_custom()
            self._encrypt(self._custom_secret_path(config["id"]), json.dumps(secret))
        if editing and self.get("brain_provider") == editing:
            self.update({"brain_provider": config["id"]})
        return config["id"]

    def delete_custom_provider(self, provider_id: str) -> None:
        """Удаляет свой сервис вместе с его ключом."""
        if provider_id not in self._custom:
            raise ValueError("Такого сервиса нет.")
        with self._lock:
            del self._custom[provider_id]
            self._write_custom()
            self._custom_secret_path(provider_id).unlink(missing_ok=True)
        if self.get("brain_provider") == provider_id:
            self.update({"brain_provider": DEFAULT_SETTINGS["brain_provider"]})

    def _list_custom(self) -> list[tuple[Provider, str]]:
        providers = []
        for provider_id, config in self._custom.items():
            secret = self._load_custom_secret(provider_id)
            providers.append((build_provider(config, secret), secret.get("key", "")))
        return providers

    def describe_custom_providers(self) -> list[dict[str, Any]]:
        """Свои сервисы для окна: без ключа и без значений заголовков."""
        return [
            {**config, "has_key": bool(self._load_custom_secret(provider_id).get("key"))}
            for provider_id, config in self._custom.items()
        ]

    def save_api_key(self, provider_id: str, api_key: str) -> None:
        """Сохраняет ключ сервиса. Пустая строка удаляет его."""
        path = self._key_path(provider_id)
        cleaned = api_key.strip()
        if not cleaned:
            path.unlink(missing_ok=True)
            return
        if not API_KEY.fullmatch(cleaned):
            raise ValueError("Это не похоже на ключ. Скопируйте его ещё раз, без пробелов.")
        owner = find_key_owner(cleaned)
        if owner and owner.id != provider_id:
            raise ValueError(f"Это ключ {owner.title}. Сначала выберите этот сервис в списке выше.")
        if provider_id == "gigachat" and not is_gigachat_key(cleaned):
            raise ValueError("Это не похоже на Authorization Key от GigaChat.")
        self._encrypt(path, cleaned)

    def load_api_key(self, provider_id: str) -> str | None:
        """Возвращает ключ пользователя, а если его нет — общий."""
        return self._load_own_key(provider_id) or (
            self._shared_key if provider_id == "gigachat" else None
        )

    def _load_own_key(self, provider_id: str) -> str | None:
        api_key = self._decrypt(self._key_path(provider_id))
        if api_key is None:
            return None
        # Раньше ключ можно было сохранить не для того сервиса. Такой ключ не используем.
        owner = find_key_owner(api_key)
        return api_key if owner is None or owner.id == provider_id else None

    def list_providers(self) -> list[tuple[Provider, str]]:
        """Возвращает сервисы с ключами. Основной идёт первым, остальные его заменяют."""
        main_id = self.get("brain_provider")
        # Сервис, который хранит запросы, пользователь должен выбрать сам.
        allowed = [
            provider for provider in PROVIDERS.values()
            if provider.id == main_id or not provider.stores_data
        ]
        ordered = sorted(allowed, key=lambda provider: provider.id != main_id)
        folder = self.get("yandex_folder")
        providers = []
        custom = self._list_custom()
        main_custom = [item for item in custom if item[0].id == main_id]
        providers.extend(main_custom)
        for provider in ordered:
            api_key = self.load_api_key(provider.id)
            if not api_key or (provider.needs_folder and not folder):
                continue
            ready = provider.with_folder(folder) if provider.needs_folder else provider
            providers.append((ready, api_key))
        providers.extend(item for item in custom if item[0].id != main_id)
        return providers

    def describe_service(self, provider_id: str) -> str:
        """Говорит, чего не хватает сервису. Сам ключ здесь не проверяется."""
        if provider_id in self._custom:
            has_key = bool(self._load_custom_secret(provider_id).get("key"))
            return "свой сервис, ключ сохранён" if has_key else "свой сервис, без ключа"
        has_key = self.load_api_key(provider_id) is not None
        has_folder = not PROVIDERS[provider_id].needs_folder or bool(self.get("yandex_folder"))
        if has_key and has_folder:
            return "ключ сохранён" if self._load_own_key(provider_id) else "ключ уже встроен"
        if has_key:
            return "нужен каталог"
        return "нужен ключ" if has_folder else "нужны ключ и каталог"

    def _describe_brain(self) -> str:
        if not self.get("brain_enabled"):
            return "Облачный ИИ выключен. Включите его переключателем выше."
        main_id = self.get("brain_provider")
        main = PROVIDERS.get(main_id) or build_provider(self._custom[main_id], {})
        ready = [provider.title for provider, _ in self.list_providers()]
        if main.title not in ready:
            text = f"{main.title}: {self.describe_service(main.id)}."
            return text + (f" Пока отвечать будет: {', '.join(ready)}." if ready else "")
        replacements = [title for title in ready if title != main.title]
        text = f"{main.title}: {self.describe_service(main.id)}. Нажмите «Проверить связь»."
        return text + (f" На замену: {', '.join(replacements)}." if replacements else "")

    def public_values(self) -> dict[str, Any]:
        """Настройки для окна. Самих ключей среди них нет."""
        return {
            **self._values,
            "brain_status": self._describe_brain(),
            "has_fish_key": self.get_own_fish_key() is not None,
            # Голос Fish Audio работает и без ключа пользователя, если ключи встроены.
            "fish_ready": all(self.get_fish_options()),
            "services": [
                {"id": name, "status": self.describe_service(name)} for name in PROVIDERS
            ],
            # Общий ключ удалить нельзя, поэтому здесь только ключи пользователя.
            "api_keys": {name: self._load_own_key(name) is not None for name in PROVIDERS},
            "custom_providers": self.describe_custom_providers(),
        }
