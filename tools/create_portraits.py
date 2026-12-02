"""Снимает портреты всех 3D-роботов для окна Джарвиса.

Запуск: python tools/create_portraits.py
Запускайте после изменения моделей или цветов роботов.
"""

import base64
import sys
import threading
from pathlib import Path

import webview

INTERFACE = Path(__file__).resolve().parent.parent / "user_interface"
TARGET_FOLDER = INTERFACE / "images" / "agents"
AGENTS = (
    "recordings", "jarvis_deep", "jarvis_radio", "dmitri", "ruslan", "irina", "clone",
)
LIMIT_SECONDS = 60


def draw_portrait(window: webview.Window, agent: str) -> bytes:
    """Просит страницу нарисовать робота и возвращает готовую картинку."""
    answer: list[str] = []
    is_ready = threading.Event()

    def save(address: str) -> None:
        answer.append(address)
        is_ready.set()

    window.evaluate_js(
        f"import('./js/scene/portrait_scene.js').then((scene) => scene.drawPortrait('{agent}'))",
        save)
    if not is_ready.wait(LIMIT_SECONDS) or not str(answer[0]).startswith("data:image/webp"):
        raise RuntimeError(f"Не удалось нарисовать портрет: {agent}")
    return base64.b64decode(answer[0].split(",", 1)[1])


def create_portraits(window: webview.Window, errors: list[str]) -> None:
    """Сохраняет все портреты и закрывает окно."""
    try:
        TARGET_FOLDER.mkdir(parents=True, exist_ok=True)
        for agent in AGENTS:
            picture = draw_portrait(window, agent)
            (TARGET_FOLDER / f"{agent}.webp").write_bytes(picture)
            print(f"{agent}: {len(picture) // 1024} КБ", flush=True)
    except (RuntimeError, OSError) as error:
        errors.append(str(error))
    finally:
        window.destroy()


def main() -> None:
    """Открывает скрытое окно и снимает в нём роботов."""
    errors: list[str] = []
    page = webview.create_window("Портреты", str(INTERFACE / "index.html"), hidden=True)
    webview.start(create_portraits, (page, errors))
    if errors:
        sys.exit(errors[0])


if __name__ == "__main__":
    main()
