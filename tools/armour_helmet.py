"""Форма и рисунок шлема: золотая маска, красный корпус и диски на висках."""

import numpy as np

from armour_sculptor import (
    DARK_RED, RED, STEEL, Sculptor, find_soft_normals, wrap_around,
)
from armour_surface import (
    Surface, blur, facets, line_distance, outline_distance, smoothstep,
)

HELMET_SIZE = (2048, 2048)

# Ось x — вправо, y — вверх, z — к зрителю. Шлем занимает по высоте от −1 до 1.
# Строка: высота, половина ширины, глубина спереди, глубина сзади.
HELMET_PROFILE = [
    (1.000, 0.000, 0.000, 0.000), (0.985, 0.250, 0.210, 0.260), (0.930, 0.425, 0.380, 0.440),
    (0.800, 0.545, 0.545, 0.590), (0.560, 0.598, 0.672, 0.700), (0.250, 0.620, 0.730, 0.745),
    (0.000, 0.645, 0.720, 0.745), (-0.200, 0.660, 0.690, 0.715), (-0.420, 0.650, 0.665, 0.650),
    (-0.620, 0.600, 0.655, 0.575), (-0.800, 0.515, 0.640, 0.510), (-0.930, 0.425, 0.610, 0.470),
    (-1.000, 0.340, 0.540, 0.430),
]
# Затылок короче подбородка, поэтому нижний край шлема поднимается назад.
HELMET_BACK_BOTTOM = 0.36

# Контуры правой половины лица, если смотреть прямо на маску. Левая половина такая же.
# Они заходят за середину, чтобы там не появился лишний шов.
FACE_PLATE = [
    (-0.2, 0.455), (0.178, 0.455), (0.205, 0.90), (0.225, 1.02), (0.40, 1.0), (0.525, 0.84),
    (0.552, 0.50), (0.512, 0.31), (0.516, 0.10), (0.574, -0.02), (0.567, -0.17),
    (0.302, -0.735), (0.250, -0.648), (-0.2, -0.648),
]
FOREHEAD_INSET = [(-0.2, 0.475), (0.160, 0.475), (0.186, 0.90), (0.205, 1.02), (-0.2, 1.02)]
EYE = [
    (0.505, 0.048), (0.170, -0.012), (0.182, -0.048), (0.232, -0.070), (0.385, -0.061),
    (0.455, -0.034),
]
CHIN = [
    (-0.2, -0.682), (0.232, -0.682), (0.298, -0.772), (0.352, -0.890), (0.262, -0.905),
    (0.198, -0.826), (0.078, -0.826), (0.060, -0.800), (-0.2, -0.800),
]
CHIN_INSET = [
    (-0.2, -0.815), (0.052, -0.815), (0.070, -0.842), (0.190, -0.842), (0.252, -0.925),
    (0.235, -1.02), (-0.2, -1.02),
]
BROW = [(0.0, 0.012), (0.165, 0.012), (0.512, 0.078), (0.60, 0.085)]
CHEEK_CREASE = [(0.567, -0.185), (0.350, -0.345), (0.268, -0.66)]
JAW_LINES = [
    [(0.585, -0.16), (0.395, -0.60), (0.370, -0.84)], [(0.395, -0.60), (0.52, -0.50)],
]
SCREWS = [(0.372, 0.755), (0.498, -0.02), (0.470, -0.635), (0.590, 0.06)]

# Грани нижней половины лица: широкий нос, скулы и впалые щёки.
FACE_POINTS = {
    "top": (0.0, 0.03, 0.680), "top_side": (0.165, 0.03, 0.662),
    "eye_out": (0.515, 0.09, 0.385), "edge_top": (0.68, 0.09, 0.170),
    "nose": (0.0, -0.16, 0.715), "nose_side": (0.205, -0.085, 0.650),
    "under_eye": (0.440, -0.070, 0.490), "edge": (0.680, -0.02, 0.180),
    "edge_low": (0.680, -0.200, 0.180), "cheek": (0.350, -0.345, 0.600),
    "lip": (0.0, -0.66, 0.785), "lip_side": (0.175, -0.66, 0.742),
    "mouth": (0.262, -0.66, 0.655), "corner": (0.318, -0.745, 0.560),
    "middle": (0.150, -0.34, 0.722), "outside": (0.480, -0.800, 0.420),
}
FACE_TRIANGLES = [
    "top top_side nose", "top_side nose_side nose", "top_side eye_out nose_side",
    "eye_out under_eye nose_side", "eye_out edge_top under_eye", "edge_top edge under_eye",
    "under_eye edge edge_low", "under_eye edge_low cheek", "nose_side under_eye cheek",
    "nose_side cheek middle", "nose nose_side middle", "nose middle lip",
    "middle lip_side lip", "middle cheek lip_side", "cheek mouth lip_side",
    "cheek corner mouth", "cheek edge_low outside",
    "cheek outside corner",
]


