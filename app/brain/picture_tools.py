"""Действия ИИ с картинками, презентациями и документами."""

import io
from dataclasses import dataclass
from typing import Any, Callable

from PIL import Image

from app.actions.document_editor import check_changes
from app.actions.files import FileProblem
from app.actions.office_documents import PICTURE_LINE, DocumentResult
from app.actions.pictures import EDITS, Picture, PictureProblem
from app.actions.slides import DEFAULT_THEME, THEMES, Slide
from app.brain.agent import Tool, ToolFailure
from app.brain.cloud_brain import BrainError

MAX_SLIDES = 20
MAX_FOUND_PICTURES = 6
DEFAULT_FOUND_PICTURES = 3
PHOTO_QUERY_HINT = (
    "2–4 английских слова о предмете, который видно на фото. Не абстрактное понятие: "
    "не «digital security», а «padlock laptop». Для человека только имя и фамилия: "
    "«Yuri Gagarin», без профессии"
)
MAX_DOCUMENT_PICTURES = 10
MAX_DESCRIPTION_LENGTH = 1000
DRAWN_CREDIT = "Изображение создано нейросетью GigaChat"


def text_field(description: str = "", **details: Any) -> dict[str, Any]:
    """Описание текстового параметра в формате, который понимает ИИ."""
    return {"type": "string", **({"description": description} if description else {}), **details}


def describe_document(result: DocumentResult, notes: str = "") -> str:
    """Сообщает ИИ, где открыт файл. Если открыть его нечем, сообщает об ошибке."""
    if result.program:
        return f"Файл {result.path.name} открыт в {result.program}. {notes}".strip()
    raise ToolFailure(
        f"файл {result.path.name} создан, но программы для него нет. Не создавай его снова"
    )


def to_jpeg(picture: Picture) -> bytes:
    """Готовит картинку для отправки: GigaChat принимает не все форматы."""
    with Image.open(picture.path) as image:
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image)
    buffer = io.BytesIO()
    background.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


@dataclass
class PictureHelper:
    """Находит готовые картинки, ищет свободные фото и просит ИИ нарисовать новые."""

    computer: Any
    get_brain: Callable[[], Any | None]

    def look(self, picture: str, question: str) -> str:
        """Отвечает на вопрос о картинке с помощью GigaChat."""
        brain = self.get_brain()
        if brain is None:
            raise ToolFailure("ИИ не подключён")
        try:
            content = to_jpeg(self.computer.pictures.get(picture))
            return brain.describe_picture(content, question[:MAX_DESCRIPTION_LENGTH])
        except (PictureProblem, BrainError) as error:
            raise ToolFailure(str(error)) from error

    def draw(self, description: str) -> Picture:
        """Рисует картинку с помощью GigaChat и сохраняет её."""
        brain = self.get_brain()
        if brain is None or not getattr(brain, "can_use_pictures", False):
            raise ToolFailure("рисовать умеет только GigaChat, а его ключа нет")
        try:
            content = brain.draw_picture(description[:MAX_DESCRIPTION_LENGTH])
            return self.computer.pictures.add(content, description[:60], DRAWN_CREDIT)
        except (PictureProblem, BrainError) as error:
            raise ToolFailure(str(error)) from error

    def choose(self, request: str, used: set[str]) -> Picture | None:
        """Подбирает картинку: готовую по имени, свободное фото или рисунок ИИ."""
        request = request.strip()
        if not request:
            return None
        if self.computer.pictures.has(request):
            return self.computer.pictures.get(request)
        try:
            found = self.computer.pictures.find(request, 1, frozenset(used))
            if found:
                # Одно и то же фото на разных слайдах выглядит ошибкой.
                used.add(found[0].source)
                return found[0]
        except PictureProblem:
            # Сайт с фото мог не ответить, тогда поможет рисунок.
            pass
        try:
            return self.draw(request)
        except ToolFailure:
            return None

    def choose_for_document(self, text: str) -> tuple[dict, str]:
        """Находит картинки, места для которых отмечены в тексте."""
        used: set[str] = set()
        pictures, missing = {}, []
        requests = [match[1].strip() for line in text.splitlines()
                    if (match := PICTURE_LINE.fullmatch(line.strip()))]
        for request in dict.fromkeys(requests[:MAX_DOCUMENT_PICTURES]):
            picture = self.choose(request, used)
            if picture:
                pictures[request.lower()] = (picture.path, picture.credit)
            else:
                missing.append(request)
        notes = f"Добавлено картинок: {len(pictures)}."
        if missing:
            notes += f" Не нашлись: {', '.join(missing)}, честно скажи об этом."
        return pictures, notes


