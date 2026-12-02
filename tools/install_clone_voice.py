"""Установка клона голоса Джарвиса (XTTS-v2) на этот компьютер.

Нужны видеокарта NVIDIA, 7-Zip, интернет и около 8 ГБ на диске D.
Запуск из папки проекта:

    .\\.venv\\Scripts\\python.exe tools\\install_clone_voice.py

Модель XTTS-v2 распространяется по лицензии Coqui Public Model License
(https://coqui.ai/cpml): только некоммерческое использование. Образцы голоса
берутся из звукового пака, права на записи проверяет сам пользователь.
Другие образцы (16-битные WAV) можно положить в папку reference.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_FOLDER))

from app.voice.clone_voice import clone_folder  # noqa: E402
from tools.install_voice_pack import extract_archive, find_archive, index_wavs  # noqa: E402

TORCH_PACKAGES = ["torch==2.8.0", "torchaudio==2.8.0"]
TORCH_INDEX = "https://download.pytorch.org/whl/cu126"
CLONE_PACKAGES = ["coqui-tts==0.27.2", "transformers>=4.52,<4.56"]
MODEL_FILES = ["config.json", "model.pth", "vocab.json", "speakers_xtts.pth"]
# Спокойные реплики без музыки и заметного шума: по ним модель узнаёт голос.
REFERENCE_FILES = [
    "Поздравляю сэр.wav",
    "Начинаю диагностику системы (второй).wav",
    "Отслеживание звонка не завершено.wav",
    "К сожалению его невозможно синтезировать.wav",
    "Я провел симуляции со всеми известными элементами.wav",
    "Судя по всему, использование костюма железного человека усугубляет ваше состояние.wav",
    "К сожалению устройство которое сохраняет вам жизнь в то же время убивает вас.wav",
    "Предлагаемый элемент может стать безвредной заменой палладию.wav",
    "Реактор принял модифицированное ядро.wav",
    "Мы подключены и готовы.wav",
    "Запрос выполнен сэр.wav",
    "Я перезагрузился сэр.wav",
]
DOWNLOAD_SCRIPT = (
    "import sys; from huggingface_hub import hf_hub_download; "
    "[hf_hub_download('coqui/XTTS-v2', name, local_dir=sys.argv[1]) for name in sys.argv[2:]]"
)


def run(command: list, folder: Path) -> None:
    """Запускает команду так, чтобы временные файлы не занимали диск C."""
    temporary = folder / "tmp"
    temporary.mkdir(parents=True, exist_ok=True)
    environment = {
        **os.environ, "TMP": str(temporary), "TEMP": str(temporary),
        "PIP_CACHE_DIR": str(folder / "pip-cache"), "HF_HOME": str(folder / "hf-cache"),
    }
    subprocess.run([str(part) for part in command], check=True, env=environment)


def install_libraries(folder: Path) -> Path:
    """Создаёт отдельный Python и ставит в него библиотеки клона."""
    python = folder / "venv" / "Scripts" / "python.exe"
    if not python.is_file():
        run([sys.executable, "-m", "venv", folder / "venv"], folder)
    pip = [python, "-m", "pip", "install", "--no-input"]
    run([*pip, *TORCH_PACKAGES, "--index-url", TORCH_INDEX], folder)
    run([*pip, *CLONE_PACKAGES], folder)
    return python


def copy_reference(archive: Path, folder: Path) -> int:
    """Берёт из архива образцы голоса и возвращает их количество."""
    target = folder / "reference"
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="jarvis-clone-") as temporary:
        extract_archive(archive, Path(temporary))
        found = index_wavs(Path(temporary))
        names = [name for name in REFERENCE_FILES if name in found]
        for number, name in enumerate(names, start=1):
            shutil.copyfile(found[name], target / f"sample_{number:02}.wav")
    return len(names)


def main(argv: list[str] | None = None) -> int:
    """Устанавливает клон голоса после согласия с лицензией."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Установить клон голоса Джарвиса.")
    parser.add_argument("--archive", type=Path, help="путь к jarvis-voice-pack*.rar")
    parser.add_argument("--accept-license", action="store_true",
                        help="я принимаю лицензию XTTS-v2: https://coqui.ai/cpml")
    args = parser.parse_args(argv)
    if not args.accept_license:
        print("Прочитайте лицензию https://coqui.ai/cpml и добавьте --accept-license.")
        return 1

    folder = clone_folder()
    try:
        if not any((folder / "reference").glob("*.wav")):
            archive = find_archive(PROJECT_FOLDER, args.archive)
            if not copy_reference(archive, folder):
                print("В архиве не нашлись подходящие образцы голоса.")
                return 1
        python = install_libraries(folder)
        run([python, "-c", DOWNLOAD_SCRIPT, folder / "model", *MODEL_FILES], folder)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Не получилось установить клон: {error}")
        return 1
    shutil.rmtree(folder / "pip-cache", ignore_errors=True)
    print(f"Клон установлен в {folder}. Выберите в настройках голос «Джарвис (клон)».")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
