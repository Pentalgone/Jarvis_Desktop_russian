"""Калькулятор для примеров, записанных словами или знаками."""

import ast
import re
from decimal import Decimal, DecimalException, localcontext

MAX_EXPRESSION_LENGTH = 200
MAX_POWER = 1000
MAX_RESULT_DIGITS = 30

NUMBER = r"(\d+(?:\.\d+)?)"
WORD_REPLACEMENTS = [
    (rf"{NUMBER}\s*(?:%|процент\w*)\s+от\s+{NUMBER}", r"(\1 * \2 / 100)"),
    (rf"корень\s+(?:квадратный\s+)?из\s+{NUMBER}", r"(\1 ** 0.5)"),
    (r"умножить\s+на|умножь\s+на|умноженное\s+на|[×х]", " * "),
    (r"разделить\s+на|раздели\s+на|делить\s+на|поделить\s+на|[÷:]", " / "),
    (r"в\s+степени|\^", " ** "),
    (r"плюс", " + "),
    (r"минус|[−–]", " - "),
    (rf"{NUMBER}\s+на\s+{NUMBER}", r"\1 * \2"),
]


class CalculationError(Exception):
    """Пример нельзя посчитать."""


def _evaluate(node: ast.AST) -> Decimal:
    """Считает только числа и арифметику. Другой код выполнить нельзя."""
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _evaluate(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise CalculationError("на ноль делить нельзя")
            return left / right
        # Огромная степень может надолго занять процессор, поэтому есть предел.
        if isinstance(node.op, ast.Pow) and abs(right) <= MAX_POWER:
            return left ** right
    raise CalculationError("я не смог разобрать этот пример")


def _format_number(value: Decimal) -> str:
    if not value.is_finite() or abs(value.adjusted()) > MAX_RESULT_DIGITS:
        raise CalculationError("число получилось слишком большим или слишком маленьким")
    rounded = round(value, 10)
    if rounded == 0:
        return "0"
    return f"{rounded.normalize():f}".replace(".", ",")


def calculate(expression: str) -> str:
    """Возвращает ответ строкой или сообщает, почему пример нельзя посчитать."""
    if not expression.strip() or len(expression) > MAX_EXPRESSION_LENGTH:
        raise CalculationError("я не нашёл здесь пример")

    prepared = re.sub(r"(\d),(\d)", r"\1.\2", expression.lower())
    for pattern, replacement in WORD_REPLACEMENTS:
        prepared = re.sub(pattern, replacement, prepared)

    try:
        tree = ast.parse(prepared.strip(" =?."), mode="eval")
        with localcontext() as context:
            context.prec = 50
            return _format_number(_evaluate(tree))
    except (SyntaxError, ValueError, DecimalException, RecursionError, MemoryError) as error:
        raise CalculationError("я не смог посчитать этот пример") from error