# Что ИИ может указать для одного слайда.
SLIDE_FIELDS = {
    "title": text_field(),
    "text": text_field("3–5 содержательных пунктов, каждый с новой строки. На первом слайде "
                       "короткий подзаголовок"),
    "picture": text_field(f"{PHOTO_QUERY_HINT}. Или имя вроде img1. Заполняй почти на "
                          "каждом слайде"),
    "notes": text_field("что сказать, показывая слайд"),
}


def _create_image_tools(computer: Any, helper: PictureHelper) -> list[Tool]:
    """Поиск, рисование и изменение картинок."""

    def show(pictures: list[Picture]) -> str:
        for picture in pictures:
            computer.pictures.show(picture)
        return "Показаны в разговоре и сохранены: " + "; ".join(
            f"{picture.id} — {picture.title}" + (f" ({picture.credit})" if picture.credit else "")
            for picture in pictures
        )

    def find_pictures(query: str, count: int = DEFAULT_FOUND_PICTURES) -> str:
        try:
            found = computer.pictures.find(query, max(1, min(count, MAX_FOUND_PICTURES)))
        except PictureProblem as error:
            raise ToolFailure(str(error)) from error
        if not found:
            raise ToolFailure("свободных фото не нашлось. Попробуй запрос на английском или нарисуй")
        return show(found)

    def draw_picture(description: str) -> str:
        return show([helper.draw(description)])

    def edit_picture(picture: str, action: str, text: str = "") -> str:
        try:
            return show([computer.pictures.edit(picture, action, text)])
        except PictureProblem as error:
            raise ToolFailure(str(error)) from error

    def make_collage(pictures: list) -> str:
        if not all(isinstance(name, str) for name in pictures):
            raise ValueError("нужны имена картинок, например img1")
        try:
            return show([computer.pictures.collage(pictures)])
        except PictureProblem as error:
            raise ToolFailure(str(error)) from error

    def open_picture(picture: str) -> str:
        try:
            computer.open_picture(computer.pictures.get(picture))
        except PictureProblem as error:
            raise ToolFailure(str(error)) from error
        return "Картинка открыта"

    name = text_field("имя картинки, например img1")
    return [
        # Имя и внешность человека на фото — личные данные, поэтому действие закрытое.
        Tool("look_at_picture", "Посмотреть на картинку: описать её, прочитать текст, разобрать "
             "задачу на фото", {"picture": name, "question": text_field()}, helper.look,
             returns_untrusted=True, is_private=True),
        Tool("find_pictures", "Найти и показать настоящие фото со свободной лицензией. Авторы "
             "сохранятся сами", {
                 "query": text_field(PHOTO_QUERY_HINT),
                 "count": {"type": "integer", "description": "от 1 до 6, обычно 3. Одно — только "
                                                             "если просят одну картинку"},
             }, find_pictures, optional=("count",), changes=True, only_creates=True),
        Tool("draw_picture", "Нарисовать новую картинку по подробному описанию",
             {"description": text_field()}, draw_picture, changes=True, only_creates=True),
        Tool("edit_picture", "Создать изменённую копию картинки. caption добавляет подпись из text",
             {"picture": name, "action": text_field(enum=["caption", *EDITS]), "text": text_field()},
             edit_picture, optional=("text",), changes=True, only_creates=True),
        Tool("make_collage", "Собрать коллаж из 2–9 картинок. Подпись добавляй к готовому коллажу",
             {"pictures": {"type": "array", "items": {"type": "string"}}},
             make_collage, changes=True, only_creates=True),
        Tool("open_picture", "Открыть картинку в программе для просмотра", {"picture": name},
             open_picture, changes=True, only_creates=True),
    ]


