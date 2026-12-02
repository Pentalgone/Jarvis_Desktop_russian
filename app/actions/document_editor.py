"""Изменение готовых презентаций и документов.

Меняется тот же файл и только нужные его части. Перед каждой правкой рядом,
в папке backups, сохраняется прежняя версия. Новая версия сначала собирается
отдельно, поэтому ошибка не может испортить исходный файл.
"""

import copy
import io
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Collection

from docx import Document
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

from app.actions.files import FileProblem
from app.actions.office_documents import (
    add_file_element, prepare_picture, parse_blocks, picture_size,
)
from app.actions.slides import (
    SOURCES_TITLE, THEMES, Slide, add_sources, fit_size, format_points, plan_slide,
)

PRESENTATION, DOCUMENT = ".pptx", ".docx"
RECENT_TYPES = {PRESENTATION: "презентация", DOCUMENT: "документ", ".xlsx": "таблица"}
# О них можно говорить дальше: «вырежи из этого видео первые секунды».
OTHER_RECENT_TYPES = {".mp4", ".wav", ".html", ".txt", ".zip", ".pdf"}
MAX_RECENT_FILES = 6
MAX_EDITED_SLIDES = 40
MAX_CHANGES = 40
BACKUP_FOLDER = "backups"
PICTURE_SHAPE = 13
EMU_PER_INCH = 914_400
CREDIT_LINE = re.compile(r"^(?:•\s*)?Слайд (\d+):\s*(.+)$")

# Подбирает картинку по запросу и возвращает файл и подпись с автором.
ChoosePicture = Callable[[str], tuple[Path, str] | None]


def list_recent_files(
    folder: Path, limit: int = MAX_RECENT_FILES, types: Collection[str] = RECENT_TYPES
) -> list[Path]:
    """Возвращает последние файлы этих типов из папки Джарвиса, новые идут первыми."""
    found = []
    try:
        for path in folder.iterdir():
            # Имена с ~$ — служебные файлы открытых документов.
            if path.suffix.lower() in types and not path.name.startswith("~$"):
                found.append((path.stat().st_mtime, path))
    except OSError:
        return []
    return [path for _, path in sorted(found, reverse=True)[:limit]]


def close_in_office(path: Path) -> None:
    """Сохраняет правки пользователя и закрывает только этот файл, если он открыт."""
    import pythoncom
    from win32com.client import GetActiveObject

    is_presentation = path.suffix.lower() == PRESENTATION
    name = "PowerPoint.Application" if is_presentation else "Word.Application"
    pythoncom.CoInitialize()
    application = items = item = None
    try:
        try:
            application = GetActiveObject(name)
        except pythoncom.com_error:
            # Программа не запущена, значит, закрывать нечего.
            return
        items = application.Presentations if is_presentation else application.Documents
        for item in list(items):
            try:
                name = item.FullName
            except pythoncom.com_error:
                # Сбой с одним файлом не должен мешать найти нужный среди остальных.
                continue
            if os.path.normcase(name) == os.path.normcase(str(path)):
                if not item.Saved:
                    item.Save()
                item.Close()
                break
    except (pythoncom.com_error, AttributeError) as error:
        raise FileProblem("файл занят в Office. Закройте в нём диалоговые окна или сам файл "
                          "и повторите просьбу") from error
    finally:
        application = items = item = None
        pythoncom.CoUninitialize()


def check_package(path: str) -> None:
    """Проверяет новый файл, пока он ещё не заменил прежний."""
    with zipfile.ZipFile(path) as content:
        names = content.namelist()
        if len(names) != len(set(names)) or content.testzip() is not None:
            raise FileProblem("новая версия собралась с ошибкой, поэтому файл остался прежним")


def save_safely(path: Path, save: Callable[[str], None]) -> Path:
    """Сохраняет копию прежней версии и только потом заменяет файл новой."""
    backup_folder = path.parent / BACKUP_FOLDER
    backup_folder.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y-%m-%d %H-%M-%S-%f}"
    backup = backup_folder / f"{path.stem} ({stamp}){path.suffix}"
    shutil.copy2(path, backup)
    handle, temporary = tempfile.mkstemp(suffix=path.suffix, dir=path.parent)
    os.close(handle)
    try:
        save(temporary)
        check_package(temporary)
        os.replace(temporary, path)
    except PermissionError as error:
        raise FileProblem("файл занят другой программой, закройте его") from error
    finally:
        Path(temporary).unlink(missing_ok=True)
    return backup


