"""Графики функций, перевод единиц и события для календаря."""

import ast
import re
import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import Image, ImageDraw

from app.actions.pictures import load_font


class StudyProblem(Exception):
    """Задание записано непонятно, или его нельзя выполнить."""


# ---------- Графики ----------

MAX_FORMULA_LENGTH = 200
MAX_FORMULAS = 5
MAX_NODES = 80
MAX_RANGE = 10_000
POINTS = 2000
PLOT_SIZE = (1200, 800)
MARGIN = 70
GRID_LINES = 10
PLOT_COLORS = ("#d1462f", "#2468b4", "#2d8a4e", "#8a4fbf", "#c27a12")

FUNCTIONS = {
    "sin": np.sin, "cos": np.cos, "tan": np.tan, "tg": np.tan, "asin": np.arcsin,
    "arcsin": np.arcsin, "acos": np.arccos, "arccos": np.arccos, "atan": np.arctan,
    "arctg": np.arctan, "sqrt": np.sqrt, "abs": np.abs, "exp": np.exp, "ln": np.log,
    "log": np.log10, "lg": np.log10, "log10": np.log10,
    "log2": np.log2,
}
CONSTANTS = {"pi": np.pi, "e": np.e}
OPERATORS = {
    ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide,
    ast.Pow: np.power,
}


def _prepare_formula(formula: str) -> str:
    """Приводит школьную запись к виду, который понимает Python."""
    text = re.sub(r"^\s*(?:y|f\s*\(\s*x\s*\))\s*=", "", formula.strip().lower())
    for old, new in (("^", "**"), ("·", "*"), ("×", "*"), ("÷", "/"), ("−", "-"), ("π", "pi"),
                     ("²", "**2"), ("³", "**3"), (",", "."), ("х", "x")):
        text = text.replace(old, new)
    # Знак умножения часто не пишут: 2x, 3(x+1), (x+1)(x-1), 2sin(x).
    text = re.sub(r"(?<![a-z0-9.])(\d+(?:\.\d+)?)\s*(?=[a-z(])", r"\1*", text)
    text = re.sub(r"\)\s*(?=[a-z0-9(])", ")*", text)
    return re.sub(r"\bx\s*(?=\()", "x*", text).strip()


