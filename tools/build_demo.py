"""Собирает демо-версию окна для браузера: demo/index.html.

Страница — это настоящее окно Джарвиса из user_interface. Отличие одно: перед
программой окна подключается demo/demo_api.js, который отвечает вместо Python.
Запускать после изменения user_interface/index.html:

    python tools/build_demo.py

Демо работает на GitHub Pages: Settings → Pages → Deploy from a branch → main, папка / (root).
"""

from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parent.parent
SOURCE_PAGE = PROJECT_FOLDER / "user_interface" / "index.html"
DEMO_PAGE = PROJECT_FOLDER / "demo" / "index.html"
# Все пути окна считаются от папки user_interface, как в настоящей программе.
BASE_TAG = '<base href="../user_interface/">'
DEMO_SCRIPT = '<script src="../demo/demo_api.js"></script>'
APP_SCRIPT = '<script type="module" src="js/app.js"></script>'


def build_demo_page(source: str) -> str:
    """Добавляет к странице окна базовый адрес и демо-ответы вместо Python."""
    if "<head>" not in source or APP_SCRIPT not in source:
        raise ValueError("В странице окна не нашлось <head> или подключения js/app.js")
    page = source.replace("<head>", f"<head>\n  {BASE_TAG}", 1)
    page = page.replace("<title>Джарвис</title>", "<title>Джарвис — демо в браузере</title>", 1)
    return page.replace(APP_SCRIPT, f"{DEMO_SCRIPT}\n  {APP_SCRIPT}", 1)


def main() -> None:
    """Пишет demo/index.html по текущей странице окна."""
    DEMO_PAGE.write_text(build_demo_page(SOURCE_PAGE.read_text(encoding="utf-8")), encoding="utf-8")
    print("Демо-страница готова:", DEMO_PAGE)


if __name__ == "__main__":
    main()
