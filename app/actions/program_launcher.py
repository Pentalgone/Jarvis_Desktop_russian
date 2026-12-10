"""Поиск, запуск и закрытие программ по названию, сказанному вслух."""

import ctypes
import difflib
import json
import os
import re
import subprocess
import threading
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

import psutil

from app.paths import system_program
from app.understanding.text_tools import normalize_text

MIN_SIMILARITY = 0.8
MIN_NAME_LENGTH = 2
CLOSE_WINDOW_MESSAGE = 0x0010
NO_CONSOLE_WINDOW = 0x08000000
SKIPPED_NAMES = re.compile(r"uninstall|удал|деинсталл|readme|help|справка|website", re.IGNORECASE)
# Эти процессы рисуют системные окна, закрывать их нельзя.
PROTECTED_PROCESSES = {
    "textinputhost", "shellexperiencehost", "searchhost", "startmenuexperiencehost", "jarvis",
}
DESKTOP_TITLES = {"", "program manager"}

# Как программу называют вслух -> как она может называться в Windows.
SPOKEN_NAMES: dict[str, list[str]] = {
    "хром": ["google chrome"], "гугл хром": ["google chrome"],
    "браузер": ["google chrome", "microsoft edge", "яндекс браузер", "yandex", "firefox", "opera"],
    "эдж": ["microsoft edge"], "опера": ["opera"], "файрфокс": ["firefox"],
    "телеграм": ["telegram"], "телеграмм": ["telegram"], "телега": ["telegram"],
    "дискорд": ["discord"], "стим": ["steam"], "вотсап": ["whatsapp"],
    "повер поинт": ["powerpoint"], "поверпоинт": ["powerpoint"], "ворд": ["word"],
    "эксель": ["excel"], "блокнот": ["блокнот", "notepad"],
    "калькулятор": ["калькулятор", "calculator"], "паинт": ["paint"], "пейнт": ["paint"],
    "проводник": ["проводник", "file explorer", "explorer"],
    "настройки": ["параметры", "settings"], "параметры": ["параметры", "settings"],
    "диспетчер задач": ["диспетчер задач", "task manager"],
    "вс код": ["visual studio code"], "код": ["visual studio code"],
    "майнкрафт": ["minecraft"], "роблокс": ["roblox"], "спотифай": ["spotify"],
    "обс": ["obs studio"], "фотошоп": ["adobe photoshop"], "терминал": ["терминал", "terminal"],
}
PROCESS_NAMES: dict[str, set[str]] = {
    "хром": {"chrome"}, "гугл хром": {"chrome"}, "эдж": {"msedge"}, "опера": {"opera"},
    "браузер": {"chrome", "msedge", "firefox", "opera", "browser"}, "файрфокс": {"firefox"},
    "телеграм": {"telegram"}, "телеграмм": {"telegram"}, "телега": {"telegram"},
    "дискорд": {"discord"}, "стим": {"steam", "steamwebhelper"}, "вотсап": {"whatsapp"},
    "повер поинт": {"powerpnt"}, "поверпоинт": {"powerpnt"}, "ворд": {"winword"},
    "эксель": {"excel"}, "блокнот": {"notepad"}, "паинт": {"mspaint"}, "пейнт": {"mspaint"},
    "проводник": {"explorer"}, "диспетчер задач": {"taskmgr"},
    "вс код": {"code"}, "код": {"code"}, "спотифай": {"spotify"}, "обс": {"obs64"},
}


@dataclass(frozen=True)
class InstalledProgram:
    """Программа, которую можно открыть по названию."""

    name: str
    app_id: str


def _name_score(wanted: str, program_name: str) -> float:
    """Оценивает сходство названий от 0 до 1."""
    if wanted == program_name:
        return 1.0
    if re.search(rf"\b{re.escape(wanted)}\b", program_name):
        # Среди «Word» и «Word Viewer Tools» лучше подходит более короткое название.
        return 0.9 + 0.09 * len(wanted) / len(program_name)
    return difflib.SequenceMatcher(None, wanted, program_name).ratio() * 0.95


def find_program(spoken_name: str, programs: list[InstalledProgram]) -> InstalledProgram | None:
    """Находит самую похожую программу. Если сходства мало, не угадывает."""
    spoken = normalize_text(spoken_name)
    available = [program for program in programs if not SKIPPED_NAMES.search(program.name)]
    if len(spoken) < MIN_NAME_LENGTH or not available:
        return None
    # Варианты уже стоят в порядке предпочтения, поэтому берём первый найденный.
    for wanted in SPOKEN_NAMES.get(spoken, []) + [spoken]:
        scored = [(_name_score(wanted, normalize_text(item.name)), item) for item in available]
        score, program = max(scored, key=lambda pair: pair[0])
        if score >= MIN_SIMILARITY:
            return program
    return None


def matches_window(spoken_name: str, process_name: str, title: str) -> bool:
    """Проверяет, что окно принадлежит названной программе."""
    spoken = normalize_text(spoken_name)
    process = process_name.lower().removesuffix(".exe")
    if (
        len(spoken) < MIN_NAME_LENGTH
        or process in PROTECTED_PROCESSES
        or title.strip().lower() in DESKTOP_TITLES
    ):
        return False
    if spoken in PROCESS_NAMES:
        return process in PROCESS_NAMES[spoken]
    # Программа обычно пишет своё название последним: «Документ - Название».
    window_program = normalize_text(re.split(r"\s[-–—]\s", title)[-1])
    return spoken in (process, window_program)


