"""Мастерская для деталей брони: заготовка, краска, следы щётки, швы и винты."""

import numpy as np

from armour_surface import (
    GROOVE_LIGHT, Surface, blur, bump, curve, find_normals, normalize, smooth_noise, smoothstep,
)

# Цвета металла в линейном виде, как их ждёт видеокарта, переводятся при сохранении.
RED = np.array([0.50, 0.035, 0.045])
DARK_RED = np.array([0.34, 0.02, 0.03])
GOLD = np.array([0.78, 0.50, 0.19])
SILVER = np.array([0.46, 0.48, 0.52])
STEEL = np.array([0.16, 0.165, 0.18])


def wrap_around(
    profile: list[tuple[float, ...]], size: tuple[int, int], power: float,
    back_bottom: float = 0.0, square_jaw: float = 0.0,
) -> np.ndarray:
    """Строит гладкую заготовку: сечения нужной ширины и глубины на разной высоте."""
    rows, columns = size
    heights, widths, fronts, backs = (list(values) for values in zip(*profile))
    # Расстояние вдоль профиля: рядом с макушкой строки идут так же часто, как внизу.
    steps = np.hypot(np.diff(heights), np.diff(fronts))
    places = np.concatenate([[0], np.cumsum(steps)])
    down = np.linspace(0, places[-1], rows)[:, None]
    around = np.linspace(-np.pi, np.pi, columns)[None, :]
    height = curve(places, heights, down)
    sine, cosine = np.sin(around), np.cos(around)
    depth = np.where(
        cosine > 0, curve(places, fronts, down), curve(places, backs, down))
    # Сечение похоже на прямоугольник со скруглёнными углами. У челюсти углы острее.
    corner = power - 0.20 * smoothstep(0.0, -0.5, height) * (cosine > 0) * square_jaw
    x = curve(places, widths, down) * np.sign(sine) * np.abs(sine) ** corner
    z = depth * np.sign(cosine) * np.abs(cosine) ** corner
    lift = back_bottom * smoothstep(-0.05, -0.95, cosine) * smoothstep(0.1, profile[-1][0], height)
    return np.stack(np.broadcast_arrays(x, height + lift, z), axis=2)


def brushed(size: tuple[int, int], seed: int) -> np.ndarray:
    """Создаёт следы щётки на металле: короткие полосы сверху вниз."""
    fine = smooth_noise(size, (40, 1400), seed)
    wide = smooth_noise(size, (9, 260), seed + 1)
    return fine * 0.85 + wide * 0.15


def wear(size: tuple[int, int], seed: int) -> np.ndarray:
    """Создаёт едва заметные пятна, чтобы краска не выглядела пластиком."""
    return (smooth_noise(size, (24, 24), seed) * 0.5
            + smooth_noise(size, (110, 110), seed + 1) * 0.5)


class Sculptor:
    """Красит деталь и вырезает на ней швы, не трогая остальные."""

    def __init__(self, points: np.ndarray, seed: int, shell=RED, plate=GOLD) -> None:
        self.points = points
        self.plate = plate
        self.size = points.shape[:2]
        self.relief = np.zeros(self.size)
        self.shade = np.ones(self.size)
        self.glow = np.zeros(self.size)
        self.color = np.broadcast_to(shell, points.shape).copy()
        self.metal = np.ones(self.size)
        self.roughness = np.full(self.size, 0.30)
        self.brush = brushed(self.size, seed)
        self.spots = wear(self.size, seed + 5)

    def paint(
        self, mask: np.ndarray, color: np.ndarray, roughness: float, metal: float = 1.0,
    ) -> None:
        """Красит часть детали. В маске 0 — не красить, 1 — красить полностью."""
        self.color += (color - self.color) * mask[..., None]
        self.roughness += (roughness - self.roughness) * mask
        self.metal += (metal - self.metal) * mask

    def paint_gold(self, mask: np.ndarray) -> None:
        """Покрывает часть детали золотом или другим металлом со следами щётки."""
        self.paint(mask, self.plate, 0.34)
        self.roughness += mask * (self.brush - 0.5) * 0.20
        self.color *= 1 + (mask * (self.brush - 0.5) * 0.06)[..., None]
        self.relief += mask * (self.brush - 0.5) * 0.0004

    def carve(self, distance: np.ndarray, width: float, depth: float, where=1.0) -> None:
        """Вырезает шов. distance — расстояние до его середины."""
        groove = bump(distance, width) * where
        self.relief -= groove * depth
        self.shade *= 1 - groove * (1 - GROOVE_LIGHT)

    def cut_gap(self, distance: np.ndarray, width: float, depth: float, where=1.0) -> None:
        """Вырезает сквозную щель, в которой видно только тёмное нутро."""
        self.carve(distance, width, depth, where)
        self.paint(bump(distance, width * 0.8) * where, STEEL * 0.15, 0.7)

    def add_screw(self, distance: np.ndarray, radius: float) -> None:
        """Добавляет винт: кольцо вокруг и прорезь посередине."""
        self.carve(distance - radius, radius * 0.22, 0.008)
        self.carve(distance, radius * 0.34, 0.010)
        self.paint(smoothstep(radius, radius * 0.75, distance), STEEL, 0.3)

    def finish(self, normals: np.ndarray) -> Surface:
        """Накладывает рельеф на форму и возвращает готовую деталь."""
        points = self.points + normals * self.relief[..., None]
        color = self.color * (0.93 + 0.14 * self.spots)[..., None]
        roughness = self.roughness + (self.spots - 0.5) * 0.12
        # Картинки хранят цвет для глаза, а не количество света.
        encoded = np.clip(color, 0, 1) ** (1 / 2.2)
        soft = self.points + normals * blur(self.relief, 5)[..., None]
        return Surface(
            points, soft, encoded, self.metal, roughness, self.shade, np.clip(self.glow, 0, 1))


def find_soft_normals(points: np.ndarray) -> np.ndarray:
    """Находит сглаженное направление поверхности. По нему приподнимаются пластины."""
    normals = find_normals(points)
    soft = np.stack([blur(normals[..., axis], 4) for axis in range(3)], axis=2)
    return normalize(soft)
