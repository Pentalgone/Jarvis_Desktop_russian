"""Объясняет ошибки: что случилось и что с этим сделать."""

import errno
import socket
import sqlite3
import ssl

# Windows сообщает эти причины своими номерами.
FILE_IN_USE = {32, 33}
DISK_FULL = {39, 112}


def explain_problem(error: BaseException) -> str:
    """Возвращает причину и совет. Фраза продолжает предложение, поэтому начинается с маленькой."""
    if isinstance(error, (TimeoutError, socket.gaierror, ConnectionError, ssl.SSLError)):
        return "нет связи с интернетом или сайт не отвечает. Проверьте интернет и VPN"
    if isinstance(error, OSError):
        return _explain_file_problem(error)
    if isinstance(error, sqlite3.Error):
        return "память Джарвиса занята или повреждена. Перезапустите Джарвиса"
    if isinstance(error, MemoryError):
        return "не хватило оперативной памяти. Закройте лишние программы"
    if isinstance(error, UnicodeError):
        return "текст записан в неизвестной кодировке. Сохраните файл в UTF-8"
    # Название ошибки поможет найти причину в журнале.
    return f"внутри программы произошла ошибка {type(error).__name__}. Она записана в errors.log"


def _explain_file_problem(error: OSError) -> str:
    code = getattr(error, "winerror", None)
    if code in FILE_IN_USE:
        return "файл открыт в другой программе. Закройте её и повторите"
    if code in DISK_FULL or error.errno == errno.ENOSPC:
        return "на диске закончилось место. Освободите его и повторите"
    if isinstance(error, FileNotFoundError):
        return "файл или папка не найдены. Возможно, их переместили или удалили"
    if isinstance(error, PermissionError):
        return "Windows не дала доступ. Файл может быть открыт в другой программе или защищён"
    if isinstance(error, FileExistsError):
        return "файл с таким именем уже есть. Выберите другое имя"
    number = code or error.errno
    details = f", код {number}" if number else ""
    return f"Windows не смогла выполнить действие{details}. Причина записана в errors.log"
