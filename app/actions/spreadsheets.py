"""Создание таблиц Excel с безопасными формулами."""

import re
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

MAX_ROWS = 500
MAX_COLUMNS = 30
MAX_COLUMN_WIDTH = 50
HEADER_COLOR = "FFC470"
CHARTS = {"bar": BarChart, "line": LineChart, "pie": PieChart}
CHART_WIDTH, CHART_HEIGHT = 20, 11

# Разрешены только простые формулы. Другие могут обратиться в интернет или запустить программу.
SAFE_FORMULA = re.compile(
    r"=(?:(?:SUM|AVERAGE|MIN|MAX|COUNT)\([A-Z]{1,2}\d+(?:[:,][A-Z]{1,2}\d+)*\)"
    r"|[A-Z]{1,2}\d+(?:[-+*/](?:[A-Z]{1,2}\d+|\d+(?:\.\d+)?))+)"
)


def _add_chart(sheet, rows: list[list], chart_type: str) -> None:
    """Строит диаграмму справа от таблицы."""
    columns = max(len(row) for row in rows)
    if chart_type not in CHARTS or len(rows) < 2 or columns < 2:
        raise ValueError("для диаграммы нужны заголовки, названия и хотя бы один столбец чисел")
    chart = CHARTS[chart_type]()
    # Круговая диаграмма показывает только один столбец чисел.
    last_column = 2 if chart_type == "pie" else columns
    data = Reference(sheet, min_col=2, max_col=last_column, min_row=1, max_row=len(rows))
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=len(rows)))
    chart.width, chart.height = CHART_WIDTH, CHART_HEIGHT
    if chart_type != "pie":
        # В новых версиях Excel без этого не видны подписи осей.
        chart.x_axis.delete = chart.y_axis.delete = False
    sheet.add_chart(chart, f"{get_column_letter(columns + 2)}2")


def build_spreadsheet(rows: list[list], path: Path, chart: str = "") -> None:
    """Создаёт таблицу. Первая строка становится заголовком."""
    if not rows or not all(isinstance(row, list) for row in rows):
        raise ValueError("таблица должна состоять из строк")
    if len(rows) > MAX_ROWS or max(len(row) for row in rows) > MAX_COLUMNS:
        raise ValueError("таблица слишком большая")

    workbook = Workbook()
    sheet = workbook.active
    widths: dict[int, int] = {}
    for row_number, row in enumerate(rows, start=1):
        for column, value in enumerate(row, start=1):
            if not isinstance(value, (str, int, float)):
                value = "" if value is None else str(value)
            cell = sheet.cell(row_number, column)
            cell.value = value
            if isinstance(value, str) and not SAFE_FORMULA.fullmatch(value):
                # Явно указываем тип «текст», чтобы Excel не принял значение за формулу.
                cell.data_type = "s"
                cell.quotePrefix = value.startswith(("=", "+", "-", "@"))
            widths[column] = max(widths.get(column, 0), len(str(value)))

    if len(rows) > 1:
        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor=HEADER_COLOR)
        sheet.freeze_panes = "A2"
    for column, width in widths.items():
        sheet.column_dimensions[get_column_letter(column)].width = min(width + 3, MAX_COLUMN_WIDTH)
    if chart:
        _add_chart(sheet, rows, chart)
    workbook.save(path)
