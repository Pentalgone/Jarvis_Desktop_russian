"""Запуск скриптов, которые написал ИИ.

Скрипт получает права пользователя Windows, и надёжно ограничить его нельзя.
Поэтому весь код сначала показывается на экране, а запустить его можно только
с экрана: кнопкой или текстом. Голосом это сделать нельзя.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import psutil

TIMEOUT_SECONDS = 60
MAX_CODE_LENGTH = 8000
MAX_OUTPUT_BYTES = 24_000
# Эти сведения о системе нужны Python и Windows. Остальные скрипту не передаются.
PASSED_VARIABLES = (
    "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP",
    "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
)


class ScriptProblem(Exception):
    """Скрипт не запустился или не успел закончить работу."""


def find_runner() -> list[str]:
    """Возвращает начало команды, которая запускает скрипт."""
    if getattr(sys, "frozen", False):
        # Внутри готовой программы есть свой исполнитель, отдельный Python не нужен.
        runner = Path(sys.executable).with_name("script_runner.exe")
        if not runner.is_file():
            raise ScriptProblem("рядом с Джарвисом нет файла script_runner.exe")
        return [str(runner)]
    return [sys.executable.replace("pythonw.exe", "python.exe"), "-I", "-X", "utf8"]


def _stop(process: subprocess.Popen) -> None:
    """Останавливает скрипт и всё, что он успел запустить."""
    try:
        parent = psutil.Process(process.pid)
        running = [*parent.children(recursive=True), parent]
    except psutil.NoSuchProcess:
        return
    for item in running:
        try:
            item.kill()
        except psutil.NoSuchProcess:
            continue
    process.wait()


def run_script(code: str, folder: Path, timeout: float = TIMEOUT_SECONDS) -> str:
    """Запускает код в папке Джарвиса и возвращает то, что он вывел."""
    if not code.strip() or len(code) > MAX_CODE_LENGTH:
        raise ScriptProblem(f"код должен быть не пустым и не длиннее {MAX_CODE_LENGTH} символов")
    try:
        compile(code, "script.py", "exec")
    except (SyntaxError, ValueError) as error:
        raise ScriptProblem(f"в коде ошибка: {error}") from error

    runner = find_runner()
    folder.mkdir(parents=True, exist_ok=True)
    environment = {name: os.environ[name] for name in PASSED_VARIABLES if name in os.environ}
    with tempfile.TemporaryDirectory(prefix="jarvis-script-") as temporary:
        script, output_path = Path(temporary) / "script.py", Path(temporary) / "output.txt"
        script.write_text(code, encoding="utf-8")
        # Вывод идёт в файл: бесконечный текст не должен занять всю память Джарвиса.
        with output_path.open("wb") as output:
            process = subprocess.Popen(
                [*runner, str(script)], cwd=folder, env=environment,
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            try:
                return_code = process.wait(timeout)
            except subprocess.TimeoutExpired as error:
                _stop(process)
                raise ScriptProblem(f"скрипт не закончил за {timeout:g} секунд и остановлен") from error
        with output_path.open("rb") as output:
            text = output.read(MAX_OUTPUT_BYTES).decode("utf-8", errors="replace").strip()
    if return_code:
        raise ScriptProblem(f"скрипт завершился с ошибкой:\n{text[-2000:]}")
    return text or "Скрипт выполнен и ничего не вывел"
