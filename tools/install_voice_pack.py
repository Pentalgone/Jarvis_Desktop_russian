"""Установка голоса Джарвиса из звукового пака в готовые записи.

Пак — набор WAV с репликами Джарвиса из дубляжа. Скрипт распаковывает архив,
раскладывает подходящие реплики по событиям Джарвиса (приветствие, «выполнено»,
«слушаю» и другие) и включает голос «Оригинальные записи». Для остальных ответов
остаётся голос Piper «Джарвис из динамика», поэтому Джарвис не замолкает.

Запуск из папки проекта:

    .\\.venv\\Scripts\\python.exe tools\\install_voice_pack.py

По умолчанию архив ищется рядом с проектом как jarvis-voice-pack*.rar.
Записи кладутся в %LOCALAPPDATA%\\Jarvis\\voice_phrases, как описано в docs/guide.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

# Те же пределы, что и в app/voice/phrases.py: там записи читаются.
MAX_RECORDING_SECONDS = 15
LONG_RECORDING_SECONDS = {"quote": 30, "song": 240}
MARKER_FILE = "installed.json"
SONG_FILE = "Джарвис - приветствие (Песня целиком).wav"
ARCHIVE_GLOB = "jarvis-voice-pack*.rar"
RECORDINGS_VOICE = "recordings"
OTHER_VOICE = "jarvis_radio"

# Какая реплика из пака звучит в каждой ситуации. Порядок задаёт номер файла.
PHRASE_FILES = {
    "called": [
        "Да сэр.wav",
        "Да сэр(второй).wav",
        "Есть.wav",
        "К вашим услугам сэр.wav",
    ],
    "greeting": [
        "К вашим услугам сэр.wav",
        "Всегда к вашим услугам сэр.wav",
    ],
    "morning": [
        "Доброе утро.wav",
    ],
    "thanks": [
        "Всегда к вашим услугам сэр.wav",
        "К вашим услугам сэр.wav",
    ],
    "done": [
        "Запрос выполнен сэр.wav",
    ],
    "working": [
        "Есть.wav",
        "Да сэр.wav",
        "Да сэр(второй).wav",
    ],
    "accepted": [
        "Да сэр.wav",
        "Есть.wav",
    ],
    "diagnostics": [
        "Проверка завершена.wav",
    ],
    "opening": [
        "Загружаю сэр.wav",
    ],
    "image": [
        "Образ создан.wav",
        "Образ создан (второй).wav",
    ],
    "ready": [
        "Всегда к вашим услугам сэр.wav",
        "Мы подключены и готовы.wav",
        "Я перезагрузился сэр.wav",
    ],
    "noted": [
        "Есть.wav",
    ],
    "power_off": [
        "Отключаю питание.wav",
        "Отключаю питание, начинаю диагностику системы.wav",
    ],
    "unknown": [
        "Чего вы пытаетесь добиться сэр.wav",
    ],
    "failed": [
        "К сожалению его невозможно синтезировать.wav",
    ],
    "nothing": [
        "Другой информации нет.wav",
    ],
    "song": [
        SONG_FILE,
        # Здесь одна короткая фраза, а остальное — музыка.
        "Джарвис - приветствие.wav",
    ],
}

SEVEN_ZIP_CANDIDATES = (
    r"C:\Program Files\7-Zip\7z.exe",
    r"C:\Program Files (x86)\7-Zip\7z.exe",
    shutil.which("7z") or "",
    shutil.which("7za") or "",
    shutil.which("7zr") or "",
)


def data_folder() -> Path:
    """Папка личных данных. JARVIS_DATA_DIR позволяет её поменять."""
    custom_folder = os.environ.get("JARVIS_DATA_DIR")
    default_folder = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "jarvis"
    folder = Path(custom_folder) if custom_folder else default_folder
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def find_7zip() -> Path:
    """Находит 7-Zip, которым распаковывается архив."""
    for candidate in SEVEN_ZIP_CANDIDATES:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    raise RuntimeError(
        "Не найден 7-Zip. Установите его с https://7-zip.org и запустите снова."
    )


def find_archive(project_folder: Path, archive: Path | None = None) -> Path:
    """Ищет архив в проекте или рядом с ним."""
    if archive is not None:
        if not archive.is_file():
            raise FileNotFoundError(f"Архив не найден: {archive}")
        return archive
    for folder in (project_folder, project_folder.parent):
        found = sorted(folder.glob(ARCHIVE_GLOB))
        if found:
            return found[0]
    raise FileNotFoundError(
        f"Не найден архив {ARCHIVE_GLOB} в {project_folder} или рядом с ним. "
        "Укажите путь через --archive."
    )


def extract_archive(archive: Path, target: Path) -> None:
    """Распаковывает архив во временную папку через 7-Zip."""
    subprocess.run(
        [str(find_7zip()), "x", "-y", f"-o{target}", str(archive)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )


def index_wavs(folder: Path) -> dict[str, Path]:
    """Сопоставляет имя файла из пака с путём на диске."""
    index: dict[str, Path] = {}
    for path in folder.rglob("*.wav"):
        index.setdefault(path.name, path)
    return index


def write_recording(source: Path, target: Path, max_seconds: float = MAX_RECORDING_SECONDS) -> None:
    """Сохраняет 16-битную запись, обрезая её до допустимой длины."""
    with wave.open(str(source), "rb") as original:
        channels = original.getnchannels()
        width = original.getsampwidth()
        rate = original.getframerate()
        if width != 2:
            raise ValueError(f"{source.name}: нужна 16-битная запись, а не {width * 8}-битная")
        limit = int(rate * max_seconds)
        frames = original.readframes(min(original.getnframes(), limit))

    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as copy:
        copy.setnchannels(channels)
        copy.setsampwidth(2)
        copy.setframerate(rate)
        copy.writeframes(frames)


def install_recordings(
    source_index: dict[str, Path], output_folder: Path
) -> tuple[list[Path], list[str]]:
    """Раскладывает реплики по событиям и возвращает записи и недостающие файлы."""
    output_folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    missing: list[str] = []
    # Реплики, которые не подошли ни к одной ситуации, звучат по просьбе «скажи фразу».
    mapped = {name for names in PHRASE_FILES.values() for name in names}
    groups = {**PHRASE_FILES, "quote": sorted(set(source_index) - mapped)}
    for kind, names in groups.items():
        limit = LONG_RECORDING_SECONDS.get(kind, MAX_RECORDING_SECONDS)
        for old in output_folder.glob(f"{kind}_*.wav"):
            # Среди старых записей могут быть личные, поэтому не удаляем их.
            backup = output_folder.with_name(f"{output_folder.name}_old")
            backup.mkdir(exist_ok=True)
            old.replace(backup / old.name)
        for number, name in enumerate(names, start=1):
            source = source_index.get(name)
            if source is None:
                missing.append(name)
                continue
            target = output_folder / f"{kind}_{number}.wav"
            write_recording(source, target, limit)
            written.append(target)
    return written, missing


def activate(settings_folder: Path | None = None) -> Path:
    """Включает записи и оставляет Piper запасным голосом для остальных фраз."""
    folder = settings_folder or data_folder()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "settings.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    saved["voice"] = RECORDINGS_VOICE
    # Уже выбранный запасной голос не меняем.
    saved.setdefault("other_voice", OTHER_VOICE)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    temporary.replace(path)
    return path


def pack_version() -> str:
    """Меняется, если записи распределены по ситуациям по-новому."""
    content = json.dumps(PHRASE_FILES, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()


def is_installed(output_folder: Path) -> bool:
    """Проверяет, что установлена текущая раскладка и все её файлы на месте."""
    try:
        saved = json.loads((output_folder / MARKER_FILE).read_text(encoding="utf-8"))
        return saved["version"] == pack_version() and all(
            (output_folder / name).is_file() for name in saved["files"]
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def import_voice_pack(
    archive: Path,
    output_folder: Path,
    activate_settings: bool = True,
    settings_folder: Path | None = None,
) -> dict:
    """Полная установка: распаковка, раскладка записей и включение голоса."""
    with tempfile.TemporaryDirectory(prefix="jarvis-voice-") as temporary:
        extract_archive(archive, Path(temporary))
        written, missing = install_recordings(index_wavs(Path(temporary)), output_folder)
    settings = activate(settings_folder) if activate_settings else None
    return {"written": written, "missing": missing, "settings": settings}


def main(argv: list[str] | None = None) -> int:
    """Читает параметры запуска и устанавливает записи."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    project_folder = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Установить голос Джарвиса из звукового пака.")
    parser.add_argument("--archive", type=Path, help="путь к jarvis-voice-pack*.rar")
    parser.add_argument("--output", type=Path, help="папка для готовых записей")
    parser.add_argument("--data-dir", type=Path, help="папка настроек Джарвиса")
    parser.add_argument("--no-activate", action="store_true", help="не менять настройки голоса")
    parser.add_argument("--if-needed", action="store_true",
                        help="установить, только если записей нет или они устарели")
    args = parser.parse_args(argv)

    output_folder = args.output or data_folder() / "voice_phrases"
    if args.if_needed and is_installed(output_folder):
        return 0
    try:
        archive = find_archive(project_folder, args.archive)
    except FileNotFoundError as error:
        print(error)
        # Без архива Джарвис тоже работает, поэтому запуску это не мешает.
        return 0 if args.if_needed else 1
    try:
        result = import_voice_pack(
            archive, output_folder,
            activate_settings=not args.no_activate, settings_folder=args.data_dir,
        )
    except (
        OSError, RuntimeError, ValueError, wave.Error, subprocess.CalledProcessError,
    ) as error:
        print(f"Не получилось установить голос: {error}")
        return 1
    if result["written"]:
        marker = {"version": pack_version(), "files": [path.name for path in result["written"]]}
        (output_folder / MARKER_FILE).write_text(json.dumps(marker), encoding="utf-8")

    print(f"Записей установлено: {len(result['written'])}")
    print(f"Папка записей: {output_folder}")
    if result["missing"]:
        print("В паке не нашлись: " + ", ".join(result["missing"]))
    if result["settings"]:
        print("Включён голос «Оригинальные записи». Перезапустите Джарвиса.")
        print(f"Настройки: {result['settings']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