def shape_face(points: np.ndarray, plate: np.ndarray, chin: np.ndarray) -> None:
    """Заменяет гладкое лицо гранями и добавляет бровь, рот и подбородок."""
    x, y, z = np.abs(points[..., 0]), points[..., 1], points[..., 2]
    front = z > 0.05
    face = facets(np.where(front, x, 9.0), y, FACE_POINTS, FACE_TRIANGLES)
    known = np.isfinite(face)
    # Размываем только известные числа, иначе край лица провалился бы.
    weight = blur(known.astype(float), 5)
    smooth = blur(np.where(known, face, 0.0), 5) / np.maximum(weight, 1e-6)
    under_brow = smoothstep(0.015, -0.015, y - np.interp(x, *zip(*BROW)))
    inside = smoothstep(0.055, -0.004, plate) * known * front
    z += (smooth - z) * inside * under_brow
    # Бровь нависает над глазами.
    above = y - np.interp(x, *zip(*BROW))
    ridge = smoothstep(-0.004, 0.012, above) * smoothstep(0.34, 0.02, above)
    z += 0.026 * ridge * front * smoothstep(0.66, 0.40, x)
    # Подбородок — плоская пластина со скошенными боками.
    chin_place = smoothstep(0.02, -0.02, chin) * front
    flat = 0.770 - 0.10 * smoothstep(0.12, 0.36, x) - 0.95 * np.maximum(x - 0.2, 0) \
        - 0.62 * np.maximum(-0.80 - y, 0)
    z += (flat - z) * chin_place * smoothstep(0.05, 0.30, z)


def build_helmet() -> Surface:
    """Лепит шлем: золотую маску, красный корпус, диски на висках и прорези глаз."""
    points = wrap_around(HELMET_PROFILE, HELMET_SIZE, 0.86, HELMET_BACK_BOTTOM, square_jaw=1.0)
    x, y = np.abs(points[..., 0]).copy(), points[..., 1].copy()
    depth = points[..., 2].copy()
    front = depth > 0.02
    far = np.where(front, 0.0, 9.0)
    plate = outline_distance(x, y, FACE_PLATE) + far
    inset = outline_distance(x, y, FOREHEAD_INSET) + far
    chin = outline_distance(x, y, CHIN) + far
    chin_inset = outline_distance(x, y, CHIN_INSET) + far
    shape_face(points, plate, np.minimum(chin, chin_inset))
    normals = find_soft_normals(points)
    work = Sculptor(points, 11)
    # Золотые пластины приподняты над красным корпусом, между ними тёмная щель.
    for outline, lift in ((plate, 0.016), (chin, 0.014)):
        inside = smoothstep(0.002, -0.004, outline)
        work.relief += lift * smoothstep(0.004, -0.012, outline)
        work.paint_gold(inside)
        work.cut_gap(outline - 0.007, 0.0065, 0.030)
    work.paint(smoothstep(0.004, -0.004, inset), DARK_RED, 0.26)
    work.relief -= 0.012 * smoothstep(0.004, -0.010, inset)
    work.paint(smoothstep(0.004, -0.004, chin_inset), RED, 0.28)
    work.cut_gap(np.abs(y - 0.755) + np.maximum(x - 0.165, 0) + far, 0.011, 0.030)
    carve_face(work, x, y, far, plate)
    carve_shell(work, x, y, depth, plate, chin)
    return work.finish(normals)


