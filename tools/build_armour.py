"""Лепит броню Джарвиса и остальных роботов по формулам, без готовых 3D-моделей.

Запуск: python tools/build_armour.py
Можно собрать только некоторых роботов: python tools/build_armour.py jarvis irina
После изменений обновите портреты: python tools/create_portraits.py
"""

import sys
from functools import partial
from pathlib import Path

import armour_collar
import armour_helmet
import armour_robot
from armour_designs import DESIGNS
from armour_surface import save_surface

TARGET_FOLDER = Path(__file__).resolve().parent.parent / "user_interface" / "models" / "armour"
# Строки и столбцы сетки у каждой детали. Те же числа записаны в js/scene/armour.js.
MESHES = {"helmet": (260, 320), "neck": (60, 120), "collar": (160, 320)}

# Шея одна на всех роботов и лежит в папке Джарвиса.
BUILDERS = {
    "jarvis": {
        "helmet": armour_helmet.build_helmet, "neck": armour_collar.build_neck,
        "collar": armour_collar.build_collar,
    },
    **{
        design.name: {
            "helmet": partial(armour_robot.build_helmet, design),
            "collar": partial(armour_robot.build_collar, design),
        }
        for design in DESIGNS
    },
}


def main(names: list[str]) -> None:
    """Собирает выбранных роботов или всех сразу."""
    for robot, parts in BUILDERS.items():
        if names and robot not in names:
            continue
        folder = TARGET_FOLDER / robot
        folder.mkdir(parents=True, exist_ok=True)
        for part, build in parts.items():
            save_surface(folder, part, build(), MESHES[part])
        size = sum(path.stat().st_size for path in folder.iterdir())
        print(f"{robot}: {size / 1024 / 1024:.1f} МБ", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
