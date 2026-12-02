"""Действия ИИ для учёбы, творчества, порядка в файлах и настройки компьютера."""

import random
from dataclasses import replace
from typing import Any, Callable

from app.actions.file_tools import PICTURE_FORMATS
from app.actions.files import FileProblem
from app.actions.knowledge import KnowledgeProblem
from app.actions.pictures import PictureProblem
from app.actions.scripts import ScriptProblem
from app.actions.system_settings import SETTINGS_PAGES, SettingsProblem
from app.actions.weather import WeatherError
from app.brain.agent import Tool, ToolFailure
from app.brain.picture_tools import text_field

KNOWN_PROBLEMS = (
    FileProblem, KnowledgeProblem, PictureProblem, ScriptProblem, SettingsProblem, WeatherError,
)
MAX_OPTIONS = 100


def _explain(action: Callable[..., Any]) -> Callable[..., Any]:
    """Передаёт ИИ понятную причину, если действие не получилось."""
    def run(**arguments: Any) -> Any:
        try:
            return action(**arguments)
        except KNOWN_PROBLEMS as error:
            raise ToolFailure(str(error)) from error
    # По исходной функции тесты сверяют названия параметров.
    run.__wrapped__ = action
    return run


def _integer(description: str) -> dict[str, str]:
    return {"type": "integer", "description": description}


def _list_of(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "array", "items": {
        "type": "object", "properties": properties, "required": required,
    }}


def _create_research_tools(computer: Any) -> list[Tool]:
    """Сведения, новости, курсы и прогноз."""

    return [
        Tool("research", "Найти подробные сведения для презентации, реферата или ответа. Возвращает "
             "статьи Википедии и ссылки на них. Укажи эти ссылки как источники в реферате",
             {"query": text_field("короткое название темы"), "language": text_field(enum=["ru", "en"])},
             computer.research, optional=("language",), returns_untrusted=True),
        Tool("get_news", "Прочитать свежие новости, можно по теме. Ссылки есть в ответе",
             {"topic": text_field("одно-два слова")}, computer.get_news, optional=("topic",),
             returns_untrusted=True),
        Tool("get_currency", "Узнать курс рубля по данным Банка России. Пересчитывай через calculate",
             {"code": text_field("например USD")}, computer.get_currency, optional=("code",)),
        Tool("get_forecast", "Узнать прогноз погоды на несколько дней", {
            "city": text_field(), "days": _integer("от 1 до 7"),
        }, computer.get_forecast, optional=("days",)),
    ]


def _create_study_tools(computer: Any) -> list[Tool]:
    """Тесты, карточки, сайты и QR-коды."""

    def create_qr(text: str) -> str:
        picture = computer.create_qr(text)
        computer.pictures.show(picture)
        return f"QR-код показан: {picture.id}"

    def add_picture_file(path: str) -> str:
        picture = computer.add_picture_file(path)
        computer.pictures.show(picture)
        return f"Картинка показана: {picture.id}"

    def choose_random(options: list) -> str:
        are_texts = all(isinstance(option, str) for option in options)
        if not 1 <= len(options) <= MAX_OPTIONS or not are_texts:
            raise ValueError("нужен список текстовых вариантов")
        return random.choice(options)

    path = text_field("полный путь из find_files")
    return [
        Tool("create_quiz", "Создать и открыть тест, который сам проверяет ответы. Подходит и для "
             "викторины", {
                 "title": text_field(),
                 "questions": _list_of({
                     "question": text_field(), "options": {"type": "array", "items": {"type": "string"}},
                     "answer": _integer("номер верного варианта, начиная с 1"),
                     "explanation": text_field("почему это верно"),
                 }, ["question", "options", "answer"]),
             }, computer.create_quiz, changes=True, only_creates=True),
        Tool("create_flashcards", "Создать и открыть карточки для запоминания", {
            "title": text_field(),
            "cards": _list_of({"front": text_field(), "back": text_field()}, ["front", "back"]),
        }, computer.create_flashcards, changes=True, only_creates=True),
        Tool("create_web_page", "Создать и открыть сайт, игру или калькулятор на одной странице. Весь "
             "HTML, CSS и JavaScript пиши в html. Загружать что-либо из интернета страница не может",
             {"title": text_field(), "html": text_field()}, computer.create_web_page, changes=True,
             only_creates=True),
        Tool("create_qr", "Создать QR-код с текстом или ссылкой", {"text": text_field()}, create_qr,
             changes=True, only_creates=True),
        Tool("add_picture_file", "Взять картинку из файла на компьютере, чтобы работать с ней",
             {"path": path}, add_picture_file, changes=True, is_private=True),
        Tool("choose_random", "Случайно выбрать один вариант из списка",
             {"options": {"type": "array", "items": {"type": "string"}}}, choose_random),
    ]


