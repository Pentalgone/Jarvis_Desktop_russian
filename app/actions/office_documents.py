"""Создание презентаций и документов.

Если установлен PowerPoint или Word, текст печатается прямо в нём на глазах.
Если программы нет или она не отвечает, файл собирается без неё и открывается
в любой подходящей программе.
"""

import ctypes
import logging
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from docx import Document
from docx.shared import Inches as DocumentInches
from PIL import Image, ImageOps
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Inches, Pt

from app.actions.slides import (
    DEFAULT_THEME, POINTS_PER_INCH, SLIDE_HEIGHT, SLIDE_WIDTH, THEMES, Box, Element, Slide,
    PARAGRAPH_SPACE, add_sources, plan_slide, without_picture,
)
from app.actions.spreadsheets import build_spreadsheet

logger = logging.getLogger(__name__)

FONT_NAME = "Segoe UI"

TYPING_PAUSE = 0.035
MAX_TYPING_TIME = 5.0
MAX_FILE_NAME_LENGTH = 50
# Так в тексте документа обозначено место для картинки.
PICTURE_LINE = re.compile(r"\[(?:картинка:\s*)?([^\[\]]{2,120})\]", re.IGNORECASE)
RESERVED_NAMES = {"con", "prn", "aux", "nul"}

PICTURE_DOTS_PER_INCH = 150
PICTURE_WIDTH_INCHES = 5.8
# Если на странице места не хватает, высокая картинка не должна занять её целиком.
PICTURE_MAX_HEIGHT_INCHES = 4.2

# Константы PowerPoint и Word из документации Microsoft.
POWERPOINT_TITLE_ONLY = 11
POWERPOINT_RECTANGLE = 1
POWERPOINT_FADE = 1793
POWERPOINT_ANCHOR_TOP, POWERPOINT_ANCHOR_MIDDLE = 1, 3
POWERPOINT_NO_AUTOSIZE = 0
WORD_NORMAL, WORD_HEADING, WORD_SUBHEADING = -1, -2, -3
WORD_LIST, WORD_CAPTION = -49, -35
WORD_END = 0
POWERPOINT_SAVE_PPTX = 24
TEXT_HORIZONTAL = 1
WORD_SAVE_DOCX = 16

ASSOCIATION_EXECUTABLE = 2
ASSOCIATION_FRIENDLY_NAME = 4
ASSOCIATION_VERIFY = 0x40

# Где искать другие программы, если файл ни с чем не связан в Windows.
KNOWN_VIEWERS = {
    ".pptx": [
        ("LibreOffice", r"LibreOffice\program\simpress.exe"),
        ("ONLYOFFICE", r"ONLYOFFICE\DesktopEditors\DesktopEditors.exe"),
    ],
    ".xlsx": [
        ("LibreOffice", r"LibreOffice\program\scalc.exe"),
        ("ONLYOFFICE", r"ONLYOFFICE\DesktopEditors\DesktopEditors.exe"),
    ],
    ".docx": [
        ("LibreOffice", r"LibreOffice\program\swriter.exe"),
        ("ONLYOFFICE", r"ONLYOFFICE\DesktopEditors\DesktopEditors.exe"),
        ("WordPad", r"Windows NT\Accessories\wordpad.exe"),
    ],
}


@dataclass(frozen=True)
class Block:
    """Часть документа: heading, subheading, list, text или picture."""

    kind: str
    text: str
    picture: Path | None = None


@dataclass(frozen=True)
class DocumentResult:
    """Готовый файл и программа, в которой он открыт. None — программа не найдена."""

    path: Path
    program: str | None


def _capitalize(text: str) -> str:
    return text[:1].upper() + text[1:]


def plan_slides(slide_count: int, text: str, topic: str, known_facts: list[str]) -> list[Slide]:
    """Раскладывает текст, тему и известные факты по слайдам."""
    title = text or _capitalize(topic) or "Новая презентация"
    subtitle = _capitalize(topic) if text else ""
    slides = [Slide(title, subtitle)]
    section_names = ["Главное", "Подробнее", "Примеры", "Интересные факты", "Выводы"]
    for index in range(slide_count - 1):
        facts = "\n".join(known_facts) if index == 0 else ""
        name = section_names[index] if index < len(section_names) else f"Раздел {index + 1}"
        slides.append(Slide(name, facts))
    return slides


