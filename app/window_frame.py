"""Своя рамка окна: перетаскивание, размер, свернуть, развернуть и закрыть.

Окно создаётся без стандартной рамки Windows, а полосу сверху рисует страница.
Перетаскивание и изменение размера отдаём самой Windows: так работают прилипание
к краям экрана (Snap) и привычные курсоры.
"""

import ctypes
import logging
from ctypes import wintypes
from typing import Any, Callable

logger = logging.getLogger(__name__)

WM_SYSCOMMAND = 0x0112
SC_MOVE = 0xF010
SC_SIZE = 0xF000
HTCAPTION = 2
# Добавка к SC_SIZE для каждого края и угла.
EDGES = {
    "left": 1, "right": 2, "top": 3, "top-left": 4, "top-right": 5,
    "bottom": 6, "bottom-left": 7, "bottom-right": 8,
}
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2
MONITOR_DEFAULTTONEAREST = 2

user32 = ctypes.windll.user32


class MonitorInfo(ctypes.Structure):
    """Размеры экрана и его рабочей области без панели задач."""

    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class WindowFrame:
    """Команды полосы окна. get_window возвращает окно pywebview или None."""

    def __init__(self, get_window: Callable[[], Any]) -> None:
        self._get_window = get_window
        # Размер и место окна до разворота: без рамки Windows их не помнит.
        self._restore_rect: tuple[int, int, int, int] | None = None

    def _handle(self) -> int | None:
        window = self._get_window()
        native = getattr(window, "native", None)
        return native.Handle.ToInt32() if native is not None else None

    def round_corners(self) -> None:
        """В Windows 11 углы окна без рамки становятся скруглёнными, как у обычных окон."""
        handle = self._handle()
        if handle:
            value = ctypes.c_int(DWMWCP_ROUND)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                handle, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(value), ctypes.sizeof(value))

    def drag(self) -> None:
        """Начинает перетаскивание окна, пока кнопка мыши нажата."""
        handle = self._handle()
        if handle:
            # Развёрнутое окно, которое потащили, снова считается обычным.
            self._restore_rect = None
            user32.ReleaseCapture()
            user32.PostMessageW(handle, WM_SYSCOMMAND, SC_MOVE | HTCAPTION, 0)

    def resize(self, edge: str) -> None:
        """Начинает менять размер окна за край или угол."""
        handle = self._handle()
        if handle and edge in EDGES and not self.is_maximized():
            user32.ReleaseCapture()
            user32.PostMessageW(handle, WM_SYSCOMMAND, SC_SIZE + EDGES[edge], 0)

    def minimize(self) -> None:
        """Сворачивает окно."""
        window = self._get_window()
        if window:
            window.minimize()

    def close(self) -> None:
        """Закрывает окно."""
        window = self._get_window()
        if window:
            window.destroy()

    def is_maximized(self) -> bool:
        """Развёрнуто ли окно на весь экран."""
        return self._restore_rect is not None

    def toggle_maximize(self) -> bool:
        """Разворачивает окно на рабочую область экрана, не закрывая панель задач."""
        handle = self._handle()
        if not handle:
            return False
        rect = wintypes.RECT()
        if self._restore_rect:
            left, top, width, height = self._restore_rect
            self._restore_rect = None
        else:
            user32.GetWindowRect(handle, ctypes.byref(rect))
            self._restore_rect = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
            info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
            user32.GetMonitorInfoW(user32.MonitorFromWindow(handle, MONITOR_DEFAULTTONEAREST),
                                   ctypes.byref(info))
            work = info.rcWork
            left, top = work.left, work.top
            width, height = work.right - work.left, work.bottom - work.top
        user32.SetWindowPos(handle, 0, left, top, width, height, 0x0004 | 0x0010)
        return self.is_maximized()