# ---------- Презентации ----------

@dataclass
class _Page:
    """Слайд во время правки. Автор переезжает вместе со слайдом."""

    slide: Any
    credit: str = ""


def _box(shape) -> tuple[float, float, float, float]:
    return tuple((value or 0) / EMU_PER_INCH
                 for value in (shape.left, shape.top, shape.width, shape.height))


def _area(shape) -> int:
    return (shape.width or 0) * (shape.height or 0)


def _find_body(slide):
    """Находит основной текст: самую большую надпись, кроме заголовка."""
    title = slide.shapes.title
    found = [
        shape for shape in slide.shapes
        if shape.has_text_frame and (title is None or shape.shape_id != title.shape_id)
        and (shape.text_frame.text.strip() or shape.is_placeholder)
    ]
    return max(found, key=_area, default=None)


def _find_picture(slide):
    found = [shape for shape in slide.shapes if shape.shape_type == PICTURE_SHAPE]
    return max(found, key=_area, default=None)


def _title(slide) -> str:
    return slide.shapes.title.text_frame.text if slide.shapes.title is not None else ""


def _body(slide) -> str:
    shape = _find_body(slide)
    return shape.text_frame.text if shape is not None else ""


def _notes(slide) -> str:
    return slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""


def _detect_theme(slide) -> str | None:
    """Узнаёт оформление Джарвиса по цвету фона. None — слайд сделан не им."""
    try:
        color = tuple(slide.background.fill.fore_color.rgb)
    except (AttributeError, TypeError):
        return None
    return next((name for name, theme in THEMES.items() if theme.background == color), None)


def _split_sources(presentation) -> list[_Page]:
    """Отделяет слайды с авторами. После правки они будут собраны заново."""
    slides = list(presentation.slides)
    credits: dict[int, str] = {}
    while len(slides) > 1 and _title(slides[-1]).strip() == SOURCES_TITLE:
        for line in _body(slides[-1]).splitlines():
            found = CREDIT_LINE.match(line.strip())
            if found:
                credits[int(found[1])] = found[2]
        slides.pop()
    return [_Page(slide, credits.get(number, "")) for number, slide in enumerate(slides, start=1)]


def read_presentation(path: Path) -> list[dict[str, Any]]:
    """Описывает слайды с номерами, чтобы ИИ знал, что именно менять."""
    return [
        {
            "slide": number, "title": _title(page.slide), "text": _body(page.slide),
            "has_picture": _find_picture(page.slide) is not None, "notes": _notes(page.slide),
        }
        for number, page in enumerate(_split_sources(_open(path, Presentation)), start=1)
    ]


def _open(path: Path, opener: Callable[[str], Any]) -> Any:
    try:
        return opener(str(path))
    except Exception as error:
        # Повреждённые файлы вызывают в библиотеках самые разные ошибки.
        raise FileProblem("файл не открылся: он повреждён, защищён или другого типа") from error


def _set_text(shape, text: str, size: int | None) -> None:
    """Меняет текст, но сохраняет шрифт, цвет и отступы первого абзаца."""
    frame = shape.text_frame
    first = frame.paragraphs[0]
    paragraph_style = copy.deepcopy(first._p.pPr) if first._p.pPr is not None else None
    run_style = None
    if first.runs and first.runs[0]._r.rPr is not None:
        run_style = copy.deepcopy(first.runs[0]._r.rPr)
    frame.text = text
    for paragraph in frame.paragraphs:
        if paragraph_style is not None:
            if paragraph._p.pPr is not None:
                paragraph._p.remove(paragraph._p.pPr)
            paragraph._p.insert(0, copy.deepcopy(paragraph_style))
        for run in paragraph.runs:
            if run_style is not None:
                if run._r.rPr is not None:
                    run._r.remove(run._r.rPr)
                run._r.insert(0, copy.deepcopy(run_style))
            if size:
                run.font.size = Pt(size)