def _load_start_apps() -> dict[str, InstalledProgram]:
    """Получает приложения из меню «Пуск»."""
    script = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name, AppID)"
    )
    try:
        output = subprocess.run(
            [system_program("WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile",
             "-NonInteractive", "-Command", script],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=30, check=True,
            creationflags=NO_CONSOLE_WINDOW,
        ).stdout.decode("utf-8-sig")
        items = json.loads(output or "[]")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return {}
    if isinstance(items, dict):
        items = [items]
    return {
        f"app:{item['AppID']}": InstalledProgram(item["Name"], item["AppID"])
        for item in items if item.get("Name") and item.get("AppID")
    }


def _load_app_paths() -> dict[str, InstalledProgram]:
    """Получает исполняемые файлы из раздела App Paths реестра."""
    try:
        import winreg
    except ImportError:
        return {}
    programs = {}
    registry_path = r"Software\\Microsoft\\Windows\\CurrentVersion\\App Paths"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, registry_path) as key:
                count = winreg.QueryInfoKey(key)[0]
                for index in range(count):
                    _add_registry_program(winreg, key, index, programs)
        except OSError:
            continue
    return programs


def _add_registry_program(winreg, key, index: int, programs: dict) -> None:
    """Добавляет найденный в реестре и существующий EXE."""
    try:
        entry = winreg.EnumKey(key, index)
        with winreg.OpenKey(key, entry) as app_key:
            raw, _ = winreg.QueryValueEx(app_key, "")
        match = re.match(r'^"([^"]+\\.exe)"|^(.+?\\.exe)(?:\\s|$)', raw, re.I)
        executable = next(value for value in match.groups() if value)
        candidate = Path(os.path.expandvars(executable))
        if not candidate.is_file():
            return
        stem = candidate.stem.lower()
        names = {
            "chrome": "Google Chrome", "msedge": "Microsoft Edge",
            "code": "Visual Studio Code", "telegram": "Telegram",
            "firefox": "Firefox", "opera": "Opera",
            "winword": "Microsoft Word", "excel": "Microsoft Excel",
            "powerpnt": "Microsoft PowerPoint",
        }
        name = names.get(stem, candidate.stem)
        programs.setdefault(f"exe:{candidate}", InstalledProgram(name, f"exe:{candidate}"))
    except (OSError, StopIteration, AttributeError, TypeError):
        return


def load_installed_programs() -> list[InstalledProgram]:
    """Получает приложения из меню «Пуск» и реестра Windows."""
    programs = _load_start_apps()
    programs.update(_load_app_paths())
    return list(programs.values())

class ProgramLauncher:
    """Запускает программы и мягко закрывает их окна."""

    def __init__(self) -> None:
        self._programs: list[InstalledProgram] = []
        self._lock = threading.Lock()

    def refresh(self) -> None:
        """Заново собирает список установленных программ."""
        with self._lock:
            self._programs = load_installed_programs()

    def open(self, spoken_name: str) -> str | None:
        """Запускает программу по названию или явно указанному полному пути к EXE."""
        requested = Path(spoken_name.strip().strip('"'))
        if requested.is_absolute():
            # Полный путь принимается только для существующего EXE-файла.
            # Не запускаем скрипты, ярлыки, документы и произвольные команды.
            if requested.suffix.lower() != ".exe" or not requested.is_file():
                return None
            resolved = requested.resolve(strict=True)
            parts = [part.lower() for part in resolved.parts]
            protected = {
                "windows", "programdata", "appdata", "$recycle.bin",
                "system volume information",
            }
            if any(part in protected for part in parts[1:]):
                return None
            executable = str(resolved)
            subprocess.Popen(
                [executable], cwd=str(resolved.parent),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=NO_CONSOLE_WINDOW,
            )
            return resolved.stem

        program = find_program(spoken_name, self._programs)
        if program is None:
            # Список ещё не загружен, или программу установили после запуска Джарвиса.
            self.refresh()
            program = find_program(spoken_name, self._programs)
        if program is None:
            return None
        if program.app_id.startswith("exe:"):
            executable = program.app_id[4:]
            subprocess.Popen(
                [executable], cwd=os.path.dirname(executable),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=NO_CONSOLE_WINDOW,
            )
        else:
            os.startfile(f"shell:AppsFolder\\{program.app_id}")
        return program.name

    def close(self, spoken_name: str) -> int:
        """Просит окна закрыться, как при нажатии на крестик, и возвращает их число."""
        user32 = ctypes.windll.user32
        closed_windows = 0

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def check_window(window, _):
            nonlocal closed_windows
            if not user32.IsWindowVisible(window):
                return True
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(window, title, 512)
            process_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
            try:
                process_name = psutil.Process(process_id.value).name()
            except psutil.Error:
                return True
            is_own_window = process_id.value == os.getpid()
            if not is_own_window and matches_window(spoken_name, process_name, title.value):
                # Программа сама спросит о несохранённых данных, поэтому они не пропадут.
                user32.PostMessageW(window, CLOSE_WINDOW_MESSAGE, 0, 0)
                closed_windows += 1
            return True

        user32.EnumWindows(check_window, 0)
        return closed_windows
