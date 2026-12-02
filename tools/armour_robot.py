"""Лепит голову и плечи робота по его описанию из armour_designs.py."""

import numpy as np

from armour_collar import COLLAR_PROFILE, EDGE_HEIGHT, SHOULDER_LINES, shape_shoulders
from armour_designs import Design, Line
from armour_helmet import HELMET_BACK_BOTTOM, HELMET_PROFILE
from armour_sculptor import STEEL, Sculptor, find_soft_normals, wrap_around
from armour_surface import (
    Surface, blur, bump, curve, line_distance, outline_distance, smoothstep,
)

HEAD_SIZE = (2048, 2048)
COLLAR_SIZE = (1536, 2048)
STRIPE_YELLOW = np.array([0.62, 0.34, 0.010])
STRIPE_WIDTH = 0.15
# На столько скругляются углы стёкол и глаз.
ROUNDING = 0.012
HEXAGON_SIZE = 0.115
SCALE_SIZE = (0.13, 0.085)
Place = tuple[np.ndarray, np.ndarray, np.ndarray]


def get_color(design: Design, name: str) -> np.ndarray:
    """Возвращает цвет робота по названию."""
    return np.array(getattr(design.look, name))


def get_profile(design: Design) -> list[tuple[float, ...]]:
    """Меняет пропорции обычной головы, но оставляет их человеческими."""
    top, cheek, jaw, depth, back_depth = design.sizes
    heights = np.array([row[0] for row in HELMET_PROFILE])
    scales = curve([-1.0, -0.35, 0.30, 1.0], [jaw, cheek, top, top], heights)
    return [
        (height, width * scale, front * depth, back * back_depth)
        for (height, width, front, back), scale in zip(HELMET_PROFILE, scales)
    ]


def start_sculpting(design: Design, points: np.ndarray, seed: int) -> Sculptor:
    """Готовит деталь из основного металла робота."""
    work = Sculptor(points, seed, get_color(design, "shell"), get_color(design, "plate"))
    work.roughness[:] = design.look.roughness
    # Даже у окрашенного металла видны слабые следы полировки.
    work.roughness += (work.brush - 0.5) * 0.07
    return work


def paint_plate(work: Sculptor, design: Design, mask: np.ndarray, name: str) -> None:
    """Красит пластину: корпус гладкий, а накладки покрыты следами щётки."""
    if name in ("shell", "dark"):
        work.paint(mask, get_color(design, name), design.look.roughness)
    else:
        previous, work.plate = work.plate, get_color(design, name)
        work.paint_gold(mask)
        work.plate = previous


def wear_edge(work: Sculptor, edge: np.ndarray, color: np.ndarray) -> None:
    """Стирает краску на кромке пластины. Сильнее там, где на металле есть пятна."""
    worn = bump(edge + 0.0055, 0.0032) * smoothstep(0.36, 0.64, work.spots)
    bright = np.clip(color * 1.5 + 0.10, 0, 0.9)
    work.paint(worn * 0.8, bright, 0.22)


def add_plates(
    work: Sculptor, design: Design, plates: list[tuple[Line, str, float]], place: Place,
) -> np.ndarray:
    """Добавляет пластины с фаской и возвращает расстояние до ближайшей из них."""
    x, y, far = place
    nearest = np.full(work.size, 9.0)
    for outline, name, lift in plates:
        edge = outline_distance(x, y, outline) + far
        nearest = np.minimum(nearest, edge)
        # Сначала крутая фаска, потом пологий скат. Так же сделана маска Джарвиса.
        work.relief += lift * (
            0.72 * smoothstep(0.004, -0.010, edge) + 0.28 * smoothstep(-0.008, -0.045, edge))
        paint_plate(work, design, smoothstep(0.002, -0.003, edge), name)
        work.cut_gap(edge - 0.006, 0.006, 0.024)
        wear_edge(work, edge, get_color(design, name))
        if abs(lift) >= 0.03:
            # Второй тонкий шов повторяет контур крупной пластины.
            work.carve(edge + 0.026, 0.0028, 0.005)
    return nearest


