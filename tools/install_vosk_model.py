"""Download and verify the small Russian Vosk model required for offline wake-word recognition."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "voice_models" / "vosk_ru"
URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
SHA256 = "961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4"


def digest(path: Path) -> str:
    """Return a file's SHA-256 digest."""
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def install(force: bool = False) -> str:
    """Download, verify and install the model without trusting archive paths."""
    if (TARGET / "am").is_dir() and not force:
        return "Vosk: модель уже установлена"
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="jarvis-vosk-") as temp:
        temp_path = Path(temp)
        archive = temp_path / "vosk-model-small-ru-0.22.zip"
        request = urllib.request.Request(URL, headers={"User-Agent": "JARVIS-Model-Installer/1.0"})
        print("Скачиваю русскую модель Vosk (около 45 МБ)…", flush=True)
        with urllib.request.urlopen(request, timeout=90) as response, archive.open("wb") as output:
            shutil.copyfileobj(response, output)
        if digest(archive) != SHA256:
            raise RuntimeError("Контрольная сумма модели Vosk не совпала; архив не установлен.")
        extracted = temp_path / "extracted"
        extracted.mkdir()
        with zipfile.ZipFile(archive) as package:
            for item in package.infolist():
                destination = (extracted / item.filename).resolve()
                if not destination.is_relative_to(extracted.resolve()):
                    raise RuntimeError("В архиве обнаружен недопустимый путь.")
            package.extractall(extracted)
        model_root = next(
            (path for path in extracted.rglob("am") if path.is_dir()),
            None,
        )
        if model_root is None or not (model_root.parent / "conf").is_dir():
            raise RuntimeError("В архиве не найдена ожидаемая структура модели Vosk.")
        staged = temp_path / "vosk_ru"
        shutil.copytree(model_root.parent, staged)
        backup = TARGET.with_name("vosk_ru.backup")
        if TARGET.exists():
            if backup.exists():
                shutil.rmtree(backup)
            TARGET.replace(backup)
        try:
            staged.replace(TARGET)
        except Exception:
            if backup.exists() and not TARGET.exists():
                backup.replace(TARGET)
            raise
    return "Vosk: модель установлена, SHA-256 проверена"


def main() -> int:
    """Install the pinned Russian Vosk model."""
    parser = argparse.ArgumentParser(description="Установить русскую офлайн-модель Vosk.")
    parser.add_argument("--force", action="store_true", help="переустановить модель")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        print(install(args.force))
    except (OSError, RuntimeError, zipfile.BadZipFile) as error:
        print(f"Не удалось установить Vosk: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