def _redraw(slide, content: Slide, number: int, theme_name: str, folder: Path) -> bool:
    """Собирает один слайд заново. Возвращает False, если картинка не открылась."""
    theme = THEMES[theme_name]
    picture = None
    if content.picture:
        box = next(part.box for part in plan_slide(content, number, theme) if part.kind == "picture")
        picture = prepare_picture(content.picture, box, folder, slide.slide_id)
    ready = Slide(content.title, content.text, picture, "", content.notes)
    title = slide.shapes.title
    for shape in list(slide.shapes):
        if title is None or shape.shape_id != title.shape_id:
            shape._element.getparent().remove(shape._element)
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor(*theme.background)
    for part in plan_slide(ready, number, theme):
        add_file_element(slide, part)
    if content.notes or slide.has_notes_slide:
        slide.notes_slide.notes_text_frame.text = content.notes
    return picture is not None or content.picture is None


def _current_content(slide, folder: Path) -> Slide:
    """Читает слайд вместе с картинкой, чтобы собрать его заново."""
    picture = _find_picture(slide)
    path = None
    if picture is not None:
        path = folder / f"old-{slide.slide_id}.{picture.image.ext}"
        path.write_bytes(picture.image.blob)
    return Slide(_title(slide), _body(slide), path, "", _notes(slide))


def _replace_picture(slide, old, source: Path, folder: Path) -> bool:
    """Ставит новую картинку точно на место прежней."""
    prepared = prepare_picture(source, _box(old), folder, slide.slide_id)
    if prepared is None:
        return False
    new = slide.shapes.add_picture(str(prepared), old.left, old.top, old.width, old.height)
    old._element.addprevious(new._element)
    old._element.getparent().remove(old._element)
    return True


