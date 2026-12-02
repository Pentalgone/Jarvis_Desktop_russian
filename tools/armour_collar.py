"""Форма и рисунок шеи, широких плеч и самого верха груди."""

import numpy as np

from armour_sculptor import (
    DARK_RED, RED, SILVER, STEEL, Sculptor, find_soft_normals, wrap_around,
)
from armour_surface import Surface, bump, line_distance, outline_distance, smoothstep

COLLAR_SIZE = (1536, 2048)
NECK_SIZE = (512, 1024)

# Строка: высота, половина ширины, глубина спереди, глубина сзади.
NECK_PROFILE = [
    (-0.62, 0.385, 0.320, 0.410), (-0.85, 0.400, 0.330, 0.430), (-1.20, 0.420, 0.330, 0.450),
]
# Плечи широкие, линия к ним идёт от самой шеи. Обрез находится уже ниже плеч.
COLLAR_PROFILE = [
    (-0.800, 0.460, 0.350, 0.480), (-0.910, 0.600, 0.390, 0.570), (-1.020, 0.880, 0.440, 0.660),
    (-1.140, 1.260, 0.520, 0.760), (-1.280, 1.580, 0.630, 0.850), (-1.480, 1.800, 0.770, 0.920),
    (-1.720, 1.900, 0.870, 0.950), (-1.980, 1.900, 0.910, 0.940), (-2.060, 1.860, 0.880, 0.900),
    (-2.080, 1.700, 0.760, 0.780),
]
EDGE_HEIGHT = -1.99

# Контуры правой половины, если смотреть прямо. Они заходят за середину.
GOLD_INSERT = [
    (0.470, -0.86), (0.560, -0.90), (0.700, -1.20), (0.640, -1.40), (0.430, -1.40),
    (0.400, -1.18),
]
THROAT = [(-0.2, -0.95), (0.13, -0.95), (0.23, -1.18), (0.16, -1.40), (-0.2, -1.40)]
# Нагрудная пластина и плечо начинаются у ключицы, но уходят за обрез.
CHEST_PLATE = [
    (-0.2, -1.47), (0.44, -1.47), (1.04, -1.40), (1.20, -1.60), (1.30, -2.20), (-0.2, -2.20),
]
NOTCH = [(-0.2, -1.50), (0.38, -1.50), (0.24, -2.20), (-0.2, -2.20)]
SHOULDER_LINES = [
    [(1.06, -1.14), (1.20, -1.36), (1.34, -1.62), (1.42, -2.10)],
    [(1.14, -1.16), (1.28, -1.38), (1.42, -1.62), (1.50, -2.10)],
]


def add_plate(work: Sculptor, outline: np.ndarray, lift: float, color=None) -> None:
    """Приподнимает пластину и отделяет её щелью. Без цвета пластина золотая."""
    inside = smoothstep(0.003, -0.003, outline)
    work.relief += lift * smoothstep(0.004, -0.014, outline)
    if color is None:
        work.paint_gold(inside)
    else:
        work.paint(inside, color, 0.3)
    work.cut_gap(outline - 0.007, 0.007, 0.018)


def add_light(work: Sculptor, distance: np.ndarray, width: float) -> None:
    """Вставляет узкую лампу в серебряной оправе."""
    work.paint(smoothstep(width * 2.2, width * 1.9, distance), SILVER, 0.3)
    work.carve(distance - width * 2.1, width * 0.3, 0.006)
    work.relief -= 0.010 * smoothstep(width * 1.5, width, distance)
    work.glow = np.maximum(work.glow, smoothstep(width * 1.1, width * 0.8, distance))


def build_neck() -> Surface:
    """Лепит шею из тёмных подвижных колец."""
    points = wrap_around(NECK_PROFILE, NECK_SIZE, 1.0)
    height = points[..., 1].copy()
    normals = find_soft_normals(points)
    work = Sculptor(points, 31)
    work.paint(np.ones(work.size), STEEL * 0.8, 0.42)
    ring = np.abs((height * 11) % 1 - 0.5)
    work.relief += 0.014 * smoothstep(0.5, 0.2, ring)
    work.shade *= 1 - 0.6 * smoothstep(0.34, 0.5, ring)
    return work.finish(normals)