def carve_face(
    work: Sculptor, x: np.ndarray, y: np.ndarray, far: np.ndarray, plate: np.ndarray,
) -> None:
    """Вырезает на маске глаза, рот, складки щёк и винты."""
    inside = smoothstep(0.0, -0.02, plate)
    eye = outline_distance(x, y, EYE) + far
    # Глаз утоплен в тёмную рамку и светится изнутри.
    frame = smoothstep(0.020, 0.010, eye)
    work.relief -= 0.030 * smoothstep(0.018, 0.004, eye)
    work.paint(frame, STEEL * 0.5, 0.45)
    work.shade *= 1 - 0.55 * frame * smoothstep(-0.002, 0.004, eye)
    work.glow = np.maximum(work.glow, smoothstep(0.002, -0.004, eye))
    # Под бровью лежит тень.
    above = y - np.interp(x, *zip(*BROW))
    work.carve(above + 0.006 + far, 0.008, 0.012, inside)
    work.carve(line_distance(x, y, CHEEK_CREASE) + far, 0.006, 0.004, inside)
    mouth = line_distance(x, y, [(0.0, -0.665), (0.243, -0.665), (0.302, -0.755)]) + far
    work.cut_gap(mouth, 0.015, 0.045)
    for screw_x, screw_y in SCREWS:
        work.add_screw(np.hypot(x - screw_x, y - screw_y) + far, 0.017)


def carve_shell(
    work: Sculptor, x: np.ndarray, y: np.ndarray, z: np.ndarray,
    plate: np.ndarray, chin: np.ndarray,
) -> None:
    """Вырезает швы на красном корпусе и добавляет диски на висках."""
    shell = smoothstep(0.01, 0.03, np.minimum(plate, chin))
    front = np.where(z > 0.02, 0.0, 9.0)
    for line in JAW_LINES:
        work.carve(line_distance(x, y, line) + front, 0.005, 0.012, shell)
    # Рамка вокруг маски и гребень от лба до затылка.
    work.carve(plate - 0.062, 0.004, 0.009, smoothstep(0.3, 0.4, x) * smoothstep(0.35, 0.62, y))
    top = smoothstep(0.30, 0.55, y) * np.where(z < 0.42, 1.0, 0.0)
    work.relief += 0.016 * smoothstep(0.215, 0.195, x) * top
    work.carve(x - 0.212, 0.005, 0.014, top * shell)
    # Бока считаем по виду сбоку: вместо x берём глубину.
    side = np.where((x > 0.30) & (plate > 0.02), 0.0, 9.0)
    center = np.hypot(z + 0.07, y - 0.015) + side
    work.relief += 0.050 * smoothstep(0.232, 0.212, center)
    for radius, width in ((0.238, 0.007), (0.168, 0.005), (0.092, 0.005)):
        work.carve(center - radius, width, 0.018)
    work.relief -= 0.016 * smoothstep(0.160, 0.145, center)
    work.relief += 0.020 * smoothstep(0.086, 0.074, center)
    work.paint(smoothstep(0.170, 0.160, center) * smoothstep(0.088, 0.096, center), DARK_RED, 0.4)
    spokes = np.abs((np.arctan2(y - 0.015, z + 0.07) * 6 / np.pi) % 1 - 0.5) * 0.12
    work.carve(spokes, 0.006, 0.008, smoothstep(0.166, 0.156, center) * smoothstep(0.094, 0.104, center))
    outside = smoothstep(0.245, 0.262, center) * np.where(side < 1, 1.0, 0.0)
    for line in (
        [(0.06, -0.20), (0.26, -0.74)], [(-0.07, -0.24), (-0.14, -0.9)],
        [(-0.07, 0.26), (-0.10, 0.62), (-0.42, 0.72)], [(0.14, 0.14), (0.34, 0.30), (0.30, 0.70)],
        [(-0.30, 0.0), (-0.80, 0.08)], [(0.02, 0.90), (-0.10, 0.62)],
    ):
        work.carve(line_distance(z, y, line), 0.0048, 0.012, outside * shell)
    for screw in ((0.30, 0.42), (-0.24, 0.50), (-0.38, -0.22)):
        work.add_screw(np.hypot(z - screw[0], y - screw[1]) + side, 0.016)
