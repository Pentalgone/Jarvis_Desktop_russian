"""Управление окнами, печать текста и оформление Windows."""

import ctypes
import os
import re
import time
import winreg

import psutil
import win32api
import win32clipboard
import win32con
import win32gui
import win32process
from PIL import Image, ImageGrab

from app.actions.program_launcher import DESKTOP_TITLES, PROTECTED_PROCESSES, matches_window
from app.understanding.text_tools import normalize_text

MAX_TYPED_LENGTH = 3000
FOCUS_WAIT_SECONDS = 0.4
PASTE_WAIT_SECONDS = 0.5
THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"

# Печатаем только в программы из списка. В терминале или редакторе кода
# напечатанный текст может превратиться в команду.
TYPING_PROCESSES = {
    "notepad", "winword", "excel", "powerpnt", "wordpad", "soffice", "chrome", "msedge",
    "firefox", "opera", "browser", "telegram", "discord", "whatsapp", "obsidian", "notion",
}


# Такие окна не снимаем: на них могут быть пароли, деньги или личные сообщения с кодами.
PRIVATE_WINDOW = re.compile(
    r"парол|passw|keepass|bitwarden|1password|lastpass|kaspersky password|госуслуг|gosuslugi|"
    r"банк|\bbank|сбер|тинькофф|т-банк|оплат|payment|checkout|кошел|wallet|вход в|sign in|log ?in|"
    r"инкогнито|incognito|inprivate|приватн",
    re.IGNORECASE,
)
MIN_WINDOW_SIDE = 200


class WindowProblem(Exception):
    """С этим окном нельзя выполнить действие."""


def can_type_into(process_name: str) -> bool:
    """Проверяет, можно ли вставлять текст в эту программу."""
    return process_name.lower().removesuffix(".exe") in TYPING_PROCESSES


def find_window_title(spoken_name: str, windows: list[tuple[str, str]]) -> str | None:
    """Находит окно по названию программы, а затем по словам из заголовка."""
    for process, title in windows:
        if matches_window(spoken_name, process, title):
            return title
    spoken = normalize_text(spoken_name)
    for _, title in windows:
        if len(spoken) >= 3 and spoken in normalize_text(title):
            return title
    return None


def _visible_windows() -> list[tuple[int, str, str]]:
    """Возвращает номера окон, названия процессов и заголовки."""
    windows: list[tuple[int, str, str]] = []

    def add_window(handle: int, _) -> None:
        title = win32gui.GetWindowText(handle)
        if not win32gui.IsWindowVisible(handle) or title.strip().lower() in DESKTOP_TITLES:
            return
        _, process_id = win32process.GetWindowThreadProcessId(handle)
        try:
            process = psutil.Process(process_id).name()
        except psutil.Error:
            return
        is_protected = process.lower().removesuffix(".exe") in PROTECTED_PROCESSES
        if process_id != os.getpid() and not is_protected:
            windows.append((handle, process, title))

    win32gui.EnumWindows(add_window, None)
    return windows


def list_windows() -> list[str]:
    """Возвращает заголовки видимых окон."""
    return [title for _, _, title in _visible_windows()]


def _find_window(name: str) -> tuple[int, str, str]:
    windows = _visible_windows()
    title = find_window_title(name, [(process, title) for _, process, title in windows])
    for window in windows:
        if window[2] == title:
            return window
    raise WindowProblem(f"не нашёл окно «{name}»")


def _focus(handle: int) -> None:
    if win32gui.IsIconic(handle):
        win32gui.ShowWindow(handle, win32con.SW_RESTORE)
    # Windows разрешает сменить активное окно только после действия пользователя.
    # Короткое нажатие Alt она считает таким действием.
    win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
    win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
    win32gui.SetForegroundWindow(handle)
    time.sleep(FOCUS_WAIT_SECONDS)
    if win32gui.GetForegroundWindow() != handle:
        raise WindowProblem("Windows не разрешила переключиться на это окно")


def control_window(name: str, action: str) -> str:
    """Переключает, сворачивает, разворачивает или ставит окно на половину экрана."""
    handle, _, title = _find_window(name)
    if action == "minimize":
        win32gui.ShowWindow(handle, win32con.SW_MINIMIZE)
    elif action == "maximize":
        win32gui.ShowWindow(handle, win32con.SW_MAXIMIZE)
    elif action in ("left", "right"):
        monitor = win32api.MonitorFromWindow(handle, win32con.MONITOR_DEFAULTTONEAREST)
        # В рабочую область не входит панель задач, поэтому окно её не закроет.
        left, top, right, bottom = win32api.GetMonitorInfo(monitor)["Work"]
        half = (right - left) // 2
        start = left if action == "left" else left + half
        win32gui.ShowWindow(handle, win32con.SW_RESTORE)
        win32gui.MoveWindow(handle, start, top, half, bottom - top, True)
    else:
        _focus(handle)
    return title