def _create_new_document_tools(computer: Any, helper: PictureHelper) -> list[Tool]:
    """Новые презентации и документы."""

    def create_presentation(slides: list, theme: str = DEFAULT_THEME) -> str:
        if not 1 <= len(slides) <= MAX_SLIDES:
            raise ValueError(f"нужно от 1 до {MAX_SLIDES} слайдов")
        for slide in slides:
            if not isinstance(slide, dict) or not isinstance(slide.get("title"), str):
                raise ValueError("у каждого слайда должны быть title и text")
        used: set[str] = set()
        prepared, missing = [], []
        for number, slide in enumerate(slides, start=1):
            values = {
                name: slide[name] if isinstance(slide.get(name), str) else ""
                for name in ("text", "picture", "notes")
            }
            picture = helper.choose(values["picture"], used)
            if values["picture"].strip() and picture is None:
                missing.append(str(number))
            prepared.append(Slide(
                slide["title"], values["text"], picture.path if picture else None,
                picture.credit if picture else "", values["notes"],
            ))
        with_pictures = sum(slide.picture is not None for slide in prepared)
        notes = f"Картинок на слайдах: {with_pictures}."
        if missing:
            notes += f" Не нашлись для слайдов {', '.join(missing)}, честно скажи об этом."
        return describe_document(computer.create_presentation(prepared, theme), notes)

    def create_document(title: str, text: str) -> str:
        pictures, notes = helper.choose_for_document(text)
        return describe_document(computer.create_document(title, text, pictures), notes)

    name = text_field("имя картинки, например img1")
    return [
        Tool("create_presentation", "Создать и открыть красивую презентацию с картинками. Сам напиши "
             "содержание, если пользователь не задал точный текст. Обычно нужно 6–8 слайдов. "
             "Картинки программа найдёт сама по запросу picture и добавит слайд с авторами", {
                 "slides": {"type": "array", "items": {
                     "type": "object", "properties": SLIDE_FIELDS, "required": ["title", "text"],
                 }},
                 "theme": text_field("оформление по теме", enum=list(THEMES)),
             }, create_presentation, optional=("theme",), changes=True, only_creates=True),
        Tool("create_document", "Создать и открыть документ Word: реферат, доклад, письмо. В тексте "
             "строка с # — заголовок, с «- » — пункт списка, а отдельная строка "
             "[картинка: запрос на английском] или [img1] — картинка с указанием автора",
             {"title": text_field(), "text": text_field()}, create_document, changes=True,
             only_creates=True),
    ]


def _edit_presentation_tools(computer: Any, helper: PictureHelper) -> list[Tool]:
    """Чтение и изменение презентаций."""

    def read_presentation(file: str) -> list[dict]:
        try:
            return computer.read_presentation(file)
        except FileProblem as error:
            raise ToolFailure(str(error)) from error

    def edit_presentation(file: str, changes: list, theme: str = "") -> str:
        check_changes(changes, ("change", "add", "delete", "move"), "slide")
        if not changes and not theme:
            raise ValueError("нужно хотя бы одно изменение")
        used: set[str] = set()

        def choose(request: str):
            picture = helper.choose(request, used)
            return (picture.path, picture.credit) if picture else None

        try:
            backup, count, missing = computer.edit_presentation(file, changes, theme, choose)
        except FileProblem as error:
            raise ToolFailure(str(error)) from error
        notes = f"Изменён тот же файл и снова открыт, слайдов: {count}. Прежняя версия: {backup.name}."
        if missing:
            notes += f" Картинки не нашлись для слайдов {', '.join(missing)}, честно скажи об этом."
        return notes

    def ask_to_read(data: dict[str, Any]) -> str:
        # Файлы из папки Джарвиса ИИ чаще всего написал сам.
        return "" if computer.is_own_file(data["file"]) else (
            f"прочитать файл «{data['file']}» и отправить его текст в облачный ИИ?")

    def ask_to_edit(data: dict[str, Any]) -> str:
        return "" if computer.is_own_file(data["file"]) else (
            f"изменить ваш файл «{data['file']}»? Прежняя версия сохранится в папке backups.")

    file = text_field("название файла из списка недавних или полный путь из find_files")
    return [
        Tool("read_presentation", "Прочитать слайды готовой презентации с номерами. Вызывай перед "
             "edit_presentation", {"file": file}, read_presentation, returns_untrusted=True,
             is_private=True, confirmation=ask_to_read),
        # Прежняя версия всегда сохраняется, поэтому лишний раз спрашивать не нужно.
        Tool("edit_presentation", "Изменить готовую презентацию, а не создавать новую. Изменения "
             "выполняются по порядку, и номера слайдов считаются после предыдущих изменений. "
             "change меняет только указанные поля, add добавляет слайд после slide (0 — в начало), "
             "move переносит на место position. Пустой picture убирает картинку. Источники "
             "картинок обновятся сами", {
                 "file": file,
                 "changes": {"type": "array", "items": {
                     "type": "object", "properties": {
                         "action": text_field(enum=["change", "add", "delete", "move"]),
                         "slide": {"type": "integer"}, "position": {"type": "integer"},
                         **SLIDE_FIELDS,
                     }, "required": ["action", "slide"],
                 }},
                 "theme": text_field("новое оформление всей презентации", enum=list(THEMES)),
             }, edit_presentation, optional=("theme",), changes=True, only_creates=True,
             is_private=True, confirmation=ask_to_edit),
    ]