def add_glass(work: Sculptor, outline: np.ndarray, design: Design) -> None:
    """Утапливает стекло в тонкую металлическую оправу."""
    edge = outline - ROUNDING
    work.relief += 0.012 * bump(edge - 0.016, 0.010)
    work.paint(smoothstep(0.025, 0.021, edge), get_color(design, "trim"), 0.24)
    work.cut_gap(edge - 0.029, 0.005, 0.014)
    work.relief -= 0.016 * smoothstep(0.008, -0.004, edge)
    look = design.look
    inside = smoothstep(0.003, -0.003, edge)
    work.paint(inside, np.array(look.visor), 0.07, metal=look.visor_metal)
    # Стекло гладкое: на нём нет следов от пластин, на которые оно поставлено.
    work.shade = np.where(edge < -0.004, 1.0, work.shade)


def add_glow_line(work: Sculptor, distance: np.ndarray, width: float) -> None:
    """Вырезает желобок и кладёт в него полоску света."""
    work.carve(distance, width * 1.8, 0.012)
    work.glow = np.maximum(work.glow, smoothstep(width * 1.1, width * 0.75, distance))


def add_stripes(work: Sculptor, limits: tuple[float, float], place: Place) -> None:
    """Красит ленту с косыми жёлто-чёрными полосами и стирает её до металла."""
    x, y, far = place
    low, high = limits
    inside = smoothstep(low - 0.003, low + 0.003, y - far)
    inside *= smoothstep(high + 0.003, high - 0.003, y) * smoothstep(0.215, 0.205, x)
    phase = ((x + y) / STRIPE_WIDTH) % 1
    is_yellow = smoothstep(0.0, 0.03, phase) * smoothstep(0.53, 0.5, phase)
    inside *= 1 - smoothstep(0.50, 0.66, work.spots)
    work.paint(inside, STEEL * 0.2, 0.5, metal=0.4)
    work.paint(inside * is_yellow, STRIPE_YELLOW, 0.45, metal=0.4)


