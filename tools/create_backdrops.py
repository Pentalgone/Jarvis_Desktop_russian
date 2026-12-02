"""Рисует фон для каждой темы: складки материала, на которые падает свет.

Рядом сохраняется размытая копия. На ней построено матовое стекло панелей: так оно
не нагружает видеокарту, хотя выглядит как настоящее размытие.

Запуск: python tools/create_backdrops.py
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

TARGET_FOLDER = Path(__file__).resolve().parent.parent / "user_interface" / "images" / "backdrops"
SIZE = (2560, 1600)
GLASS_WIDTH = 960
GLASS_BLUR = 26
QUALITY = 90


@dataclass
class Fabric:
    """Материал фона.

    angle — направление складок, folds — сколько их, sharpness — насколько острые гребни.
    key и rim — цвета двух источников света, gloss — насколько блестит материал.
    """

    name: str
    seed: int
    angle: float
    folds: float
    sharpness: float
    base: tuple[float, float, float]
    key: tuple[float, float, float]
    rim: tuple[float, float, float]
    gloss: float
    warp: float


FABRICS = [
    Fabric("graphite", 41, -0.70, 0.95, 1.5, (0.016, 0.017, 0.019), (0.80, 0.83, 0.90),
           (1.00, 0.36, 0.06), 9, 0.75),
    Fabric("crimson", 8, -0.86, 1.05, 1.7, (0.060, 0.003, 0.006), (1.00, 0.085, 0.075),
           (1.30, 0.50, 0.09), 12, 0.62),
    Fabric("plum", 41, -0.48, 0.90, 1.2, (0.030, 0.012, 0.046), (0.74, 0.46, 1.06),
           (1.25, 0.42, 0.46), 8, 0.95),
]


def wave_noise(x: np.ndarray, y: np.ndarray, seed: int, count: int = 5) -> np.ndarray:
    """Складывает несколько плавных волн в разных направлениях."""
    random = np.random.default_rng(seed)
    total = np.zeros_like(x)
    for number in range(count):
        turn, shift = random.uniform(0, 2 * np.pi, 2)
        scale = 1.1 * 1.55 ** number
        total += np.sin((x * np.cos(turn) + y * np.sin(turn)) * scale + shift) / 1.5 ** number
    return total / 2.2


def create_height(fabric: Fabric, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Строит рельеф: длинные складки, которые изгибаются и сходятся."""
    along = x * np.cos(fabric.angle) + y * np.sin(fabric.angle)
    across = -x * np.sin(fabric.angle) + y * np.cos(fabric.angle)
    bend = fabric.warp * wave_noise(along * 0.62, across * 0.55, fabric.seed)
    fine = 0.10 * wave_noise(along * 1.5, across * 1.9, fabric.seed + 1)
    phase = (across + bend + fine) * fabric.folds
    fold = 0.5 + 0.5 * np.sin(phase * np.pi)
    # Степень делает гребни узкими, а впадины широкими, как у тяжёлой ткани.
    large = fold ** (1 + fabric.sharpness)
    # Мелкие заломы идут вдоль больших складок и есть не везде.
    crease = 0.5 + 0.5 * np.sin(phase * np.pi * 3.1 + along * 1.1 + bend * 4)
    strength = smooth(0.5 + 0.6 * wave_noise(along * 0.6, across * 0.6, fabric.seed + 2))
    return large * (0.45 + 0.55 * strength) + 0.055 * crease ** 3 * strength ** 2


def normalize(vector: tuple[float, float, float]) -> np.ndarray:
    """Делает длину вектора равной единице."""
    result = np.array(vector, float)
    return result / np.linalg.norm(result)


def light_surface(fabric: Fabric, height: np.ndarray, step: float) -> np.ndarray:
    """Освещает рельеф двумя лампами: основной и цветной сбоку."""
    slope_y, slope_x = np.gradient(height, step)
    depth = 0.62
    normal = np.dstack([-slope_x * depth, slope_y * depth, np.ones_like(height)])
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    view = np.array([0.0, 0.0, 1.0])
    color = np.zeros((*height.shape, 3))
    for direction, tint, power, sharp in (
        ((-0.72, 0.80, 0.30), fabric.key, 1.0, 1.0), ((0.95, -0.42, 0.10), fabric.rim, 0.75, 2.6),
    ):
        source = normalize(direction)
        diffuse = np.clip(normal @ source, 0, 1)
        half = normalize(tuple(source + view))
        shine = np.clip(normal @ half, 0, 1) ** (fabric.gloss * sharp)
        # Цветной свет остаётся только на крутых гранях.
        light = 0.16 * diffuse ** (2.2 * sharp) + 0.62 * shine * diffuse
        color += (light * power)[..., None] * np.array(tint)
    # В глубине складок темно.
    hollow = 0.05 + 0.95 * smooth(height * 1.5) ** 1.3
    return (np.array(fabric.base) * 0.6 + color) * hollow[..., None]


def smooth(values: np.ndarray) -> np.ndarray:
    """Плавно переводит числа в промежуток от 0 до 1."""
    part = np.clip(values, 0, 1)
    return part * part * (3 - 2 * part)


def create_backdrop(fabric: Fabric) -> Image.Image:
    """Рисует готовый фон со светом, затемнением и мелким зерном."""
    width, height = SIZE
    # Вдвое крупнее, а потом уменьшаем: края складок получаются чистыми.
    x, y = np.meshgrid(
        np.linspace(-1.6, 1.6, width), np.linspace(-1.0, 1.0, height))
    relief = create_height(fabric, x * 1.25, y * 1.25)
    color = light_surface(fabric, relief, 3.2 * 1.25 / width)
    # Свет падает на правый верхний и левый нижний углы, середина остаётся тихой.
    place = 0.20 + 1.15 * np.exp(-((x - 1.20) ** 2 + (y + 0.85) ** 2) / 0.95)
    place += 0.75 * np.exp(-((x + 1.50) ** 2 + (y - 0.75) ** 2) / 0.65)
    color *= (0.62 * place)[..., None]
    color = color / (1 + color * 0.4)
    encoded = np.clip(color, 0, 1) ** (1 / 2.2)
    random = np.random.default_rng(fabric.seed)
    grain = random.normal(0, 1, relief.shape)[..., None]
    encoded = encoded + grain * (0.008 + 0.010 * encoded.mean(axis=2, keepdims=True))
    return Image.fromarray((np.clip(encoded, 0, 1) * 255).round().astype(np.uint8))


def main() -> None:
    """Создаёт чёткий и размытый фон для каждой темы."""
    TARGET_FOLDER.mkdir(parents=True, exist_ok=True)
    for fabric in FABRICS:
        image = create_backdrop(fabric)
        image.save(TARGET_FOLDER / f"{fabric.name}.webp", quality=QUALITY, method=6)
        small = image.resize((GLASS_WIDTH, GLASS_WIDTH * SIZE[1] // SIZE[0]), Image.Resampling.LANCZOS)
        glass = small.filter(ImageFilter.GaussianBlur(GLASS_BLUR))
        glass.save(TARGET_FOLDER / f"{fabric.name}_glass.webp", quality=QUALITY, method=6)
        print(fabric.name)


if __name__ == "__main__":
    main()
