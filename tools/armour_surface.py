"""Инструменты для лепки брони: кривые, контуры, рельеф и сохранение деталей.

Каждая деталь брони — прямоугольная сетка, которая обёрнута вокруг формы, как лист
бумаги вокруг бутылки. Форму видно по точкам сетки, а мелкие швы и фаски записаны
в карту нормалей: она подсказывает видеокарте, куда повёрнут каждый пиксель.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

TEXTURE_QUALITY = 93
GROOVE_LIGHT = 0.42


@dataclass
class Surface:
    """Одна деталь: точки, цвет, металл, шероховатость, тень и свечение.

    В soft_points мелкий рельеф сглажен: редкая сетка превратила бы его в зазубрины.
    """

    points: np.ndarray
    soft_points: np.ndarray
    color: np.ndarray
    metal: np.ndarray
    roughness: np.ndarray
    shade: np.ndarray
    glow: np.ndarray


def smoothstep(low: float, high: float, values: np.ndarray) -> np.ndarray:
    """Плавно переходит от 0 до 1 между двумя числами."""
    part = np.clip((values - low) / (high - low), 0, 1)
    return part * part * (3 - 2 * part)


def bump(distance: np.ndarray, width: float) -> np.ndarray:
    """Возвращает мягкий холмик высотой 1 вокруг нулевого расстояния."""
    return np.exp(-((distance / width) ** 2))


def _find_slopes(places: np.ndarray, values: np.ndarray) -> np.ndarray:
    # Наклоны выбираем так, чтобы кривая не выгибалась за пределы заданных чисел.
    steps = np.diff(places)
    rises = np.diff(values) / steps
    slopes = np.zeros_like(values)
    same = rises[:-1] * rises[1:] > 0
    first = 2 * steps[1:] + steps[:-1]
    second = steps[1:] + 2 * steps[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        middle = (first + second) / (first / rises[:-1] + second / rises[1:])
    slopes[1:-1] = np.where(same, middle, 0)
    slopes[0], slopes[-1] = rises[0], rises[-1]
    return slopes


def curve(places: list[float], values: list[float], wanted: np.ndarray) -> np.ndarray:
    """Проводит плавную кривую через точки и находит её значения."""
    x, y = np.array(places, float), np.array(values, float)
    slopes = _find_slopes(x, y)
    wanted = np.clip(wanted, x[0], x[-1])
    index = np.clip(np.searchsorted(x, wanted) - 1, 0, len(x) - 2)
    step = x[index + 1] - x[index]
    part = (wanted - x[index]) / step
    rest = 1 - part
    return (
        y[index] * (1 + 2 * part) * rest ** 2 + slopes[index] * step * part * rest ** 2
        + y[index + 1] * part ** 2 * (3 - 2 * part)
        - slopes[index + 1] * step * part ** 2 * rest)


def line_distance(x: np.ndarray, y: np.ndarray, points: list[tuple[float, float]]) -> np.ndarray:
    """Находит расстояние до ломаной линии."""
    nearest = np.full(x.shape, np.inf)
    for (start_x, start_y), (end_x, end_y) in zip(points, points[1:]):
        side_x, side_y = end_x - start_x, end_y - start_y
        length = max(side_x ** 2 + side_y ** 2, 1e-12)
        part = np.clip(((x - start_x) * side_x + (y - start_y) * side_y) / length, 0, 1)
        distance = (x - start_x - part * side_x) ** 2 + (y - start_y - part * side_y) ** 2
        nearest = np.minimum(nearest, distance)
    return np.sqrt(nearest)


def outline_distance(x: np.ndarray, y: np.ndarray, points: list[tuple[float, float]]) -> np.ndarray:
    """Находит расстояние до края контура. Внутри контура оно отрицательное."""
    closed = [*points, points[0]]
    inside = np.zeros(x.shape, bool)
    for (start_x, start_y), (end_x, end_y) in zip(closed, closed[1:]):
        if start_y == end_y:
            continue
        crosses = (start_y > y) != (end_y > y)
        border = start_x + (y - start_y) * (end_x - start_x) / (end_y - start_y)
        inside ^= crosses & (x < border)
    distance = line_distance(x, y, closed)
    return np.where(inside, -distance, distance)


def facets(
    x: np.ndarray, y: np.ndarray, points: dict[str, tuple[float, float, float]],
    triangles: list[str],
) -> np.ndarray:
    """Строит гранёную поверхность из треугольников. Вне их высота неизвестна (nan).

    Треугольник записан названиями вершин через пробел.
    """
    height = np.full(x.shape, np.nan)
    for triangle in triangles:
        first, second, third = (points[name] for name in triangle.split())
        area = ((second[1] - third[1]) * (first[0] - third[0])
                + (third[0] - second[0]) * (first[1] - third[1]))
        one = ((second[1] - third[1]) * (x - third[0])
               + (third[0] - second[0]) * (y - third[1])) / area
        two = ((third[1] - first[1]) * (x - third[0])
               + (first[0] - third[0]) * (y - third[1])) / area
        three = 1 - one - two
        covered = (one >= -1e-6) & (two >= -1e-6) & (three >= -1e-6) & np.isnan(height)
        height[covered] = (one * first[2] + two * second[2] + three * third[2])[covered]
    return height


def blur(values: np.ndarray, radius: int) -> np.ndarray:
    """Размывает таблицу. Три прохода простого среднего почти равны точному размытию."""
    result = values.astype(np.float64)
    size = 2 * radius + 1
    for _ in range(3):
        for axis in (0, 1):
            edges = [(radius + 1, radius) if number == axis else (0, 0) for number in (0, 1)]
            total = np.cumsum(np.pad(result, edges, mode="edge"), axis=axis)
            high = np.take(total, range(size, total.shape[axis]), axis=axis)
            low = np.take(total, range(total.shape[axis] - size), axis=axis)
            result = (high - low) / size
    return result


def smooth_noise(shape: tuple[int, int], cells: tuple[int, int], seed: int) -> np.ndarray:
    """Создаёт плавный шум от 0 до 1. Чем больше клеток, тем он мельче."""
    random = np.random.default_rng(seed)
    small = Image.fromarray((random.random(cells) * 255).astype(np.uint8))
    return np.asarray(small.resize(shape[::-1], Image.Resampling.BICUBIC), float) / 255


def find_normals(points: np.ndarray) -> np.ndarray:
    """Находит, куда повёрнута поверхность в каждой точке сетки."""
    down = np.gradient(points, axis=0)
    # По кругу сетка замкнута, поэтому у шва берём соседа с другого края.
    ring = np.concatenate([points[:, -2:-1], points, points[:, 1:2]], axis=1)
    across = (ring[:, 2:] - ring[:, :-2]) / 2
    normals = np.cross(down, across)
    length = np.linalg.norm(normals, axis=2, keepdims=True)
    return normals / np.maximum(length, 1e-12)


def normalize(vectors: np.ndarray) -> np.ndarray:
    """Делает длину каждого вектора равной единице."""
    return vectors / np.maximum(np.linalg.norm(vectors, axis=2, keepdims=True), 1e-9)


def find_details(surface: Surface) -> np.ndarray:
    """Показывает, насколько мелкий рельеф отклоняет поверхность от гладкой формы.

    На ровных местах отклонение равно нулю. Поэтому металл остаётся гладким,
    хотя в картинке всего 256 оттенков.
    """
    exact = find_normals(surface.points)
    smooth = find_normals(surface.soft_points)
    across = np.gradient(surface.soft_points, axis=1)
    across = normalize(across - smooth * np.sum(across * smooth, axis=2, keepdims=True))
    # Третья сторона направлена вниз по сетке, как вторая координата картинки.
    down = np.cross(across, smooth)
    return np.stack(
        [np.sum(exact * side, axis=2) for side in (across, down, smooth)], axis=2)


def save_surface(folder: Path, name: str, surface: Surface, mesh: tuple[int, int]) -> None:
    """Сохраняет точки сетки и три картинки: цвет, нормали и свойства металла."""
    normals = normalize(find_details(surface))
    normals[:2] = normals[-2:] = (0, 0, 1)
    rows = np.linspace(0, surface.points.shape[0] - 1, mesh[0]).round().astype(int)
    columns = np.linspace(0, surface.points.shape[1] - 1, mesh[1]).round().astype(int)
    grid = surface.soft_points[np.ix_(rows, columns)].astype("<f4")
    (folder / f"{name}.bin").write_bytes(grid.tobytes())
    # В картинке красный, зелёный и синий — это тень, шероховатость и свечение.
    values = np.stack([surface.shade, surface.roughness, surface.glow], axis=2)
    # Прозрачность цвета хранит металл: половина — пластик или стекло, полная — металл.
    color = np.dstack([surface.color, 0.5 + surface.metal / 2])
    for kind, image in (
        ("color", color), ("normal", normals * 0.5 + 0.5), ("surface", values),
    ):
        pixels = (np.clip(image, 0, 1) * 255).round().astype(np.uint8)
        # Нормали храним без потерь, иначе на гладком металле появились бы пятна.
        Image.fromarray(pixels).save(
            folder / f"{name}_{kind}.webp", quality=TEXTURE_QUALITY, method=6,
            lossless=kind == "normal")
