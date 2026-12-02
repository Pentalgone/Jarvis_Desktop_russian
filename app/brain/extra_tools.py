"""Действия ИИ по группам: видео и звук, игры, учёба, дела и файлы.

Описания этих действий отправляются ИИ, только когда нужна их группа.
Так запросы короче, и ИИ отвечает быстрее.
"""

from dataclasses import replace
from datetime import datetime
from typing import Any, Callable

from app.actions.files import FileProblem
from app.actions.games import GAMES
from app.actions.media import MAX_SCENES, MediaProblem
from app.actions.pictures import PictureProblem
from app.actions.study import ALL_UNITS, StudyProblem
from app.actions.window_control import WindowProblem
from app.brain.agent import Tool, ToolFailure
from app.brain.picture_tools import PictureHelper, text_field
from app.memory.memory_store import EXPENSE_PERIODS, MemoryStore
from app.understanding.time_parser import parse_exact_when

PROBLEMS = (FileProblem, MediaProblem, PictureProblem, StudyProblem, WindowProblem)
MAX_NARRATION_LENGTH = 600
MAX_VOICEOVER_LENGTH = 5000
MAX_ANSWER_LENGTH = 600


def _explain(action: Callable[..., Any]) -> Callable[..., Any]:
    """Передаёт ИИ понятную причину, если действие не получилось."""
    def run(**arguments: Any) -> Any:
        try:
            return action(**arguments)
        except PROBLEMS as error:
            raise ToolFailure(str(error)) from error
    run.__wrapped__ = action
    return run


def _number(description: str = "") -> dict[str, str]:
    return {"type": "integer", **({"description": description} if description else {})}


def _texts(description: str = "") -> dict[str, Any]:
    details = {"description": description} if description else {}
    return {"type": "array", "items": {"type": "string"}, **details}


def _create_media_tools(computer: Any, helper: PictureHelper) -> list[Tool]:
    """Видео, звук и запись."""

    def create_video(title: str, scenes: list, narrate: bool = False, music: str = "") -> str:
        if not 1 <= len(scenes) <= MAX_SCENES or not all(isinstance(scene, dict) for scene in scenes):
            raise ValueError(f"нужно от 1 до {MAX_SCENES} сцен")
        used: set[str] = set()
        prepared, missing, credits = [], [], []
        for number, scene in enumerate(scenes, start=1):
            values = {
                name: scene[name] if isinstance(scene.get(name), str) else ""
                for name in ("text", "picture", "narration")
            }
            seconds = scene.get("seconds", 5)
            if type(seconds) is not int:
                raise ValueError("seconds должно быть целым числом")
            picture = helper.choose(values["picture"], used)
            if values["picture"].strip() and picture is None:
                missing.append(str(number))
            if picture and picture.credit:
                credits.append(picture.credit)
            narration = (values["narration"] or values["text"])[:MAX_NARRATION_LENGTH]
            prepared.append({
                "text": values["text"], "picture": picture.path if picture else None,
                "seconds": seconds, "narration": narration if narrate else "",
            })
        # По лицензиям авторов нужно указать и в ролике.
        path = computer.create_video(title, prepared, music, list(dict.fromkeys(credits)))
        notes = f"Видео «{path.name}» создано и открыто."
        if missing:
            notes += f" Картинки не нашлись для сцен {', '.join(missing)}, честно скажи об этом."
        return notes

    def get_video_frame(file: str, second: int) -> str:
        picture = computer.get_video_frame(file, second)
        computer.pictures.show(picture)
        return f"Кадр показан: {picture.id}"

    file = text_field("название файла из папки Джарвиса или полный путь из find_files")
    return [
        Tool("create_video", "Создать и открыть ролик или слайд-шоу из картинок с подписями, "
             "переходами, озвучкой и музыкой. Короткий текст без картинки станет заставкой. "
             "Авторов картинок программа укажет сама. Снять или нарисовать движущееся видео "
             "нельзя, честно скажи об этом", {
                 "title": text_field(),
                 "scenes": {"type": "array", "items": {"type": "object", "properties": {
                     "text": text_field("короткая подпись на экране"),
                     "picture": text_field("запрос фото на английском или имя вроде img1"),
                     "narration": text_field("что прочитать вслух, если это не подпись"),
                     "seconds": _number("от 1 до 30, обычно 5"),
                 }, "required": ["text"]}},
                 "narrate": {"type": "boolean", "description": "озвучить голосом"},
                 "music": text_field("файл с музыкой пользователя, если он его назвал"),
             }, create_video, optional=("narrate", "music"), changes=True, only_creates=True),
        Tool("cut_video", "Вырезать часть видео в новый файл. Исходный не изменится",
             {"file": file, "start": _number("секунда начала"), "end": _number("секунда конца")},
             computer.cut_video, changes=True, only_creates=True),
        Tool("join_videos", "Соединить несколько видео по порядку в новый файл",
             {"files": _texts()}, computer.join_videos, changes=True, only_creates=True),
        Tool("extract_audio", "Сохранить звук из видео в новый файл WAV", {"file": file},
             computer.extract_audio, changes=True, only_creates=True),
        Tool("get_video_frame", "Показать кадр из видео",
             {"file": file, "second": _number()}, get_video_frame, changes=True, only_creates=True),
        Tool("get_media_info", "Узнать длительность и размер видео или звука", {"file": file},
             computer.get_media_info),
        Tool("create_voiceover", "Прочитать текст голосом и сохранить в WAV",
             {"title": text_field(), "text": text_field()}, computer.create_voiceover,
             changes=True, only_creates=True),
        # Запись могла бы включить чужая команда, поэтому после чужого текста нужно разрешение.
        Tool("start_recording", "Начать запись экрана без звука или голоса с микрофона. Только если "
             "об этом прямо попросили", {
                 "what": text_field(enum=["screen", "voice"]),
                 "seconds": _number("длительность, если её назвали. Запись закончится сама"),
             }, computer.start_recording, optional=("seconds",), changes=True, is_risky=True,
             is_private=True),
        Tool("stop_recording", "Закончить запись и сохранить файл", {}, computer.stop_recording,
             changes=True, only_creates=True, is_private=True),
    ]


