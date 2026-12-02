"""Собирает архив для отправки: программу, исходный код и инструкцию.

Сначала нужно запустить build_exe.bat. Потом эту программу:
python tools/create_release.py Фамилия_Имя_Возраст_Десктоп
"""

import re
import sys
import zipfile
from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parent.parent
# Только эти файлы и папки входят в исходный код. Поэтому ключ, записи голоса
# и личные файлы не попадут в него случайно.
SOURCE_ITEMS = (
    "app", "certificates", "docs", "examples", "tests", "tools", "user_interface", ".gitignore",
    "README.md",
    "build_exe.bat", "install_jarvis_voice.bat", "jarvis.spec", "main.py", "pytest.ini",
    "requirements.txt", "start_jarvis.bat",
)
SKIPPED_FOLDERS = {"__pycache__", ".pytest_cache"}
REQUIRED_FILES = ("jarvis.exe", "script_runner.exe", "_internal/shared_key/gigachat_key.txt")
RELEASE_NAME = re.compile(r"[\w-]{1,100}")
INSTRUCTION_NAME = "КАК_ЗАПУСТИТЬ.txt"
INSTRUCTION = """Джарвис — голосовой помощник для Windows 10 и 11 (64 бита).

1. Распакуйте архив целиком. Запускать программу прямо из архива нельзя.
2. Откройте папку jarvis и запустите jarvis.exe. После первого запуска на рабочем
   столе и в меню «Пуск» появится ярлык «Джарвис»: дальше запускайте его.
3. Если Windows покажет предупреждение, нажмите «Подробнее» и «Выполнить в любом
   случае». Оно появляется, потому что у программы нет платной цифровой подписи.

Python и ключ ИИ не нужны. Для ответов ИИ нужен интернет. Без него работают простые
команды и игры. Если с VPN нет связи с GigaChat, выключите VPN.
Если несколько человек напишут ИИ одновременно, ответ может прийти позже.

Писать можно в строку внизу окна. Чтобы говорить голосом, нажмите кнопку микрофона
(по умолчанию он выключен) и начните фразу со слова «Джарвис», например:
«Джарвис, который час?»

Простые команды — выполняются сразу:
- Открой ютуб / Открой вконтакте
- Открой блокнот / Открой калькулятор
- Открой телеграм (если его нет на компьютере, откроется веб-версия)
- Найди в интернете рецепт блинов
- Найди на ютубе видео про чёрные дыры
- Сделай громкость 30 / Сделай громче / Сделай тише / Выключи звук
- Поставь на паузу / Следующий трек
- Который час? / Какое сегодня число?
- Сколько будет 25 умножить на 4?
- Какая погода в Москве?
- Напомни через 10 минут сделать перерыв
- Запиши заметку купить хлеб / Покажи заметки
- Состояние системы
- Подбрось монетку / Расскажи шутку

Большие задачи — их выполняет ИИ, нужен интернет:
- Сделай презентацию про вулканы на 5 слайдов с картинками
- Напиши реферат про Байкал с картинками и источниками
- Сделай таблицу оценок с диаграммой
- Построй график x^2 - 4
- Сделай тест из 5 вопросов по теме «Клетка»
- Нарисуй рыжего кота в скафандре
- Сделай ролик про Сатурн с озвучкой
- Что изображено на этой фотографии? (сначала перетащите фото в окно)
- Давай сыграем в шахматы

Агента и его голос можно сменить кнопкой внизу слева, тему оформления — в Настройках.

Обзор с примерами лежит в файле source\\README.md, все подробности — в source\\docs\\guide.md.
Код лежит в папке source, примеры работ Джарвиса — в source\\examples.
"""


def list_files(folder: Path) -> list[Path]:
    """Возвращает файлы папки без временных файлов Python."""
    return sorted(
        path for path in folder.rglob("*")
        if path.is_file() and not SKIPPED_FOLDERS & set(path.relative_to(folder).parts)
    )


def list_source(project_folder: Path) -> list[Path]:
    """Возвращает файлы исходного кода из разрешённого списка."""
    found = []
    for name in SOURCE_ITEMS:
        path = project_folder / name
        if path.is_dir():
            found += list_files(path)
        elif path.is_file():
            found.append(path)
    return found


def create_release(name: str, project_folder: Path = PROJECT_FOLDER) -> Path:
    """Создаёт архив. Готовый архив с таким же названием не заменяет."""
    if not RELEASE_NAME.fullmatch(name):
        raise ValueError("в названии могут быть только буквы, цифры, дефис и _")
    program = project_folder / "dist" / "jarvis"
    missing = [item for item in REQUIRED_FILES if not (program / item).is_file()]
    if missing:
        raise ValueError(f"сначала соберите программу, не хватает: {', '.join(missing)}")
    target = project_folder / "dist" / f"{name}.zip"
    # Режим "x" не даёт случайно заменить уже готовый архив.
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as archive:
        # С меткой BOM русский текст правильно откроется и в старом Блокноте.
        archive.writestr(INSTRUCTION_NAME, INSTRUCTION.replace("\n", "\r\n").encode("utf-8-sig"))
        for path in list_files(program):
            archive.write(path, Path("jarvis") / path.relative_to(program))
        for path in list_source(project_folder):
            archive.write(path, Path("source") / path.relative_to(project_folder))
    return target


def main() -> None:
    """Создаёт архив с названием, которое передано первым параметром."""
    if len(sys.argv) != 2:
        sys.exit("Укажите название архива: Фамилия_Имя_Возраст_Десктоп")
    try:
        target = create_release(sys.argv[1])
    except (OSError, ValueError) as error:
        sys.exit(f"Архив не создан: {error}")
    print(f"Готово: {target}, {target.stat().st_size / 2**20:.0f} МБ")


if __name__ == "__main__":
    main()