def _edit_document_tools(computer: Any, helper: PictureHelper) -> list[Tool]:
    """Чтение и изменение документов."""

    def read_document(file: str) -> list[dict]:
        try:
            return computer.read_document(file)
        except FileProblem as error:
            raise ToolFailure(str(error)) from error

    def edit_document(file: str, changes: list) -> str:
        check_changes(changes, ("replace", "insert_after", "delete"), "paragraph")
        if not changes:
            raise ValueError("нужно хотя бы одно изменение")
        new_text = "\n".join(change.get("text", "") for change in changes)
        pictures, notes = helper.choose_for_document(new_text)
        try:
            backup = computer.edit_document(file, changes, pictures)
        except FileProblem as error:
            raise ToolFailure(str(error)) from error
        return f"Изменён тот же файл и снова открыт. Прежняя версия: {backup.name}. {notes}"

    def ask_to_read(data: dict[str, Any]) -> str:
        # Файлы из папки Джарвиса ИИ чаще всего написал сам.
        return "" if computer.is_own_file(data["file"]) else (
            f"прочитать файл «{data['file']}» и отправить его текст в облачный ИИ?")

    def ask_to_edit(data: dict[str, Any]) -> str:
        return "" if computer.is_own_file(data["file"]) else (
            f"изменить ваш файл «{data['file']}»? Прежняя версия сохранится в папке backups.")

    file = text_field("название файла из списка недавних или полный путь из find_files")
    return [
        Tool("read_document", "Прочитать абзацы готового документа Word с номерами. Вызывай перед "
             "edit_document", {"file": file}, read_document, returns_untrusted=True,
             is_private=True, confirmation=ask_to_read),
        Tool("edit_document", "Изменить готовый документ Word, а не создавать новый. Все номера "
             "абзацев берутся из read_document и не сдвигаются. insert_after добавляет текст после "
             "абзаца (0 — в начало), картинки и заголовки отмечай как в create_document", {
                 "file": file,
                 "changes": {"type": "array", "items": {
                     "type": "object", "properties": {
                         "action": text_field(enum=["replace", "insert_after", "delete"]),
                         "paragraph": {"type": "integer"}, "text": text_field(),
                     }, "required": ["action", "paragraph"],
                 }},
             }, edit_document, changes=True, only_creates=True, is_private=True,
             confirmation=ask_to_edit),
    ]


def create_picture_tools(computer: Any, get_brain: Callable[[], Any | None]) -> list[Tool]:
    """Создаёт действия с картинками и файлами, в которых они нужны."""

    helper = PictureHelper(computer, get_brain)
    return [
        *_create_image_tools(computer, helper),
        *_create_new_document_tools(computer, helper),
        *_edit_presentation_tools(computer, helper),
        *_edit_document_tools(computer, helper),
    ]
