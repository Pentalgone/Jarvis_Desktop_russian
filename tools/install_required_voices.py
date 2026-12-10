"""Установка недостающих русских голосов Piper для JARVIS.

Запуск:
    .venv\\Scripts\\python.exe tools\\install_required_voices.py

Скачивает модели для голосов «Женский» и «Инженер» из официального
репозитория rhasspy/piper-voices. Существующие файлы проверяются по SHA-256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOICE_ROOT = ROOT / "voice_models"
# Pin v1.0.0: use the immutable model revision for reproducible checksums.
BASE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/ru/ru_RU"

VOICES = {
    "irina": {
        "folder": "piper_irina",
        "model": "ru_RU-irina-medium.onnx",
        "sha256": "8ff38212d23da300bbe3705c645e6e5b9475f0bfde01558eb17813e22acaaaaa",
        "size": 63201294,
    },
    "ruslan": {
        "folder": "piper_ruslan",
        "model": "ru_RU-ruslan-medium.onnx",
        "sha256": "72a5f88e0b20928064eb45d88e1daa21f8af62d18613580d32cbb4aed48dcf7f",
        "size": 63201294,
    },
}


def sha256_file(path: Path) -> str:
    """Вычисляет SHA-256 файла модели."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def valid_model(path: Path, item: dict) -> bool:
    """Проверяет размер и контрольную сумму модели голоса."""
    return (
        path.is_file()
        and path.stat().st_size == item["size"]
        and sha256_file(path) == item["sha256"]
    )


def valid_config(path: Path, dataset: str) -> bool:
    """Проверяет обязательные поля конфигурации Piper."""
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        return (
            config.get("audio", {}).get("sample_rate") == 22050
            and config.get("language", {}).get("code") == "ru_RU"
            and config.get("dataset") == dataset
        )
    except (OSError, ValueError, AttributeError):
        return False


def backup_existing(path: Path) -> None:
    """Создаёт резервную копию существующего файла перед заменой."""
    if not path.exists():
        return
    backup = path.with_name(path.name + ".backup")
    suffix = 1
    while backup.exists():
        backup = path.with_name(path.name + f".backup{suffix}")
        suffix += 1
    shutil.copy2(path, backup)


def download(url: str, target: Path, expected_sha256: str, expected_size: int) -> None:
    """Скачивает файл во временный путь и проверяет его целостность."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    size = 0
    request = urllib.request.Request(url, headers={"User-Agent": "JARVIS-Voice-Installer/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=90) as response, temporary.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        if size != expected_size:
            raise RuntimeError(f"Неверный размер {target.name}: {size} байт.")
        if digest.hexdigest() != expected_sha256:
            raise RuntimeError(f"Контрольная сумма {target.name} не совпала.")
        os.replace(temporary, target)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def install_voice(name: str, force: bool = False) -> str:
    """Устанавливает одну модель Piper и её конфигурацию."""
    item = VOICES[name]
    folder = VOICE_ROOT / item["folder"]
    model = folder / item["model"]
    config = folder / f'{item["model"]}.json'
    model_url = f'{BASE_URL}/{name}/medium/{item["model"]}'
    config_url = f'{BASE_URL}/{name}/medium/{item["model"]}.json'

    model_ok = valid_model(model, item)
    config_ok = valid_config(config, name)
    if model_ok and config_ok:
        return f"{name}: уже установлен"

    if not force:
        for path, is_valid in ((model, model_ok), (config, config_ok)):
            if path.exists() and not is_valid:
                raise RuntimeError(
                    f"Файл {path} существует, но не прошёл проверку. "
                    "Запустите с --force: перед заменой будет создана резервная копия."
                )

    if force:
        if model.exists() and not model_ok:
            backup_existing(model)
        if config.exists() and not config_ok:
            backup_existing(config)

    if not model_ok:
        print(f"Скачиваю {name}: модель около 63 МБ…", flush=True)
        download(model_url, model, item["sha256"], item["size"])

    if not config_ok:
        config_tmp = config.with_name(config.name + ".part")
        request = urllib.request.Request(
            config_url, headers={"User-Agent": "JARVIS-Voice-Installer/1.0"}
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                config_tmp.write_bytes(response.read())
            if not valid_config(config_tmp, name):
                raise RuntimeError(f"Конфигурация модели {name} не прошла проверку.")
            os.replace(config_tmp, config)
        except Exception:
            config_tmp.unlink(missing_ok=True)
            raise

    return f"{name}: установлен, контрольная сумма проверена"


def main() -> int:
    """Устанавливает оба обязательных голоса и возвращает код результата."""
    parser = argparse.ArgumentParser(description="Установить женский и инженерный голоса JARVIS.")
    parser.add_argument(
        "--force", action="store_true",
        help="заменить неверные файлы, предварительно сохранив их резервные копии",
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        for voice in ("irina", "ruslan"):
            print(install_voice(voice, force=args.force))
    except (OSError, RuntimeError) as error:
        print(f"Не удалось установить голоса: {error}")
        return 1
    print("Готово. Перезапустите JARVIS и проверьте оба голоса.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