def _read_clipboard_text() -> str | None:
    win32clipboard.OpenClipboard()
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            return win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
        return None
    finally:
        win32clipboard.CloseClipboard()


def copy_text(text: str) -> None:
    """Заменяет содержимое буфера обмена текстом."""
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def read_clipboard() -> str:
    """Возвращает текст из буфера обмена, слишком длинный сокращает."""
    text = _read_clipboard_text()
    if not text:
        raise WindowProblem("в буфере обмена нет текста")
    return text[:MAX_TYPED_LENGTH]


def type_text(window_name: str, text: str) -> str:
    """Вставляет текст туда, где в окне стоит курсор. Enter не нажимает."""
    if not text or len(text) > MAX_TYPED_LENGTH:
        raise WindowProblem(f"текст должен быть не длиннее {MAX_TYPED_LENGTH} символов")
    handle, process, title = _find_window(window_name)
    if not can_type_into(process):
        raise WindowProblem("в это окно печатать небезопасно")
    previous_text = _read_clipboard_text()
    if previous_text is None and win32clipboard.CountClipboardFormats():
        raise WindowProblem("в буфере обмена картинка или файлы, и вставка текста их сотрёт")
    copy_text(text)
    try:
        _focus(handle)
        for key, flags in (
            (win32con.VK_CONTROL, 0), (ord("V"), 0),
            (ord("V"), win32con.KEYEVENTF_KEYUP), (win32con.VK_CONTROL, win32con.KEYEVENTF_KEYUP),
        ):
            win32api.keybd_event(key, 0, flags, 0)
        # Программе нужно время, чтобы прочитать буфер, прежде чем мы его вернём.
        time.sleep(PASTE_WAIT_SECONDS)
    finally:
        if previous_text is not None:
            copy_text(previous_text)
    return title


def show_desktop() -> None:
    """Нажимает Win+D, чтобы показать рабочий стол."""
    for key, flags in (
        (win32con.VK_LWIN, 0), (ord("D"), 0),
        (ord("D"), win32con.KEYEVENTF_KEYUP), (win32con.VK_LWIN, win32con.KEYEVENTF_KEYUP),
    ):
        win32api.keybd_event(key, 0, flags, 0)


def set_dark_theme(is_dark: bool) -> None:
    """Включает тёмную или светлую тему Windows."""
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, THEME_KEY, 0, winreg.KEY_SET_VALUE) as key:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(not is_dark))
    # Сообщаем открытым программам, что тема изменилась.
    ctypes.windll.user32.SendMessageTimeoutW(
        win32con.HWND_BROADCAST, win32con.WM_SETTINGCHANGE, 0, "ImmersiveColorSet",
        win32con.SMTO_ABORTIFHUNG, 1000, None,
    )


def choose_window(
    name: str, windows: list[tuple[int, str, str]]
) -> tuple[int, str]:
    """Выбирает окно для снимка. Первое в списке находится выше остальных на экране."""
    if not windows:
        raise WindowProblem("открытых окон нет")
    if name.strip():
        title = find_window_title(name, [(process, title) for _, process, title in windows])
        found = next((item for item in windows if item[2] == title), None)
        if found is None:
            raise WindowProblem(f"не нашёл окно «{name}»")
    else:
        found = windows[0]
    handle, process, title = found
    if PRIVATE_WINDOW.search(f"{process} {title}"):
        raise WindowProblem("похоже, в этом окне личные данные, поэтому снимать его я не буду")
    return handle, title


def capture_window(name: str = "") -> tuple[Image.Image, str]:
    """Делает снимок одного окна, а не всего экрана. Окно Джарвиса пропускает."""
    windows = [
        item for item in _visible_windows()
        if not win32gui.IsIconic(item[0]) and not _is_hidden_app(item[0])
    ]
    handle, title = choose_window(name, windows)
    left, top, right, bottom = win32gui.GetWindowRect(handle)
    if min(right - left, bottom - top) < MIN_WINDOW_SIDE:
        raise WindowProblem("это окно слишком маленькое")
    try:
        # Снимок самого окна не захватывает то, что лежит поверх него.
        image = ImageGrab.grab(window=handle).convert("RGB")
    except (OSError, ValueError) as error:
        raise WindowProblem("Windows не дала сделать снимок этого окна") from error
    if all(low == high for low, high in image.getextrema()):
        # Игры на весь экран часто отдают пустую картинку.
        raise WindowProblem("снимок получился пустым. Переключите игру в оконный режим или "
                            "прикрепите свой снимок")
    return image, title


def _is_hidden_app(handle: int) -> bool:
    """Windows хранит закрытые приложения из магазина как невидимые окна."""
    cloaked = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(
        handle, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return bool(cloaked.value)