class _PresentationEditor:
    """Применяет к одной презентации все изменения по порядку."""

    def __init__(self, presentation, folder: Path, choose: ChoosePicture) -> None:
        self._presentation = presentation
        self._folder = folder
        self._choose = choose
        all_slides = list(presentation.slides)
        self._pages = _split_sources(presentation)
        self._old_sources = all_slides[len(self._pages):]
        self._theme = _detect_theme(all_slides[0]) if all_slides else None
        self.missing: list[str] = []

    def _page(self, number: int) -> _Page:
        if not 1 <= number <= len(self._pages):
            raise FileProblem(f"слайда {number} нет, всего слайдов: {len(self._pages)}")
        return self._pages[number - 1]

    def _need_theme(self) -> str:
        if self._theme is None:
            raise FileProblem("в презентации с чужим оформлением можно менять только готовые "
                              "тексты и картинки, а также удалять и переставлять слайды")
        return self._theme

    def _add_slide(self, layout):
        # Библиотека выбирает имя нового слайда по их количеству. После удаления
        # такое имя может быть занято, поэтому сначала нумеруем слайды заново.
        ids = self._presentation.slides._sldIdLst
        self._presentation.part.rename_slide_parts([item.rId for item in ids])
        return self._presentation.slides.add_slide(layout)

    def _find_new_picture(self, request: str, number: int) -> tuple[Path, str] | None:
        found = self._choose(request)
        if found is None:
            self.missing.append(str(number))
        return found

    def change(self, number: int, values: dict[str, str]) -> None:
        """Меняет в слайде только то, что указано, остальное сохраняет."""
        page = self._page(number)
        slide = page.slide
        old_picture, body = _find_picture(slide), _find_body(slide)
        new_picture = None
        if values.get("picture"):
            new_picture = self._find_new_picture(values["picture"], number)
        needs_redraw = (
            ("title" in values and slide.shapes.title is None)
            or (bool(values.get("text")) and body is None)
            or (new_picture is not None and old_picture is None)
            or values.get("picture") == ""
        )
        if needs_redraw:
            theme = self._need_theme()
            current = _current_content(slide, self._folder)
            # Пустая строка означает, что картинку нужно убрать.
            picture = None if values.get("picture") == "" else current.picture
            if new_picture:
                picture = new_picture[0]
            content = Slide(
                values.get("title", current.title), values.get("text", current.text), picture, "",
                values.get("notes", current.notes),
            )
            if not _redraw(slide, content, number, theme, self._folder):
                self.missing.append(str(number))
                page.credit = ""
            elif new_picture:
                page.credit = new_picture[1]
            elif picture is None:
                page.credit = ""
            return

        is_own = _detect_theme(slide) is not None
        if "title" in values:
            title = slide.shapes.title
            largest = 58 if number == 1 else 40
            size = fit_size(values["title"], _box(title), largest, 22) if is_own else None
            _set_text(title, values["title"], size)
        if "text" in values and body is not None:
            text = values["text"].strip() if number == 1 else format_points(values["text"])
            largest = 26 if number == 1 else 28 if old_picture is not None else 34
            _set_text(body, text, fit_size(text, _box(body), largest, 11) if is_own else None)
        if "notes" in values:
            slide.notes_slide.notes_text_frame.text = values["notes"]
        if new_picture:
            if _replace_picture(slide, old_picture, new_picture[0], self._folder):
                page.credit = new_picture[1]
            else:
                self.missing.append(str(number))

    def add(self, after: int, values: dict[str, str]) -> None:
        """Добавляет новый слайд в оформлении презентации."""
        if not 0 <= after <= len(self._pages):
            raise FileProblem(f"после слайда {after} добавить нельзя")
        if len(self._pages) >= MAX_EDITED_SLIDES:
            raise FileProblem(f"в презентации может быть до {MAX_EDITED_SLIDES} слайдов")
        theme = self._need_theme()
        number = after + 1
        picture = None
        if values.get("picture"):
            picture = self._find_new_picture(values["picture"], number)
        slide = self._add_slide(self._pages[0].slide.slide_layout)
        content = Slide(values.get("title", ""), values.get("text", ""),
                        picture[0] if picture else None, "", values.get("notes", ""))
        is_shown = _redraw(slide, content, number, theme, self._folder)
        if not is_shown:
            self.missing.append(str(number))
        self._pages.insert(after, _Page(slide, picture[1] if picture and is_shown else ""))

    def delete(self, number: int) -> None:
        """Удаляет слайд, если он не единственный."""
        if len(self._pages) == 1:
            raise FileProblem("единственный слайд удалить нельзя")
        page = self._page(number)
        self._pages.remove(page)
        self._drop(page.slide)

    def move(self, number: int, position: int) -> None:
        """Переносит слайд на другое место."""
        page = self._page(number)
        self._page(position)
        self._pages.remove(page)
        self._pages.insert(position - 1, page)

    def set_theme(self, name: str) -> None:
        """Перерисовывает в новом оформлении слайды, которые создал Джарвис."""
        self._need_theme()
        self._theme = name
        for number, page in enumerate(self._pages, start=1):
            if _detect_theme(page.slide) is not None:
                _redraw(page.slide, _current_content(page.slide, self._folder), number, name,
                        self._folder)

    def _drop(self, slide) -> None:
        ids = self._presentation.slides._sldIdLst
        # После удаления узнать номер слайда уже нельзя, поэтому запоминаем его.
        slide_id = slide.slide_id
        item = next(item for item in ids if item.id == slide_id)
        self._presentation.part.drop_rel(item.rId)
        ids.remove(item)

    def finish(self) -> None:
        """Расставляет слайды по порядку и заново собирает список авторов."""
        ids = self._presentation.slides._sldIdLst
        items = {item.id: item for item in ids}
        for page in self._pages:
            # append переносит уже существующий элемент в конец списка.
            ids.append(items[page.slide.slide_id])
        if self._theme is None:
            # В чужом оформлении остаются прежние слайды с источниками.
            for slide in self._old_sources:
                ids.append(items[slide.slide_id])
            return
        layout = self._pages[0].slide.slide_layout
        for slide in self._old_sources:
            self._drop(slide)
        plain = [Slide("", "", None, page.credit) for page in self._pages]
        for extra in add_sources(plain)[len(plain):]:
            slide = self._add_slide(layout)
            _redraw(slide, extra, len(self._presentation.slides), self._theme, self._folder)


def edit_presentation(
    path: Path, changes: list[dict[str, Any]], theme: str, choose: ChoosePicture
) -> tuple[Path, int, list[str]]:
    """Изменяет файл. Возвращает копию прежней версии, число слайдов и номера без картинок."""
    presentation = _open(path, Presentation)
    if not len(presentation.slides):
        raise FileProblem("в презентации нет слайдов")
    with tempfile.TemporaryDirectory(prefix="jarvis-edit-") as folder:
        editor = _PresentationEditor(presentation, Path(folder), choose)
        for change in changes:
            action, number = change["action"], change["slide"]
            values = {name: change[name] for name in ("title", "text", "picture", "notes")
                      if name in change}
            if action == "change":
                editor.change(number, values)
            elif action == "add":
                editor.add(number, values)
            elif action == "delete":
                editor.delete(number)
            else:
                editor.move(number, change["position"])
        if theme:
            editor.set_theme(theme)
        editor.finish()
        backup = save_safely(path, presentation.save)
        return backup, len(editor._pages), editor.missing


