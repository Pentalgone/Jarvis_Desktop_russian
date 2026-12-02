"""Защита компьютера: тесты не могут открывать программы, файлы и сайты.

Pytest загружает этот файл раньше остальных. Поэтому запрет действует и там,
где функция открытия запоминается ещё при загрузке модуля.
"""

import os
import subprocess
from pathlib import Path

import pytest
import win32com.client
from win32com.client import dynamic

attempts: list[str] = []
_RealPopen = subprocess.Popen


def _block(name: str):
    def blocked(*arguments, **options):
        # Код программы может перехватить ошибку и пойти другим путём. Поэтому
        # попытку записываем, и тест всё равно не пройдёт.
        attempts.append(f"{name}: {arguments[:1]}")
        raise OSError(f"Тестам запрещено открывать программы: {name}")
    return blocked


class SafePopen(_RealPopen):
    """Запускает только Python: он нужен для проверки скриптов и клона голоса."""

    def __init__(self, args, *other, **options):
        program = args if isinstance(args, (str, os.PathLike)) else args[0]
        if not Path(os.fspath(program)).name.lower().startswith("python"):
            _block("Popen")(program)
        super().__init__(args, *other, **options)


os.startfile = _block("startfile")
subprocess.Popen = SafePopen
dynamic.Dispatch = _block("Office")
win32com.client.Dispatch = _block("Office")
win32com.client.GetActiveObject = _block("Office")


@pytest.fixture(autouse=True)
def computer_is_protected():
    """Не даёт тесту пройти, если он пытался что-нибудь открыть."""
    attempts.clear()
    yield
    assert not attempts, f"тест пытался открыть программу: {attempts}"
