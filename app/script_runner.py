"""Запускает скрипт в собранной программе, если на компьютере нет Python.

При сборке из этого файла получается script_runner.exe. Он лежит рядом с jarvis.exe,
поэтому ошибка в скрипте не закроет Джарвиса.
"""

import runpy
import sys


def main() -> int:
    """Выполняет файл, путь к которому передан первым параметром."""
    if len(sys.argv) != 2:
        return 2
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    # Скрипт не должен видеть лишних параметров запуска.
    sys.argv = sys.argv[1:]
    runpy.run_path(sys.argv[0], run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