def check_changes(changes: Any, actions: tuple[str, ...], number_name: str) -> None:
    """Проверяет изменения от ИИ до того, как файл будет открыт."""
    if not isinstance(changes, list) or len(changes) > MAX_CHANGES:
        raise ValueError(f"нужен список, в котором не больше {MAX_CHANGES} изменений")
    for change in changes:
        if not isinstance(change, dict) or change.get("action") not in actions:
            raise ValueError(f"action может быть только одним из: {', '.join(actions)}")
        if type(change.get(number_name)) is not int:
            raise ValueError(f"{number_name} должен быть целым числом")
        if change["action"] == "move" and type(change.get("position")) is not int:
            raise ValueError("для move нужно целое число position")
        for name in ("title", "text", "picture", "notes"):
            if name in change and not isinstance(change[name], str):
                raise ValueError(f"{name} должен быть текстом")


# ---------- Документы ----------

def read_document(path: Path) -> list[dict[str, Any]]:
    """Возвращает абзацы с номерами и стилями."""
    return [
        {"paragraph": number, "style": paragraph.style.name, "text": paragraph.text}
        for number, paragraph in enumerate(_open(path, Document).paragraphs, start=1)
        if paragraph.text.strip()
    ]


def edit_document(
    path: Path, changes: list[dict[str, Any]], pictures: dict[str, tuple[Path, str]]
) -> Path:
    """Меняет абзацы документа и возвращает копию прежней версии."""
    document = _open(path, Document)
    # Номера относятся к исходному файлу. Поэтому запоминаем сами абзацы:
    # добавления и удаления не сбивают следующие изменения.
    original = list(document.paragraphs)
    # Куда вставить следующий текст после того же абзаца, чтобы сохранить порядок.
    last_added: dict[int, Any] = {}
    removed: set[int] = set()

    def insert(number: int, text: str) -> None:
        anchor = last_added.get(number)
        if anchor is None:
            anchor = original[number - 1]._p if number else None
        for paragraph in _build_paragraphs(document, text, pictures):
            if anchor is None:
                document.element.body.insert(0, paragraph)
            else:
                anchor.addnext(paragraph)
            anchor = last_added[number] = paragraph

    for change in changes:
        action, number, text = change["action"], change["paragraph"], change.get("text", "")
        lowest = 0 if action == "insert_after" else 1
        if not lowest <= number <= len(original) or number in removed:
            raise FileProblem(f"абзаца {number} нет")
        if action == "insert_after":
            insert(number, text)
        elif action == "delete":
            removed.add(number)
        else:
            paragraph = original[number - 1]
            if paragraph._p.xpath(".//w:drawing"):
                raise FileProblem(
                    f"в абзаце {number} картинка, её можно удалить, а новую вставить рядом")
            style = copy.deepcopy(paragraph.runs[0]._r.rPr) if paragraph.runs \
                and paragraph.runs[0]._r.rPr is not None else None
            paragraph.text = text
            if style is not None:
                paragraph.runs[0]._r.insert(0, style)
    for number in removed:
        element = original[number - 1]._p
        element.getparent().remove(element)
    return save_safely(path, document.save)


def _build_paragraphs(document, text: str, pictures: dict[str, tuple[Path, str]]) -> list:
    """Создаёт новые абзацы в конце документа. Потом их переносят на нужное место."""
    from docx.shared import Inches

    result = []
    for block in parse_blocks("", text, pictures):
        if block.kind == "subheading":
            paragraph = document.add_heading(block.text, level=2)
        elif block.kind == "list":
            paragraph = document.add_paragraph(block.text, style="List Bullet")
        elif block.kind == "picture":
            width, height = picture_size(block.picture)
            with io.BytesIO(block.picture.read_bytes()) as content:
                document.add_picture(content, Inches(width), Inches(height))
            result.append(document.paragraphs[-1]._p)
            continue
        else:
            paragraph = document.add_paragraph(block.text)
        result.append(paragraph._p)
    return result
