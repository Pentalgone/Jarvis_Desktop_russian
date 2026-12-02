"""Настройки Windows, яркость экрана и программы, которым нужно много памяти."""

import os

import psutil

BYTES_IN_MEGABYTE = 1024 ** 2
MAX_PROGRAMS = 7

# Открываем только разделы из списка: через другие ссылки можно запустить программу.
SETTINGS_PAGES = {
    "wifi": "ms-settings:network-wifi", "internet": "ms-settings:network-status",
    "vpn": "ms-settings:network-vpn", "bluetooth": "ms-settings:bluetooth",
    "display": "ms-settings:display", "night_light": "ms-settings:nightlight",
    "sound": "ms-settings:sound", "microphone": "ms-settings:privacy-microphone",
    "notifications": "ms-settings:notifications", "battery": "ms-settings:batterysaver",
    "storage": "ms-settings:storagesense", "apps": "ms-settings:appsfeatures",
    "startup": "ms-settings:startupapps", "wallpaper": "ms-settings:personalization-background",
    "keyboard": "ms-settings:typing", "mouse": "ms-settings:mousetouchpad",
    "language": "ms-settings:regionlanguage", "time": "ms-settings:dateandtime",
    "update": "ms-settings:windowsupdate", "printers": "ms-settings:printers",
}


class SettingsProblem(Exception):
    """Эту настройку изменить не получилось."""


def open_settings(page: str) -> None:
    """Открывает раздел настроек Windows из разрешённого списка."""
    if page not in SETTINGS_PAGES:
        raise SettingsProblem("такого раздела настроек нет")
    os.startfile(SETTINGS_PAGES[page])


def set_brightness(level: int) -> None:
    """Меняет яркость встроенного экрана. Обычные мониторы этого не поддерживают."""
    if not 0 <= level <= 100:
        raise SettingsProblem("яркость должна быть от 0 до 100")
    import pythoncom
    from win32com.client import GetObject

    pythoncom.CoInitialize()
    service = screens = None
    try:
        service = GetObject(r"winmgmts:\\.\root\wmi")
        screens = list(service.InstancesOf("WmiMonitorBrightnessMethods"))
        for screen in screens:
            # Первый параметр — за сколько секунд яркость плавно изменится.
            screen.WmiSetBrightness(1, level)
        is_changed = bool(screens)
    except pythoncom.com_error:
        is_changed = False
    finally:
        service = screens = screen = None
        pythoncom.CoUninitialize()
    if not is_changed:
        raise SettingsProblem("этот монитор не позволяет менять яркость из Windows, "
                              "используйте кнопки на нём")


def list_heavy_programs() -> list[str]:
    """Складывает память всех процессов одной программы и показывает самые большие."""
    usage: dict[str, int] = {}
    for process in psutil.process_iter(["name", "memory_info"]):
        memory = process.info["memory_info"]
        if memory and process.info["name"]:
            usage[process.info["name"]] = usage.get(process.info["name"], 0) + memory.rss
    largest = sorted(usage.items(), key=lambda item: item[1], reverse=True)[:MAX_PROGRAMS]
    return [f"{name}: {size / BYTES_IN_MEGABYTE:.0f} МБ" for name, size in largest]
