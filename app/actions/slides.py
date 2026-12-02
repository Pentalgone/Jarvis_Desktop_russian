"""Оформление презентаций: темы, расположение текста и картинок.

Модуль только решает, что и где стоит на слайде. Рисуют слайды PowerPoint
или python-pptx, поэтому в обоих случаях они выглядят одинаково.
"""

import math
import re
from dataclasses import dataclass, replace
from pathlib import Path

Color = tuple[int, int, int]
# Положение в дюймах: отступ слева, сверху, ширина и высота.
Box = tuple[float, float, float, float]

SLIDE_WIDTH, SLIDE_HEIGHT = 13.333, 7.5
POINTS_PER_INCH = 72
# Средняя ширина буквы и высота строки относительно размера шрифта.
LETTER_WIDTH, LINE_HEIGHT = 0.56, 1.28
BULLET = "•  "
# Расстояние между пунктами в точках.
PARAGRAPH_SPACE = 9
MAX_CREDITS_ON_SLIDE = 8
SOURCES_TITLE = "Источники изображений"


@dataclass(frozen=True)
class Theme:
    """Цвета одного оформления презентации."""

    background: Color
    panel: Color
    title: Color
    text: Color
    accent: Color


THEMES = {
    "space": Theme((11, 23, 34), (20, 38, 54), (255, 196, 112), (225, 236, 242), (86, 156, 255)),
    "nature": Theme((244, 248, 239), (222, 236, 212), (35, 84, 48), (40, 56, 43), (92, 158, 84)),
    "history": Theme((249, 243, 231), (237, 224, 198), (104, 55, 28), (66, 50, 38), (178, 112, 52)),
    "technology": Theme((16, 18, 32), (31, 34, 58), (122, 226, 255), (228, 232, 247), (140, 110, 255)),
    "bright": Theme((255, 252, 246), (255, 229, 205), (205, 62, 48), (56, 48, 50), (255, 150, 56)),
    "strict": Theme((255, 255, 255), (235, 240, 247), (25, 50, 92), (45, 52, 64), (44, 105, 190)),
}
DEFAULT_THEME = "space"


@dataclass(frozen=True)
class Slide:
    """Содержание одного слайда до того, как для него рассчитано место."""

    title: str
    text: str
    picture: Path | None = None
    # Автор и лицензия картинки.
    credit: str = ""
    # Что сказать, показывая слайд. Текст виден только выступающему.
    notes: str = ""


@dataclass(frozen=True)
class Element:
    """Одна часть слайда: title, text, shape или picture."""

    kind: str
    box: Box
    color: Color = (0, 0, 0)
    text: str = ""
    size: int = 0
    picture: Path | None = None


def text_height(text: str, width: float, size: int) -> float:
    """Примерная высота текста в дюймах."""
    letters = max(1, int((width - 0.2) * POINTS_PER_INCH / (size * LETTER_WIDTH)))
    paragraphs = text.split("\n")
    # Слова переносятся целиком, поэтому строк бывает чуть больше, чем по расчёту.
    lines = sum(max(1, math.ceil(len(line) * 1.06 / letters)) for line in paragraphs)
    return (lines * size * LINE_HEIGHT + len(paragraphs) * PARAGRAPH_SPACE) / POINTS_PER_INCH + 0.1


def fit_size(text: str, box: Box, largest: int, smallest: int) -> int:
    """Подбирает самый крупный шрифт, при котором текст помещается в рамку."""
    for size in range(largest, smallest, -1):
        if text_height(text, box[2], size) <= box[3]:
            return size
    return smallest


def format_points(text: str) -> str:
    """Делает из нескольких строк список, а один абзац оставляет как есть."""
    lines = [re.sub(r"^\s*(?:[-–—•*]|\d+[.)])\s+", "", line).strip() for line in text.split("\n")]
    lines = [line for line in lines if line]
    return "\n".join(BULLET + line for line in lines) if len(lines) > 1 else "".join(lines)


def add_sources(slides: list[Slide]) -> list[Slide]:
    """Добавляет в конец слайды с авторами картинок, если они нужны."""
    credits = [f"Слайд {number}: {slide.credit}"
               for number, slide in enumerate(slides, start=1) if slide.credit]
    pages = [credits[start:start + MAX_CREDITS_ON_SLIDE]
             for start in range(0, len(credits), MAX_CREDITS_ON_SLIDE)]
    if pages:
        pages[-1].append("Изображения обрезаны под размер слайдов")
    return [*slides, *(Slide(SOURCES_TITLE, "\n".join(page)) for page in pages)]


def _text(kind: str, text: str, box: Box, color: Color, largest: int, smallest: int) -> Element:
    return Element(kind, box, color, text, fit_size(text, box, largest, smallest))


def _plan_cover(slide: Slide, theme: Theme) -> list[Element]:
    if slide.picture:
        elements = [Element("picture", (6.9, 0, SLIDE_WIDTH - 6.9, SLIDE_HEIGHT), picture=slide.picture)]
        left, width = 0.8, 5.6
    else:
        elements = [Element("shape", (0, 0, 0.35, SLIDE_HEIGHT), theme.accent)]
        left, width = 1.2, 10.9
    elements += [
        Element("shape", (left + 0.1, 1.45, 1.4, 0.09), theme.accent),
        _text("title", slide.title, (left, 1.75, width, 2.8), theme.title, 58, 26),
    ]
    if slide.text:
        elements.append(
            _text("text", slide.text.strip(), (left, 4.7, width, 2.0), theme.text, 26, 12))
    return elements


def _plan_page(slide: Slide, number: int, theme: Theme) -> list[Element]:
    text = format_points(slide.text)
    if slide.picture:
        # Картинка стоит то справа, то слева, чтобы слайды не были одинаковыми.
        is_right = number % 2 == 0
        picture_left, left = (7.75, 0.7) if is_right else (0.6, 6.0)
        elements = [
            Element("shape", (picture_left - 0.12, 0.88, 5.24, 5.74), theme.accent),
            Element("picture", (picture_left, 1.0, 5.0, 5.5), picture=slide.picture),
        ]
        width = 6.6
    else:
        left, width = 0.9, 11.5
        size = fit_size(text, (left, 2.1, width, 4.6), 34, 11)
        # Панель чуть больше текста, чтобы под ним не оставалось пустого места.
        height = min(4.95, text_height(text, width, size) + 0.5)
        elements = [Element("shape", (0.6, 1.95, 12.1, height), theme.panel)] if text else []
    title_box = (left, 0.5, width, 1.2) if text or slide.picture else (left, 2.3, width, 2.6)
    elements += [
        _text("title", slide.title, title_box, theme.title, 40 if text else 56, 22),
        Element("shape", (left + 0.1, title_box[1] + title_box[3] + 0.02, 1.1, 0.07), theme.accent),
    ]
    if text:
        largest = 28 if slide.picture else 34
        elements.append(_text("text", text, (left, 2.1, width, 4.6), theme.text, largest, 11))
    return elements


def plan_slide(slide: Slide, number: int, theme: Theme) -> list[Element]:
    """Возвращает части слайда в том порядке, в котором их нужно добавить."""
    return _plan_cover(slide, theme) if number == 1 else _plan_page(slide, number, theme)


def without_picture(slide: Slide) -> Slide:
    """Слайд без повреждённой картинки. Её автора указывать уже не нужно."""
    return replace(slide, picture=None, credit="")