def _create_game_tools(
    computer: Any, helper: PictureHelper, get_brain: Callable[[], Any | None],
) -> list[Tool]:
    """Игры и подсказки по снимку экрана."""

    def look_at_screen(question: str, window: str = "") -> str:
        brain = get_brain()
        if brain is None or not getattr(brain, "can_use_pictures", False):
            # Без GigaChat снимок не понадобится, поэтому даже не делаем его.
            raise ToolFailure("рассматривать экран умеет только GigaChat, а его ключа нет")
        picture = computer.capture_window(window)
        # Пользователь всегда видит, какой снимок отправлен.
        computer.pictures.show(picture)
        return f"Снимок {picture.id} показан пользователю. {helper.look(picture.id, question)}"

    return [
        Tool("open_game", "Открыть игру: " + ", ".join(
            f"{name} — {title.lower()}" for name, title in GAMES.items()),
             {"game": text_field(enum=list(GAMES))}, computer.open_game, changes=True,
             only_creates=True),
        Tool("look_at_screen", "Сделать снимок окна игры или программы и рассмотреть его, чтобы "
             "подсказать, что делать. Снимок отправится в GigaChat. Только если попросили помочь "
             "с тем, что сейчас на экране", {
                 "question": text_field("что именно понять по снимку"),
                 "window": text_field("название окна, если пользователь его назвал"),
             }, look_at_screen, optional=("window",), returns_untrusted=True, is_private=True,
             is_risky=True,
             confirmation=lambda data: "сделать снимок окна и отправить его в GigaChat?"),
    ]


def _create_study_tools(computer: Any) -> list[Tool]:
    """Графики, единицы измерения, тренажёр и таймер."""

    def plot_functions(formulas: list, start: int = -10, end: int = 10) -> str:
        if not all(isinstance(formula, str) for formula in formulas):
            raise ValueError("формулы должны быть текстом")
        picture = computer.plot_functions(formulas, start, end)
        computer.pictures.show(picture)
        return f"График показан: {picture.id}. Его можно вставить в документ или презентацию"

    return [
        Tool("plot_functions", "Построить точные графики функций от x, например x^2 - 4 или 2sin(x)",
             {"formulas": _texts("от 1 до 5"), "start": _number("начало по x"), "end": _number()},
             plot_functions, optional=("start", "end"), changes=True, only_creates=True),
        Tool("convert_units", "Точно перевести единицы измерения", {
            "value": text_field("число"), "source": text_field(enum=ALL_UNITS),
            "target": text_field(enum=ALL_UNITS),
        }, computer.convert_units),
        Tool("create_trainer", "Создать тренажёр, где нужно самому написать ответ: перевод слова, "
             "дату или термин", {
                 "title": text_field(),
                 "items": {"type": "array", "items": {"type": "object", "properties": {
                     "question": text_field(),
                     "answers": _texts("все правильные варианты"),
                 }, "required": ["question", "answers"]}},
             }, computer.create_trainer, changes=True, only_creates=True),
        Tool("open_pomodoro", "Открыть таймер для учёбы: 25 минут работы и 5 минут отдыха", {},
             computer.open_pomodoro, changes=True, only_creates=True),
    ]


