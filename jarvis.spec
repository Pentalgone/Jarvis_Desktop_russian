# Настройки сборки. Запускать нужно build_exe.bat: он сначала подготовит ключ и записи.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

VOICES = ("piper_ruslan", "piper_irina")
OPTIONAL_VOICES = ("piper_dmitri",)
REQUIRED_FILES = [
    "voice_models/vosk_ru/am",
    *(f"voice_models/{voice}" for voice in VOICES),
]
OPTIONAL_VOICE_DATA = [
    (f"voice_models/{voice}", f"voice_models/{voice}")
    for voice in OPTIONAL_VOICES
    if Path(SPECPATH, "voice_models", voice).is_dir()
]
missing_files = [name for name in REQUIRED_FILES if not Path(SPECPATH, name).exists()]
if missing_files:
    # Без этих файлов программа у другого человека работала бы не полностью.
    raise SystemExit(f"Сборка остановлена, не хватает: {', '.join(missing_files)}")
# Готовые записи голоса есть не у всех, поэтому собрать программу можно и без них.
phrases = [("voice_phrases", "voice_phrases")] if Path(SPECPATH, "voice_phrases").is_dir() else []

vosk_data, vosk_binaries, vosk_imports = collect_all("vosk")

analysis = Analysis(
    ["main.py"],
    binaries=vosk_binaries,
    datas=[
        ("user_interface", "user_interface"),
        ("certificates", "certificates"),
        # Этот файл запускает Python из установки клона, поэтому он нужен рядом.
        ("app/voice/clone_worker.py", "app/voice"),
        *phrases,
        *((f"voice_models/{voice}", f"voice_models/{voice}") for voice in VOICES),
        *OPTIONAL_VOICE_DATA,
        ("voice_models/vosk_ru", "voice_models/vosk_ru"),
        *vosk_data,
        *collect_data_files("piper", includes=["espeak-ng-data/**"]),
        *collect_data_files("pptx"),
        *collect_data_files("docx"),
    ],
    hiddenimports=[*vosk_imports, "piper.espeakbridge", "win32com.shell.shell"],
    # Piper и PyAV распространяются по лицензии GPL, поэтому вместе с exe
    # нужно передавать исходный код программы.
    excludes=["pytest", "tkinter", "torch", "matplotlib"],
)
python_archive = PYZ(analysis.pure)
executable = EXE(
    python_archive, analysis.scripts, exclude_binaries=True, name="jarvis",
    icon="user_interface/images/icon.ico", console=False, upx=False,
    # Автор и описание в свойствах файла.
    version="version_info.txt",
)

# Исполнитель скриптов. Заранее неизвестно, какие модули понадобятся скрипту,
# поэтому в него входит вся стандартная библиотека.
SKIPPED_MODULES = {
    # Этих модулей нет в Windows.
    "crypt", "curses", "fcntl", "grp", "nis", "ossaudiodev", "posix", "pty", "pwd",
    "readline", "resource", "spwd", "syslog", "termios", "tty",
    # А эти скриптам Джарвиса не нужны.
    "antigravity", "idlelib", "lib2to3", "test", "this", "tkinter", "turtle", "turtledemo",
}
standard_modules = []
for name in sorted(sys.stdlib_module_names - SKIPPED_MODULES):
    if not name.startswith("_"):
        standard_modules.append(name)
        standard_modules += collect_submodules(
            name, filter=lambda module: ".test" not in module, on_error="ignore")
runner_analysis = Analysis(["app/script_runner.py"], hiddenimports=standard_modules)
runner = EXE(
    PYZ(runner_analysis.pure), runner_analysis.scripts, [("X utf8", None, "OPTION")],
    exclude_binaries=True, name="script_runner", console=True, upx=False,
)

COLLECT(
    executable, analysis.binaries, analysis.datas,
    runner, runner_analysis.binaries, runner_analysis.datas,
    name="jarvis", upx=False,
)