def find_hexagon_edge(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Находит расстояние до края ближайшей шестигранной ячейки."""
    step = np.array([1.0, np.sqrt(3)]) * HEXAGON_SIZE
    distances = []
    for shift in (0.0, 0.5):
        local_x = np.abs((x / step[0] + shift) % 1 - 0.5) * step[0]
        local_y = np.abs((y / step[1] + shift) % 1 - 0.5) * step[1]
        reach = np.maximum(local_x, local_x * 0.5 + local_y * np.sqrt(3) / 2)
        distances.append(HEXAGON_SIZE / 2 - reach)
    return np.maximum(*distances)


def add_scales(work: Sculptor, x: np.ndarray, y: np.ndarray, where: np.ndarray) -> None:
    """Покрывает поверхность чешуёй: ряды сдвинуты, нижний край каждой чешуйки острый."""
    width, height = SCALE_SIZE
    row = np.floor(y / height)
    local_x = (x / width + (row % 2) * 0.5) % 1 - 0.5
    local_y = y / height - row
    tip = local_y - 2.4 * local_x ** 2
    work.relief += 0.010 * where * smoothstep(0.0, 0.9, 1 - local_y)
    work.carve(np.abs(tip - 0.04) * height, 0.0045, 0.011, where)


def add_vents(work: Sculptor, design: Design, place: Place, where: np.ndarray) -> None:
    """Врезает решётки: рамка из металла, а внутри тёмные наклонные прорези."""
    _, y, z = place
    for center_z, center_y, width, height, count in design.vents:
        slope = 0.18 * (z - center_z)
        shift_y = y - center_y - slope
        reach = np.maximum(np.abs(z - center_z) - width / 2, np.abs(shift_y) - height / 2)
        work.relief += 0.016 * smoothstep(0.034, 0.022, reach) * where
        paint_plate(work, design, smoothstep(0.030, 0.026, reach) * where, "trim")
        work.carve(reach - 0.036, 0.005, 0.016, where)
        inside = smoothstep(0.004, -0.004, reach) * where
        work.relief -= 0.024 * inside
        phase = np.abs((shift_y / height + 0.5) * count % 1 - 0.5)
        slot = smoothstep(0.16, 0.28, phase) * inside
        work.paint(slot, STEEL * 0.12, 0.7)
        work.relief -= 0.018 * slot
        work.shade *= 1 - 0.5 * slot


def shape_ridges(points: np.ndarray, design: Design, place: Place) -> None:
    """Выдавливает на лице острые рёбра с ровными склонами, как у маски Джарвиса."""
    x, y, z = place
    facing = smoothstep(0.02, 0.26, z)
    total = np.zeros(x.shape)
    for line, width, height in design.ridges:
        total += height * np.clip(1 - line_distance(x, y, line) / width, 0, 1)
    # Совсем лёгкое размытие снимает зубцы, но рёбра остаются острыми.
    points[..., 2] += blur(total * facing, 2)


def build_helmet(design: Design) -> Surface:
    """Лепит голову: грани, пластины, стекло, глаза, линии света, решётки и швы."""
    points = wrap_around(
        get_profile(design), HEAD_SIZE, design.power, HELMET_BACK_BOTTOM, square_jaw=0.7)
    x, y, z = np.abs(points[..., 0]).copy(), points[..., 1].copy(), points[..., 2].copy()
    far = np.where(z > 0.02, 0.0, 9.0)
    place = (x, y, far)
    shape_ridges(points, design, (x, y, z))
    normals = find_soft_normals(points)
    work = start_sculpting(design, points, design.seed)
    face = add_plates(work, design, design.plates, place)
    if design.stripes:
        add_stripes(work, design.stripes, place)
    for line in design.lines:
        work.carve(line_distance(x, y, line) + far, 0.0050, 0.014)
    for outline in design.glass:
        add_glass(work, outline_distance(x, y, outline) + far, design)
    for outline in design.eyes:
        eye = outline_distance(x, y, outline) + far - ROUNDING * 0.5
        # Рядом с глазом стекло слегка светится, поэтому свет кажется глубоким.
        halo = 0.26 * smoothstep(0.040, 0.0, eye) * smoothstep(0.0, 0.004, eye)
        work.glow = np.maximum(work.glow, np.maximum(halo, smoothstep(0.003, -0.003, eye)))
    for line, width in design.glow_lines:
        add_glow_line(work, line_distance(x, y, line) + far, width)
    for screw_x, screw_y in design.screws:
        work.add_screw(np.hypot(x - screw_x, y - screw_y) + far, 0.0165)
    carve_sides(work, design, (x, y, z), face)
    return work.finish(normals)


def carve_sides(work: Sculptor, design: Design, place: Place, face: np.ndarray) -> None:
    """Прорабатывает бока и затылок: узор, диски на висках, решётки, швы и гребень."""
    x, y, z = place
    shell = smoothstep(0.02, 0.05, face)
    side = np.where(x > 0.28, 0.0, 9.0)
    outside = shell * np.where(side < 1, 1.0, 0.0)
    if design.pattern == "hexagons":
        work.carve(find_hexagon_edge(z, y), 0.0045, 0.012, outside)
    elif design.pattern == "scales":
        add_scales(work, z, y, outside * smoothstep(0.10, 0.0, z))
    # Рамка вокруг лица и приподнятый гребень на макушке.
    work.carve(face - 0.052, 0.0045, 0.012, smoothstep(0.26, 0.36, x) * shell)
    top = smoothstep(0.30, 0.55, y) * np.where(z < 0.40, 1.0, 0.0) * shell
    work.relief += 0.018 * smoothstep(0.205, 0.185, x) * top
    work.carve(x - 0.205, 0.005, 0.015, top)
    if design.ear:
        outside = outside * add_ear(work, design, np.hypot(z + 0.07, y - 0.02) + side)
    for line in design.side_lines:
        distance = line_distance(z, y, line)
        # С одной стороны шва край чуть выше, поэтому панели лежат внахлёст.
        work.relief += 0.006 * bump(distance - 0.016, 0.012) * outside
        work.carve(distance, 0.0050, 0.016, outside)
    add_vents(work, design, place, outside)


def add_ear(work: Sculptor, design: Design, center: np.ndarray) -> np.ndarray:
    """Добавляет диск на висок. Возвращает, где вокруг него можно резать швы."""
    radius = design.ear
    work.relief += 0.056 * smoothstep(radius + 0.012, radius - 0.010, center)
    ring = smoothstep(radius * 0.80, radius * 0.77, center)
    paint_plate(work, design, ring, "trim")
    work.relief -= 0.016 * ring
    for part in (1.06, 0.78, 0.44):
        work.carve(center - radius * part, 0.0055, 0.018)
    work.relief += 0.022 * smoothstep(radius * 0.42, radius * 0.35, center)
    work.glow = np.maximum(
        work.glow, smoothstep(0.0065, 0.0045, np.abs(center - radius * 0.60)))
    return smoothstep(radius * 1.12, radius * 1.22, center)


def build_collar(design: Design) -> Surface:
    """Лепит плечи: мышцы, слои пластин, лампы, подвижные сегменты и винты."""
    style = design.collar
    profile = [(y, x * style.width, *depths) for y, x, *depths in COLLAR_PROFILE]
    points = wrap_around(profile, COLLAR_SIZE, 0.88)
    # Рисунок растягивается вместе с плечами.
    x, y, z = np.abs(points[..., 0]) / style.width, points[..., 1].copy(), points[..., 2].copy()
    front = z > 0.02
    far = np.where(front, 0.0, 9.0)
    shape_shoulders(points, x, y, front)
    normals = find_soft_normals(points)
    work = start_sculpting(design, points, design.seed + 40)
    for line in SHOULDER_LINES:
        work.carve(line_distance(x, y, line), 0.007, 0.018)
    # Подвижные сегменты на руке изогнуты вместе с мышцей.
    outside = smoothstep(1.42, 1.50, x)
    for level in (-1.50, -1.62, -1.74, -1.86):
        bend = y - level + 0.22 * (x - 1.5) + 0.10 * z ** 2
        work.relief += 0.010 * bump(bend - 0.035, 0.030) * outside
        work.carve(bend, 0.0065, 0.020, outside)
    for shift in (0.0, 0.07, 0.14, 0.21):
        ridge = [(0.74 + shift, -1.00 - shift * 0.4), (0.82 + shift, -1.36)]
        work.carve(line_distance(x, y, ridge) + far, 0.0050, 0.013)
    if design.pattern == "scales":
        add_scales(work, x, y, np.where(front, 0.0, 1.0) * smoothstep(1.4, 1.2, x))
    elif design.pattern == "hexagons":
        work.carve(find_hexagon_edge(x, y), 0.0045, 0.012, smoothstep(1.3, 1.2, x))
    add_plates(work, design, style.plates, (x, y, far))
    for line in style.lines:
        work.carve(line_distance(x, y, line) + far, 0.0055, 0.015)
    for line, width in style.lights:
        add_glow_line(work, line_distance(x, y, line) + far, width)
    for screw_x, screw_y in style.screws:
        work.add_screw(np.hypot(x - screw_x, y - screw_y) + far, 0.020)
    carve_back(work, x, y, np.where(front, 9.0, 0.0))
    work.paint(smoothstep(EDGE_HEIGHT, EDGE_HEIGHT - 0.005, y), STEEL * 0.4, 0.5)
    work.cut_gap(y - EDGE_HEIGHT, 0.007, 0.014)
    return work.finish(normals)


def carve_back(work: Sculptor, x: np.ndarray, y: np.ndarray, back: np.ndarray) -> None:
    """Делит спину на позвоночник и крупные панели."""
    work.relief += 0.026 * smoothstep(0.17, 0.14, x + back)
    segments = np.abs((y * 8) % 1 - 0.5) / 8
    work.carve(segments, 0.007, 0.018, smoothstep(0.16, 0.13, x + back))
    for line in (
        [(0.18, -0.85), (0.18, -2.1)], [(0.26, -1.3), (0.9, -1.22), (1.3, -1.4)],
        [(0.28, -1.75), (0.8, -1.60), (1.4, -1.68)], [(0.8, -1.60), (0.9, -1.22)],
    ):
        work.carve(line_distance(x, y, line) + back, 0.007, 0.017)