def _evaluate(node: ast.AST, x: np.ndarray):
    """Считает только числа, x и функции из списка. Другой код выполнить нельзя."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        # Ограничение не даёт занять процессор огромным числом.
        if abs(node.value) <= 1e12:
            return float(node.value)
    elif isinstance(node, ast.Name):
        if node.id == "x":
            return x
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _evaluate(node.operand, x)
        return -value if isinstance(node.op, ast.USub) else value
    elif isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](_evaluate(node.left, x), _evaluate(node.right, x))
    elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
          and node.func.id in FUNCTIONS and len(node.args) == 1 and not node.keywords):
        return FUNCTIONS[node.func.id](_evaluate(node.args[0], x))
    raise StudyProblem("в формуле есть что-то непонятное. Можно использовать x, числа, "
                       "+ - * / ^ и функции, например sin(x) или sqrt(x)")


def calculate_points(formula: str, x: np.ndarray) -> np.ndarray:
    """Считает точки графика. Там, где функции нет, в графике остаётся разрыв."""
    if not formula.strip() or len(formula) > MAX_FORMULA_LENGTH:
        raise StudyProblem("формула пустая или слишком длинная")
    try:
        tree = ast.parse(_prepare_formula(formula), mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        raise StudyProblem(f"не получилось разобрать формулу «{formula}»") from error
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise StudyProblem("формула слишком сложная")
    # Деление на ноль и корень из отрицательного числа — это просто разрывы графика.
    with np.errstate(all="ignore"):
        values = np.broadcast_to(np.asarray(_evaluate(tree, x), dtype=float), x.shape).copy()
    values[~np.isfinite(values)] = np.nan
    return values


def _choose_limits(values: list[np.ndarray]) -> tuple[float, float]:
    """Выбирает высоту графика. Редкие огромные значения не должны его сплющить."""
    known = np.concatenate([item[np.isfinite(item)] for item in values])
    if not len(known):
        raise StudyProblem("на этом отрезке функция нигде не определена")
    low, high = np.percentile(known, [2, 98])
    full_low, full_high = float(known.min()), float(known.max())
    if full_high - full_low <= (high - low) * 3:
        low, high = full_low, full_high
    space = (high - low) * 0.1 or max(1.0, abs(high) * 0.1)
    return float(low - space), float(high + space)


def _choose_step(length: float) -> float:
    """Подбирает удобный шаг сетки: 1, 2 или 5, умноженные на степень десяти."""
    rough = length / GRID_LINES
    power = 10 ** np.floor(np.log10(rough))
    return float(next(power * size for size in (1, 2, 5, 10) if power * size >= rough))


def plot_functions(formulas: list[str], start: float, end: float) -> Image.Image:
    """Рисует графики с сеткой, осями и подписями."""
    if not 1 <= len(formulas) <= MAX_FORMULAS:
        raise StudyProblem(f"на одном рисунке может быть от 1 до {MAX_FORMULAS} функций")
    if not (-MAX_RANGE <= start < end <= MAX_RANGE) or end - start < 1e-3:
        raise StudyProblem("неправильный отрезок: начало должно быть меньше конца")
    x = np.linspace(start, end, POINTS)
    values = [calculate_points(formula, x) for formula in formulas]
    low, high = _choose_limits(values)

    width, height = PLOT_SIZE
    image = Image.new("RGB", PLOT_SIZE, "white")
    draw = ImageDraw.Draw(image)
    small, normal = load_font(18), load_font(24)

    def to_x(value: float) -> float:
        return MARGIN + (value - start) / (end - start) * (width - MARGIN * 2)

    def to_y(value: float) -> float:
        return height - MARGIN - (value - low) / (high - low) * (height - MARGIN * 2)

    for limits, is_vertical in (((start, end), True), ((low, high), False)):
        step = _choose_step(limits[1] - limits[0])
        first = int(np.ceil(limits[0] / step))
        for number in range(first, int(np.floor(limits[1] / step)) + 1):
            value = number * step
            color, line = ("#27343f", 3) if number == 0 else ("#dbe3ea", 1)
            label = f"{value:.6g}".replace(".", ",")
            if is_vertical:
                place = to_x(value)
                draw.line((place, MARGIN, place, height - MARGIN), fill=color, width=line)
                draw.text((place, height - MARGIN + 8), label, font=small, fill="#4b5b68", anchor="ma")
            else:
                place = to_y(value)
                draw.line((MARGIN, place, width - MARGIN, place), fill=color, width=line)
                draw.text((MARGIN - 8, place), label, font=small, fill="#4b5b68", anchor="rm")

    # Кривые рисуем на отдельном слое, чтобы они не вышли за рамку графика.
    layer = Image.new("RGBA", PLOT_SIZE)
    layer_draw = ImageDraw.Draw(layer)
    for item, color in zip(values, PLOT_COLORS):
        points: list[tuple[float, float]] = []
        for index in range(len(x) + 1):
            is_end = index == len(x) or np.isnan(item[index])
            # Резкий скачок через весь график — это разрыв, как у тангенса.
            is_jump = not is_end and bool(points) and abs(item[index] - item[index - 1]) > (high - low)
            if is_end or is_jump:
                if len(points) > 1:
                    layer_draw.line(points, fill=color, width=4, joint="curve")
                points = []
            if not is_end:
                # Слишком далёкие точки сбивают рисование, поэтому ограничиваем их.
                limited = np.clip(item[index], low - (high - low), high + (high - low))
                points.append((to_x(x[index]), to_y(limited)))
    box = (MARGIN, MARGIN, width - MARGIN, height - MARGIN)
    part = layer.crop(box)
    image.paste(part, box, part)

    place = MARGIN
    for formula, color in zip(formulas, PLOT_COLORS):
        text = f"y = {re.sub(r'^\s*(?:y|f\s*\(\s*x\s*\))\s*=\s*', '', formula, flags=re.IGNORECASE)}"
        draw.line((place, 35, place + 35, 35), fill=color, width=5)
        draw.text((place + 45, 35), text, font=normal, fill="#27343f", anchor="lm")
        place += 85 + int(draw.textlength(text, font=normal))
    return image


# ---------- Единицы ----------

# Сколько основных единиц содержится в одной указанной.
UNITS = {
    "длина": {"мм": 0.001, "см": 0.01, "м": 1, "км": 1000, "дюйм": 0.0254, "фут": 0.3048,
              "ярд": 0.9144, "миля": 1609.344},
    "масса": {"мг": 1e-6, "г": 0.001, "кг": 1, "т": 1000, "унция": 0.028349523125,
              "фунт": 0.45359237},
    "время": {"мс": 0.001, "с": 1, "мин": 60, "ч": 3600, "сутки": 86400, "неделя": 604800},
    "площадь": {"см2": 1e-4, "м2": 1, "сотка": 100, "га": 10_000, "км2": 1e6},
    "объём": {"мл": 0.001, "л": 1, "м3": 1000},
    "скорость": {"м/с": 1, "км/ч": 1 / 3.6, "миль/ч": 0.44704, "узел": 1852 / 3600},
    "данные": {"байт": 1, "КБ": 1024, "МБ": 1024 ** 2, "ГБ": 1024 ** 3, "ТБ": 1024 ** 4},
    "энергия": {"Дж": 1, "кДж": 1000, "кал": 4.184, "ккал": 4184, "кВт·ч": 3.6e6},
}
TEMPERATURES = ("°C", "°F", "K")
ALL_UNITS = [*(unit for group in UNITS.values() for unit in group), *TEMPERATURES]
ABSOLUTE_ZERO = -273.15


def convert_units(value: str, source: str, target: str) -> str:
    """Переводит величину. Складывать или сравнивать метры с килограммами не даёт."""
    try:
        number = float(value.strip().replace(" ", "").replace(",", "."))
    except ValueError as error:
        raise StudyProblem("не получилось разобрать число") from error
    if not np.isfinite(number) or abs(number) > 1e15:
        raise StudyProblem("число слишком большое")
    if source in TEMPERATURES and target in TEMPERATURES:
        celsius = {"°C": number, "°F": (number - 32) * 5 / 9, "K": number + ABSOLUTE_ZERO}[source]
        if celsius < ABSOLUTE_ZERO - 1e-9:
            raise StudyProblem("температура не бывает ниже абсолютного нуля")
        result = {
            "°C": celsius, "°F": celsius * 9 / 5 + 32, "K": celsius - ABSOLUTE_ZERO,
        }[target]
    else:
        group = next((units for units in UNITS.values() if source in units and target in units), None)
        if group is None:
            raise StudyProblem(f"перевести {source} в {target} нельзя")
        result = number * group[source] / group[target]
    return f"{number:.10g} {source} = {result:.8g} {target}".replace(".", ",")


# ---------- Календарь ----------

MAX_EVENT_MINUTES = 7 * 24 * 60
MAX_EVENT_TEXT = 300
MAX_LINE_BYTES = 73


def _escape_text(text: str) -> str:
    # По правилам формата запятые, точки с запятой и переносы строк отмечаются косой чертой.
    text = re.sub(r"[\x00-\x09\x0b-\x1f]", " ", text.replace("\r\n", "\n"))
    return re.sub(r"([\\;,])", r"\\\1", text[:MAX_EVENT_TEXT]).replace("\n", "\\n")


def _fold_line(line: str) -> str:
    """Делит длинную строку по правилам формата, не разрезая буквы."""
    result, current = [], ""
    for letter in line:
        if len((current + letter).encode("utf-8")) > MAX_LINE_BYTES:
            result.append(current)
            # Следующая часть начинается с пробела, и программа соединяет её с прошлой.
            current = " "
        current += letter
    return "\r\n".join([*result, current])


def build_event(title: str, start: datetime, minutes: int, place: str = "") -> str:
    """Создаёт событие в формате, который понимают календари."""
    if not title.strip() or not 1 <= minutes <= MAX_EVENT_MINUTES:
        raise StudyProblem("нужно название, а событие может длиться от минуты до недели")
    moment = "%Y%m%dT%H%M%S"
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Jarvis//RU", "BEGIN:VEVENT",
        f"UID:{uuid.uuid4()}@jarvis", f"DTSTAMP:{datetime.now(timezone.utc):{moment}}Z",
        # Время без пояса означает местное время пользователя.
        f"DTSTART:{start:{moment}}", f"DTEND:{start + timedelta(minutes=minutes):{moment}}",
        f"SUMMARY:{_escape_text(title.strip())}",
        *([f"LOCATION:{_escape_text(place.strip())}"] if place.strip() else []),
        "END:VEVENT", "END:VCALENDAR", "",
    ]
    return "\r\n".join(_fold_line(line) for line in lines)
