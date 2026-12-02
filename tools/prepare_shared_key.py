"""Кладёт ключ GigaChat из текстового файла в программу. Сам ключ не печатает.

Запуск: python tools/prepare_shared_key.py "путь к файлу с ключом.txt"
"""

import sys
from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_FOLDER))

from app.settings import extract_api_key  # noqa: E402
from app.shared_key import SHARED_KEY_FILE  # noqa: E402


def prepare_shared_key(source: Path, project_folder: Path = PROJECT_FOLDER) -> Path:
    """Находит в файле один ключ GigaChat и сохраняет его отдельно от пояснений."""
    api_key = extract_api_key(source.read_text(encoding="utf-8-sig"), "gigachat")
    target = project_folder / SHARED_KEY_FILE
    target.parent.mkdir(exist_ok=True)
    target.write_text(api_key, encoding="ascii")
    return target


def main() -> None:
    """Готовит общий ключ и сообщает результат, не показывая сам ключ."""
    if len(sys.argv) != 2:
        sys.exit("Укажите файл, в котором лежит ключ GigaChat.")
    try:
        print(f"Готово: {prepare_shared_key(Path(sys.argv[1]))}")
    except (OSError, ValueError) as error:
        sys.exit(f"Ключ не добавлен: {error}")


if __name__ == "__main__":
    main()