def _create_file_tools(computer: Any) -> list[Tool]:
    """Архивы, другие форматы и сортировка."""

    def ask_about_sorting(data: dict[str, Any]) -> str:
        try:
            return f"разложить файлы по папкам? {computer.describe_sorting(data['path'])}"
        except (FileProblem, OSError):
            # Само действие потом объяснит, почему эту папку разобрать нельзя.
            return "разложить файлы этой папки по типам?"

    path = text_field("полный путь из find_files")
    return [
        Tool("create_archive", "Собрать файлы и папки в ZIP-архив", {
            "paths": {"type": "array", "items": {"type": "string"}}, "name": text_field(),
        }, computer.create_archive, changes=True, is_private=True),
        Tool("extract_archive", "Распаковать ZIP в новую папку", {"path": path},
             computer.extract_archive, changes=True, is_private=True, is_risky=True),
        Tool("convert_file", "Создать копию файла в другом формате. Документы, таблицы и презентации "
             "можно сохранить в PDF, картинки — в любой из форматов",
             {"path": path, "new_format": text_field(enum=list(PICTURE_FORMATS))},
             computer.convert_file, changes=True, is_private=True),
        Tool("sort_folder", "Разложить файлы в папке по типам. Это можно отменить", {"path": path},
             computer.sort_folder, changes=True, is_private=True, is_risky=True,
             confirmation=ask_about_sorting),
        Tool("undo_sorting", "Вернуть файлы на места после последней сортировки", {},
             computer.undo_sorting, changes=True, is_private=True),
    ]


def _create_system_tools(computer: Any) -> list[Tool]:
    """Настройки Windows и свои скрипты."""

    return [
        Tool("set_brightness", "Установить яркость экрана ноутбука от 0 до 100",
             {"level": _integer("")}, computer.set_brightness, changes=True),
        Tool("open_settings", "Открыть раздел настроек Windows",
             {"page": text_field(enum=list(SETTINGS_PAGES))}, computer.open_settings, changes=True),
        Tool("list_heavy_programs", "Показать программы, которые занимают больше всего памяти", {},
             computer.list_heavy_programs, is_private=True),
        Tool("run_script", "Выполнить задачу, для которой нет готового действия, скриптом на Python. "
             "Сначала проверь, нет ли подходящего действия. Используй только стандартную библиотеку, "
             "выводи результат через print, не удаляй и не заменяй файлы, если об этом не просили. "
             "Скрипт должен закончить работу за 60 секунд. Он запускается в папке scripts "
             "внутри папки Джарвиса, поэтому папка Джарвиса — это os.path.dirname(os.getcwd())", {
                 "purpose": text_field("что именно сделает скрипт, какие файлы и сайты затронет"),
                 "code": text_field(),
             }, computer.run_script, changes=True, is_private=True, returns_untrusted=True,
             confirmation=lambda data: f"запустить скрипт? По словам ИИ, он сделает это: "
                                       f"{data['purpose'].strip(' .')}. "
                                       "Скрипт получит доступ к вашим файлам и интернету. "
                                       "Запускайте, только если понимаете код",
             details=lambda data: data["code"], screen_only=True, always_asks=True),
    ]


def create_more_tools(computer: Any) -> list[Tool]:
    """Собирает действия для поиска сведений, учёбы, файлов и Windows."""
    tools = [
        *_create_research_tools(computer),
        *_create_study_tools(computer),
        *_create_file_tools(computer),
        *_create_system_tools(computer),
    ]
    return [replace(tool, run=_explain(tool.run)) for tool in tools]