def _typing_parts(text: str) -> list[str]:
    """Делит текст на части, чтобы даже длинный печатался не дольше пяти секунд."""
    max_steps = int(MAX_TYPING_TIME / TYPING_PAUSE)
    part_size = max(1, -(-len(text) // max_steps))
    return [text[start:start + part_size] for start in range(0, len(text), part_size)]


def _office_color(color: tuple[int, int, int]) -> int:
    # Office хранит цвет в обратном порядке: синий, зелёный, красный.
    red, green, blue = color
    return red + (green << 8) + (blue << 16)


def _type_into_shape(shape, text: str, color: tuple[int, int, int], size: int) -> None:
    text_range = shape.TextFrame.TextRange
    text_range.Text = ""
    # Оформление задаём до печати, чтобы текст сразу появлялся нужного цвета.
    text_range.Font.Name = FONT_NAME
    text_range.Font.Size = size
    text_range.Font.Color.RGB = _office_color(color)
    for part in _typing_parts(text.replace("\n", "\r")):
        text_range.InsertAfter(part)
        time.sleep(TYPING_PAUSE)
    whole_text = shape.TextFrame.TextRange
    whole_text.Font.Name = FONT_NAME
    whole_text.Font.Size = size
    whole_text.Font.Color.RGB = _office_color(color)


def prepare_picture(picture: Path, box: Box, folder: Path, number: int) -> Path | None:
    """Обрезает копию картинки точно под рамку. None — картинка не открылась."""
    size = (round(box[2] * PICTURE_DOTS_PER_INCH), round(box[3] * PICTURE_DOTS_PER_INCH))
    try:
        with Image.open(picture) as image:
            fitted = ImageOps.fit(image.convert("RGBA"), size)
    except (OSError, ValueError):
        logger.warning("Картинка для слайда не открылась")
        return None
    # У фотографий фона не видно, а прозрачные картинки получают белый.
    background = Image.new("RGB", size, "white")
    background.paste(fitted, mask=fitted)
    path = folder / f"{number}.jpg"
    background.save(path, "JPEG", quality=90)
    return path


def prepare_slides(slides: list[Slide], folder: Path) -> list[Slide]:
    """Готовит картинки всех слайдов. Неисправные картинки убирает."""
    prepared = []
    for number, slide in enumerate(slides, start=1):
        if slide.picture:
            box = next(part.box for part in plan_slide(slide, number, THEMES[DEFAULT_THEME])
                       if part.kind == "picture")
            picture = prepare_picture(slide.picture, box, folder, number)
            slide = Slide(slide.title, slide.text, picture, slide.credit, slide.notes) \
                if picture else without_picture(slide)
        prepared.append(slide)
    return add_sources(prepared)


def _add_powerpoint_element(slide, part: Element) -> None:
    position = [value * POINTS_PER_INCH for value in part.box]
    if part.kind == "picture":
        # Картинка сохраняется внутри файла, а не остаётся ссылкой на диск.
        slide.Shapes.AddPicture(str(part.picture), False, True, *position)
        return
    if part.kind == "shape":
        shape = slide.Shapes.AddShape(POWERPOINT_RECTANGLE, *position)
        shape.Fill.ForeColor.RGB = _office_color(part.color)
        shape.Line.Visible = False
        return
    if part.kind == "title":
        shape = slide.Shapes.Title
    else:
        shape = slide.Shapes.AddTextbox(TEXT_HORIZONTAL, *position)
    frame = shape.TextFrame
    frame.WordWrap = True
    frame.AutoSize = POWERPOINT_NO_AUTOSIZE
    frame.VerticalAnchor = (
        POWERPOINT_ANCHOR_MIDDLE if part.kind == "title" else POWERPOINT_ANCHOR_TOP
    )
    shape.Left, shape.Top, shape.Width, shape.Height = position
    frame.TextRange.ParagraphFormat.Alignment = 1
    # Заголовок создан раньше фигур, поэтому поднимаем его над ними.
    shape.ZOrder(0)
    _type_into_shape(shape, part.text, part.color, part.size)
    if part.kind == "text":
        spacing = frame.TextRange.ParagraphFormat
        # False означает, что расстояние задано в точках, а не в строках.
        spacing.LineRuleAfter = False
        spacing.SpaceAfter = PARAGRAPH_SPACE


def type_in_powerpoint(slides: list[Slide], path: Path, theme_name: str = DEFAULT_THEME) -> None:
    """Открывает PowerPoint и на глазах собирает в нём слайды."""
    import pythoncom
    from win32com.client import dynamic

    theme = THEMES[theme_name]
    pythoncom.CoInitialize()
    application = presentation = None
    try:
        application = dynamic.Dispatch("PowerPoint.Application")
        application.Visible = True
        presentation = application.Presentations.Add(True)
        presentation.PageSetup.SlideWidth = SLIDE_WIDTH * POINTS_PER_INCH
        presentation.PageSetup.SlideHeight = SLIDE_HEIGHT * POINTS_PER_INCH
        window = presentation.Windows(1)
        window.Activate()

        for number, content in enumerate(slides, start=1):
            slide = presentation.Slides.Add(number, POWERPOINT_TITLE_ONLY)
            window.View.GotoSlide(number)
            slide.FollowMasterBackground = False
            slide.Background.Fill.Solid()
            slide.Background.Fill.ForeColor.RGB = _office_color(theme.background)
            slide.SlideShowTransition.EntryEffect = POWERPOINT_FADE
            for part in plan_slide(content, number, theme):
                _add_powerpoint_element(slide, part)
            if content.notes:
                notes = slide.NotesPage.Shapes.Placeholders(2)
                notes.TextFrame.TextRange.Text = content.notes

        window.View.GotoSlide(1)
        presentation.SaveAs(str(path), POWERPOINT_SAVE_PPTX)
    except Exception:
        # Закрываем только свою незаконченную презентацию, остальные не трогаем.
        if presentation is not None:
            try:
                presentation.Saved = True
                presentation.Close()
            except pythoncom.com_error:
                pass
        raise
    finally:
        # Ссылки на Office нужно отпустить раньше, чем завершится работа с COM.
        application = presentation = None
        pythoncom.CoUninitialize()


def _is_same_title(title: str, heading: str) -> bool:
    """Сравнивает названия: «Юрий Гагарин» и «Юрий Алексеевич Гагарин» — одно и то же."""
    title_words, heading_words = (
        set(re.findall(r"\w+", text.casefold())) for text in (title, heading)
    )
    return bool(title_words and heading_words) and (
        title_words <= heading_words or heading_words <= title_words
    )


def parse_blocks(title: str, text: str, pictures: dict[str, tuple[Path, str]]) -> list[Block]:
    """Делит текст на заголовки, списки, абзацы и картинки."""
    blocks = [Block("heading", title)] if title else []
    credits: list[str] = []
    # Звёздочки — это разметка жирного текста. В Word они остались бы обычными знаками.
    for line in re.sub(r"\*\*(.+?)\*\*", r"\1", text).splitlines():
        line = line.strip()
        picture = PICTURE_LINE.fullmatch(line)
        if picture:
            path, credit = pictures.get(picture[1].strip().lower(), (None, ""))
            if path:
                number = sum(block.kind == "picture" for block in blocks) + 1
                caption = f"Рисунок {number}"
                blocks.append(Block("picture", caption, path))
                if credit:
                    credits.append(f"- {caption}: {credit}")
        elif line.startswith("#"):
            heading = line.lstrip("# ")
            # ИИ часто повторяет название документа в первой строке, иногда подробнее.
            # Две решётки — это уже раздел, например «## Что такое вулканы».
            is_main = not line.startswith("##")
            is_repeated = is_main and len(blocks) == 1 and _is_same_title(title, heading)
            if not is_repeated:
                blocks.append(Block("subheading", heading))
        elif re.match(r"[-•*]\s+", line):
            blocks.append(Block("list", re.sub(r"^[-•*]\s+", "", line)))
        elif line:
            blocks.append(Block("text", line))
    if credits:
        blocks.append(Block("subheading", "Источники изображений"))
        blocks += [Block("list", credit[2:]) for credit in credits]
    return blocks


def picture_size(path: Path) -> tuple[float, float]:
    """Размер картинки в дюймах, чтобы она поместилась на странице."""
    with Image.open(path) as image:
        scale = min(PICTURE_WIDTH_INCHES / image.width, PICTURE_MAX_HEIGHT_INCHES / image.height)
        return image.width * scale, image.height * scale


def type_in_word(blocks: list[Block], path: Path) -> None:
    """Открывает Word и на глазах собирает в нём документ."""
    import pythoncom
    from win32com.client import dynamic

    styles = {
        "heading": WORD_HEADING, "subheading": WORD_SUBHEADING, "list": WORD_LIST,
        "text": WORD_NORMAL, "picture": WORD_CAPTION,
    }
    pythoncom.CoInitialize()
    application = document = None
    try:
        application = dynamic.Dispatch("Word.Application")
        application.Visible = True
        document = application.Documents.Add()
        document.Activate()
        for number, block in enumerate(blocks):
            if number:
                document.Content.InsertParagraphAfter()
            if block.picture:
                document.Paragraphs(document.Paragraphs.Count).Range.Style = WORD_NORMAL
                place = document.Content
                place.Collapse(WORD_END)
                shape = document.InlineShapes.AddPicture(str(block.picture), False, True, place)
                width, height = picture_size(block.picture)
                shape.LockAspectRatio = False
                shape.Width, shape.Height = width * POINTS_PER_INCH, height * POINTS_PER_INCH
                document.Content.InsertParagraphAfter()
            # Номер встроенного стиля не зависит от языка Word.
            document.Paragraphs(document.Paragraphs.Count).Range.Style = styles[block.kind]
            for part in _typing_parts(block.text):
                document.Content.InsertAfter(part)
                time.sleep(TYPING_PAUSE)
        document.SaveAs2(str(path), WORD_SAVE_DOCX)
    except Exception:
        if document is not None:
            try:
                document.Close(False)
            except pythoncom.com_error:
                pass
        raise
    finally:
        application = document = None
        pythoncom.CoUninitialize()


def build_presentation_file(
    slides: list[Slide], path: Path, theme_name: str = DEFAULT_THEME
) -> None:
    """Собирает такую же презентацию без PowerPoint."""
    theme = THEMES[theme_name]
    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = Inches(SLIDE_WIDTH), Inches(SLIDE_HEIGHT)
    for number, content in enumerate(slides, start=1):
        slide = presentation.slides.add_slide(presentation.slide_layouts[5])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor(*theme.background)
        for part in plan_slide(content, number, theme):
            add_file_element(slide, part)
        if content.notes:
            slide.notes_slide.notes_text_frame.text = content.notes
    presentation.save(path)


def add_file_element(slide, part: Element) -> None:
    """Добавляет на слайд картинку, фигуру или текст без PowerPoint."""
    position = [Inches(value) for value in part.box]
    if part.kind == "picture":
        slide.shapes.add_picture(str(part.picture), *position)
        return
    if part.kind == "shape":
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *position)
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(*part.color)
        shape.line.fill.background()
        return
    if part.kind == "title":
        shape = slide.shapes.title
        shape.left, shape.top, shape.width, shape.height = position
        # Заголовок создан раньше фигур, поэтому переносим его в конец, то есть наверх.
        shape._element.getparent().append(shape._element)
    else:
        shape = slide.shapes.add_textbox(*position)
    frame = shape.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE if part.kind == "title" else MSO_ANCHOR.TOP
    frame.text = part.text
    for paragraph in frame.paragraphs:
        paragraph.alignment = 1
        # PowerPoint не учитывает шрифт абзаца, поэтому задаём его самому тексту.
        for run in paragraph.runs:
            run.font.name = FONT_NAME
            run.font.size = Pt(part.size)
            run.font.color.rgb = RGBColor(*part.color)
        if part.kind == "text":
            paragraph.space_after = Pt(PARAGRAPH_SPACE)


def build_document_file(blocks: list[Block], path: Path) -> None:
    """Собирает такой же документ без Word."""
    document = Document()
    for block in blocks:
        if block.kind in ("heading", "subheading"):
            document.add_heading(block.text, level=1 if block.kind == "heading" else 2)
        elif block.kind == "list":
            document.add_paragraph(block.text, style="List Bullet")
        elif block.kind == "picture":
            width, height = picture_size(block.picture)
            document.add_picture(
                str(block.picture), DocumentInches(width), DocumentInches(height))
            document.add_paragraph(block.text, style="Caption")
        else:
            document.add_paragraph(block.text)
    document.save(path)


def _query_association(kind: int, extension: str) -> str:
    """Спрашивает у Windows, какой программой открывается такой файл."""
    length = ctypes.c_ulong(1024)
    buffer = ctypes.create_unicode_buffer(length.value)
    status = ctypes.windll.shlwapi.AssocQueryStringW(
        ASSOCIATION_VERIFY, kind, extension, None, buffer, ctypes.byref(length)
    )
    return buffer.value if status == 0 else ""


def find_viewer(extension: str) -> tuple[str, str | None] | None:
    """Находит программу для файла. Путь None значит «открыть стандартным способом»."""
    executable = _query_association(ASSOCIATION_EXECUTABLE, extension)
    # OpenWith.exe — это окно «Чем открыть?», то есть нужной программы нет.
    if executable and Path(executable).name.lower() != "openwith.exe":
        name = _query_association(ASSOCIATION_FRIENDLY_NAME, extension)
        return name or Path(executable).stem, None

    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        folder = os.environ.get(variable)
        for name, relative_path in KNOWN_VIEWERS.get(extension, []):
            if folder and (Path(folder) / relative_path).exists():
                return name, str(Path(folder) / relative_path)
    return None


def open_file(path: Path, program: str | None) -> None:
    """Открывает файл в найденной программе или в программе по умолчанию."""
    if program:
        subprocess.Popen([program, str(path)])
    else:
        os.startfile(path)


class OfficeDocuments:
    """Создаёт файлы и сам выбирает, в какой программе их открыть."""

    def __init__(
        self,
        folder: Path,
        type_in_powerpoint: Callable[[list[Slide], Path, str], None] = type_in_powerpoint,
        type_in_word: Callable[[list[Block], Path], None] = type_in_word,
        find_viewer: Callable[[str], tuple[str, str | None] | None] = find_viewer,
        open_file: Callable[[Path, str | None], None] = open_file,
    ) -> None:
        self._folder = folder
        self._type_in_powerpoint = type_in_powerpoint
        self._type_in_word = type_in_word
        self._find_viewer = find_viewer
        self._open_file = open_file

    def _new_path(self, title: str, extension: str) -> Path:
        """Подбирает свободное имя, которое разрешено в Windows."""
        self._folder.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^\w\s-]", "", title)
        name = re.sub(r"\s+", " ", name).strip()[:MAX_FILE_NAME_LENGTH].strip()
        if not name or name.lower() in RESERVED_NAMES:
            name = "Файл Джарвиса"
        path = self._folder / f"{name}{extension}"
        number = 2
        while path.exists():
            path = self._folder / f"{name} {number}{extension}"
            number += 1
        return path

    def _open_result(self, path: Path) -> DocumentResult:
        viewer = self._find_viewer(path.suffix)
        if viewer is None:
            return DocumentResult(path, None)
        name, program = viewer
        self._open_file(path, program)
        return DocumentResult(path, name)

    def create_presentation(
        self, slides: list[Slide], theme: str = DEFAULT_THEME
    ) -> DocumentResult:
        """Печатает презентацию в PowerPoint, а без него собирает файл сама."""
        path = self._new_path(slides[0].title, ".pptx")
        with tempfile.TemporaryDirectory(prefix="jarvis-slides-") as folder:
            prepared = prepare_slides(slides, Path(folder))
            try:
                self._type_in_powerpoint(prepared, path, theme)
                return DocumentResult(path, "PowerPoint")
            except Exception as error:
                # У Office много разных ошибок: не установлен, занят, открыто окно входа.
                # В любом из этих случаев собираем файл сами.
                logger.warning("PowerPoint не собрал презентацию: %s", type(error).__name__)
                build_presentation_file(prepared, path, theme)
        return self._open_result(path)

    def create_spreadsheet(
        self, title: str, rows: list[list], chart: str = ""
    ) -> DocumentResult:
        """Создаёт таблицу Excel и открывает её."""
        path = self._new_path(title, ".xlsx")
        build_spreadsheet(rows, path, chart)
        return self._open_result(path)

    def create_page(self, title: str, content: str) -> Path:
        """Сохраняет страницу и открывает её в браузере."""
        path = self._new_path(title, ".html")
        path.write_text(content, encoding="utf-8")
        self._open_file(path, None)
        return path

    def create_document(
        self, title: str, text: str, pictures: dict[str, tuple[Path, str]] | None = None
    ) -> DocumentResult:
        """Создаёт документ. pictures связывает названия из текста с файлами и авторами."""
        path = self._new_path(title or text, ".docx")
        blocks = parse_blocks(title, text, pictures or {})
        try:
            self._type_in_word(blocks, path)
            return DocumentResult(path, "Word")
        except Exception as error:
            logger.warning("Word не собрал документ: %s", type(error).__name__)
            build_document_file(blocks, path)
        return self._open_result(path)