def _create_task_tools(
    computer: Any, memory: MemoryStore, get_time: Callable[[], datetime],
) -> list[Tool]:
    """Список дел, расходы и календарь."""

    def parse_moment(when: str) -> datetime:
        moment = parse_exact_when(when, get_time())
        if moment is None:
            raise ValueError("время непонятно, передай его в виде ДД.ММ.ГГГГ ЧЧ:ММ")
        return moment

    def add_tasks(tasks: list) -> str:
        texts = [task.strip() for task in tasks if isinstance(task, str) and task.strip()]
        if not texts:
            raise ValueError("нужен хотя бы один пункт")
        for text in texts[:30]:
            memory.add_task(text, get_time())
        return f"Добавлено дел: {len(texts[:30])}"

    def show_todo() -> list[dict[str, Any]]:
        return [{"id": task.id, "text": task.text, "done": task.is_done} for task in memory.list_tasks()]

    def complete_task(task: int, done: bool = True) -> str:
        if not memory.set_task_done(task, done):
            raise ToolFailure("такого дела нет, сначала посмотри список")
        return "Отмечено выполненным" if done else "Снова не выполнено"

    def add_expense(amount: str, category: str, note: str = "") -> str:
        try:
            value = round(float(amount.replace(" ", "").replace(",", ".")), 2)
        except ValueError as error:
            raise ValueError("сумма должна быть числом") from error
        if not 0 < value <= 1_000_000_000 or not category.strip():
            raise ValueError("нужны положительная сумма и категория")
        memory.add_expense(value, category.strip().lower()[:50], note.strip()[:200], get_time())
        return f"Записано: {value:.2f}, {category}"

    def show_expenses(period: str = "month") -> dict[str, Any]:
        totals = memory.sum_expenses(period, get_time())
        return {"всего": round(sum(totals.values()), 2), "по категориям": totals}

    def create_calendar_event(title: str, when: str, minutes: int = 60, place: str = "") -> str:
        return computer.create_calendar_event(title, parse_moment(when), minutes, place)

    return [
        Tool("add_tasks", "Добавить пункты в список дел", {"tasks": _texts()}, add_tasks,
             changes=True, only_creates=True, is_private=True),
        Tool("show_todo", "Показать список дел с номерами id", {}, show_todo, is_private=True),
        Tool("complete_task", "Отметить дело выполненным или вернуть его",
             {"task": _number("id из show_todo"), "done": {"type": "boolean"}}, complete_task,
             optional=("done",), changes=True, only_creates=True, is_private=True),
        Tool("add_expense", "Записать расход. Это только заметка, деньги не переводятся", {
            "amount": text_field("сумма"), "category": text_field("например еда"),
            "note": text_field(),
        }, add_expense, optional=("note",), changes=True, only_creates=True, is_private=True),
        Tool("show_expenses", "Показать расходы по категориям",
             {"period": text_field(enum=list(EXPENSE_PERIODS))}, show_expenses,
             optional=("period",), is_private=True),
        Tool("create_calendar_event", "Создать событие и открыть его в календаре. Сохраняет его "
             "сам пользователь", {
                 "title": text_field(),
                 "when": text_field("например: 05.12.2026 18:30 или завтра в 18:30"),
                 "minutes": _number("длительность"), "place": text_field(),
             }, create_calendar_event, optional=("minutes", "place"), changes=True,
             only_creates=True),
    ]


def _create_file_tools(computer: Any) -> list[Tool]:
    """Файлы PDF и поиск одинаковых файлов."""

    path = text_field("полный путь из find_files")
    return [
        Tool("merge_pdfs", "Объединить несколько PDF по порядку в новый файл",
             {"paths": _texts("полные пути из find_files"), "name": text_field()},
             computer.merge_pdfs, changes=True, is_private=True),
        Tool("extract_pdf_pages", "Сохранить выбранные страницы PDF в новый файл",
             {"path": path, "pages": text_field("например 1-3, 5")},
             computer.extract_pdf_pages, changes=True, is_private=True),
        Tool("find_duplicates", "Найти в папке файлы с одинаковым содержимым. Ничего не удаляет",
             {"path": path}, computer.find_duplicates, returns_untrusted=True, is_private=True),
    ]


def create_extra_tools(
    computer: Any, memory: MemoryStore, get_time: Callable[[], datetime],
    get_brain: Callable[[], Any | None],
) -> list[Tool]:
    """Собирает действия и отмечает, к какой группе из TOOL_GROUPS они относятся."""
    helper = PictureHelper(computer, get_brain)
    groups = {
        "media": _create_media_tools(computer, helper),
        "games": _create_game_tools(computer, helper, get_brain),
        "study": _create_study_tools(computer),
        "tasks": _create_task_tools(computer, memory, get_time),
        "files": _create_file_tools(computer),
    }
    return [
        replace(tool, run=_explain(tool.run), group=group)
        for group, tools in groups.items() for tool in tools
    ]
