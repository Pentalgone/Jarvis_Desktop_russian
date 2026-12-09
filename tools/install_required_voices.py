"""Установка недостающих русских голосов Piper для JARVIS.

Запуск:
    .venv\\Scripts\\python.exe tools\\install_required_voices.py

Скачивает только две модели, используемые голосами «Женский» и «Инженер».
Существующие файлы не перезаписывает без явного --force.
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
BASE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU"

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
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def valid_config(path: Path, dataset: str) -> bool:
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        return (
            config.get("audio", {}).get("sample_rate") == 22050
            and config.get("language", {}).get("code") == "ru_RU"
            and config.get("dataset") == dataset
        )
    except (OSError, ValueError, AttributeError):
        return False


def download(url: str, target: Path, expected_sha256: str, expected_size: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    size = 0
    request = urllib.request.Request(url, headers={"User-Agent": "JARVIS-Voice-Installer/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as output:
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
    item = VOICES[name]
    folder = VOICE_ROOT / item["folder"]
    model = folder / item["model"]
    config = folder / f'{item["model"]}.json'
    model_url = f'{BASE_URL}/{name}/medium/{item["model"]}'
    config_url = f'{BASE_URL}/{name}/medium/{item["model"]}.json'

    if model.is_file() and config.is_file():
        model_ok = model.stat().st_size == item["size"] and sha256_file(model) == item["sha256"]
        if model_ok and valid_config(config, name):
            return f"{name}: уже установлен"
        if not force:
            raise RuntimeError(
                f"Модель {name} уже существует, но не прошла проверку. "
                "Чтобы сохранить старые файлы в резервной копии и заменить их, запустите с --force."
            )

    if force:
        for old in (model, config):
            if old.exists():
                backup = old.with_name(old.name + ".backup")
                suffix = 1
                while backup.exists():
                    backup = old.with_name(old.name + f".backup{suffix}")
                    suffix += 1
                shutil.copy2(old, backup)

    download(model_url, model, item["sha256"], item["size"])
    config_tmp = config.with_name(config.name + ".part")
    request = urllib.request.Request(config_url, headers={"User-Agent": "JARVIS-Voice-Installer/1.0"})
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
    parser = argparse.ArgumentParser(description="Установить женский и инженерный голоса JARVIS.")
    parser.add_argument(
        "--force", action="store_true",
        help="заменить существующие неверные модели, предварительно сохранив резервные копии",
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