def shape_shoulders(points: np.ndarray, x: np.ndarray, y: np.ndarray, front: np.ndarray) -> None:
    """Добавляет округлые мышцы плеч, ключицы и впадину посередине груди."""
    side = np.where(front, 1.0, -1.0)
    points[..., 2] += side * 0.10 * bump(np.hypot(x - 1.62, (y + 1.62) / 1.5), 0.30)
    # Между грудью и плечом проходит складка.
    crease = line_distance(x, y, SHOULDER_LINES[0])
    points[..., 2] -= side * 0.055 * bump(crease, 0.11)
    points[..., 2] += front * 0.050 * bump(np.hypot((x - 0.72) / 1.2, y + 1.98), 0.46)
    points[..., 2] -= front * 0.030 * bump(x, 0.16) * smoothstep(-1.4, -1.7, y)


def build_collar() -> Surface:
    """Лепит шею снаружи, плечи и верх груди с золотыми вставками и лампами."""
    points = wrap_around(COLLAR_PROFILE, COLLAR_SIZE, 0.88)
    x, y = np.abs(points[..., 0]).copy(), points[..., 1].copy()
    front = points[..., 2] > 0.02
    far = np.where(front, 0.0, 9.0)
    shape_shoulders(points, x, y, front)
    normals = find_soft_normals(points)
    work = Sculptor(points, 51)
    add_plate(work, outline_distance(x, y, THROAT) + far, 0.012, DARK_RED)
    for line in (
        [(-0.1, -1.13), (0.08, -1.13), (0.19, -1.06)], [(-0.1, -1.24), (0.09, -1.24), (0.21, -1.17)],
        [(0.26, -0.90), (0.34, -1.16), (0.28, -1.42)], [(0.35, -0.88), (0.39, -1.06)],
    ):
        work.carve(line_distance(x, y, line) + far, 0.0055, 0.011)
    chest = outline_distance(x, y, CHEST_PLATE) + far
    add_plate(work, chest, 0.026, RED)
    notch = outline_distance(x, y, NOTCH) + far
    work.relief -= 0.014 * smoothstep(0.030, -0.030, notch)
    work.paint(smoothstep(0.004, -0.004, notch), DARK_RED, 0.27)
    work.carve(notch, 0.006, 0.010)
    for line in SHOULDER_LINES:
        work.carve(line_distance(x, y, line), 0.007, 0.018)
    # Слои на плече изогнуты вместе с мышцей.
    outside = smoothstep(1.44, 1.52, x)
    for level in (-1.46, -1.56, -1.66):
        bend = y - level + 0.22 * (x - 1.5) + 0.10 * points[..., 2] ** 2
        work.carve(bend, 0.007, 0.016, outside)
    for shift in (0.0, 0.08, 0.16):
        ridge = [(0.74 + shift, -1.02 - shift * 0.4), (0.82 + shift, -1.36)]
        work.carve(line_distance(x, y, ridge) + far, 0.0055, 0.012)
    add_plate(work, outline_distance(x, y, GOLD_INSERT) + far, 0.024)
    add_light(work, line_distance(x, y, [(0.535, -1.16), (0.575, -1.25)]) + far, 0.021)
    work.paint(smoothstep(EDGE_HEIGHT, EDGE_HEIGHT - 0.005, y), STEEL * 0.4, 0.5)
    work.cut_gap(y - EDGE_HEIGHT, 0.007, 0.014)
    back = np.where(front, 9.0, 0.0)
    for line in (
        [(0.20, -0.85), (0.30, -1.4), (0.24, -2.1)], [(0.26, -1.3), (0.9, -1.22), (1.3, -1.4)],
        [(0.28, -1.75), (1.4, -1.68)],
    ):
        work.carve(line_distance(x, y, line) + back, 0.007, 0.015)
    return work.finish(normals)
