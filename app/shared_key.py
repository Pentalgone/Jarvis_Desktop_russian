"""Встроенные ключи: общий ключ GigaChat и запас ключей Fish Audio.

С ними Джарвис работает сразу после установки, и пользователю ничего вводить не нужно.
Файлы лежат в папке shared_key и в Git не попадают. Ключ GigaChat создаёт
tools/prepare_shared_key.py. Ключи Fish Audio записываются в shared_key/fish_keys.txt
по одному на строку, а голос по умолчанию — ссылкой в shared_key/fish_voice.txt.
Если пользователь сохранит свой ключ, Джарвис возьмёт сначала его.
"""

import logging
from pathlib import Path

import re

from app.brain.gigachat import is_gigachat_key
from app.paths import app_folder, data_folder
from app.voice.fish_voice import find_voice_id

logger = logging.getLogger(__name__)

SHARED_KEY_FILE = Path("shared_key") / "gigachat_key.txt"
FISH_KEYS_FILE = Path("shared_key") / "fish_keys.txt"
FISH_VOICE_FILE = Path("shared_key") / "fish_voice.txt"
# Ключ — одна строка из латинских букв, цифр и знаков, без пробелов.
KEY_LINE = re.compile(r"[\x21-\x7e]{16,500}")


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as error:
        logger.error("Файл %s не прочитан: %s", path.name, type(error).__name__)
        return []


def _key_folders(folder: Path | None = None) -> tuple[Path, ...]:
    """Личные ключи хранятся вне каталога EXE; старое расположение читается для совместимости."""
    if folder is not None:
        return (folder,)
    personal = data_folder()
    bundled = app_folder()
    return (personal,) if personal == bundled else (personal, bundled)


def load_fish_keys(folder: Path | None = None) -> list[str]:
    """Возвращает личные ключи Fish Audio по порядку, без повторов."""
    keys = []
    for base in _key_folders(folder):
        for line in _read_lines(base / FISH_KEYS_FILE):
            key = line.strip()
            # Строки с # — пояснения, ключ GigaChat сюда попасть не должен.
            if KEY_LINE.fullmatch(key) and not key.startswith("#") and not is_gigachat_key(key):
                if key not in keys:
                    keys.append(key)
    return keys


def load_fish_voice(folder: Path | None = None) -> str:
    """Возвращает номер личного голоса Fish Audio или пустую строку."""
    for base in _key_folders(folder):
        for line in _read_lines(base / FISH_VOICE_FILE):
            voice_id = find_voice_id(line)
            if voice_id:
                return voice_id
    return ""


def load_shared_key(folder: Path | None = None) -> str | None:
    """Возвращает общий ключ или None, если его нет или файл повреждён."""
    for base in _key_folders(folder):
        path = base / SHARED_KEY_FILE
        try:
            api_key = path.read_text(encoding="ascii").strip()
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError) as error:
            logger.error("Общий ключ не прочитан: %s", type(error).__name__)
            continue
        if is_gigachat_key(api_key):
            return api_key
        logger.error("В файле с общим ключом лежит не ключ GigaChat")
    return None
