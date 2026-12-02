"""Собирает значок приложения из снимка настоящей сферы Джарвиса.

Снимок сферы на чёрном фоне (1024×1024) делается со страницы с одной сферой.
Крупные размеры значка показывают её целиком: ядро, кольца и искры. В размерах
до 32 точек мелкие детали слились бы в пятно, поэтому там рисуется простая
версия: светящееся ядро и одно наклонное кольцо.

Запуск: python tools/create_icon.py снимок_сферы.png
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

SIZE = 1024
CORNER = 0.23
ORB_SHARE = 0.98
ACCENT = (255, 138, 60)
CORE = (255, 236, 200)
SMALL_SIZES = (16, 24, 32)
LARGE_SIZES = (48, 64, 128, 256)
IMAGES_FOLDER = Path(__file__).resolve().parent.parent / "user_interface" / "images"


def rounded_mask(size: int) -> Image.Image:
    """Маска плитки со скруглёнными углами, сглаженная за счёт рисования крупнее."""
    big = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, size * 4 - 1, size * 4 - 1), radius=int(size * 4 * CORNER), fill=255)
    return big.resize((size, size), Image.LANCZOS)


def tile(size: int) -> Image.Image:
    """Тёмная стеклянная плитка: свет сверху, тёплое свечение в середине, светлый кант."""
    y = np.linspace(0, 1, size)[:, None]
    x = np.linspace(-1, 1, size)[None, :]
    top = np.array([38, 38, 44]) / 255
    bottom = np.array([7, 7, 9]) / 255
    base = top + (bottom - top) * (y ** 0.8)[..., None]
    distance = np.sqrt(x ** 2 + ((y * 2 - 1) * 1.0) ** 2)
    glow = np.clip(1 - distance / 0.95, 0, 1) ** 2.2 * 0.38
    base = base + glow[..., None] * (np.array(ACCENT) / 255)
    image = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8), "RGB").convert("RGBA")
    mask = rounded_mask(size)
    # Кант: тонкая светлая линия по краю, сверху ярче.
    edge = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(max(3, size // 170 * 2 + 1))))
    fade = Image.fromarray((np.linspace(150, 30, size)[:, None] * np.ones((1, size))).astype(np.uint8))
    rim = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    rim.putalpha(ImageChops.multiply(edge, fade))
    image.alpha_composite(rim)
    image.putalpha(mask)
    return image


def screen(base: Image.Image, light: Image.Image) -> Image.Image:
    """Кладёт снимок на чёрном фоне светом: чёрное становится прозрачным."""
    a = np.asarray(base.convert("RGB"), dtype=np.float32) / 255
    b = np.asarray(light.convert("RGB"), dtype=np.float32) / 255
    mixed = Image.fromarray(((1 - (1 - a) * (1 - b)) * 255).astype(np.uint8), "RGB").convert("RGBA")
    mixed.putalpha(base.getchannel("A"))
    return mixed


def large_icon(orb_shot: Image.Image) -> Image.Image:
    """Плитка и снимок сферы в полном размере."""
    image = tile(SIZE)
    side = min(orb_shot.size)
    orb = orb_shot.crop(((orb_shot.width - side) // 2, (orb_shot.height - side) // 2,
                         (orb_shot.width + side) // 2, (orb_shot.height + side) // 2))
    # Снимок обрезан по сфере с кольцами: она занимает почти всю плитку.
    margin = int(side * 0.11)
    orb = orb.crop((margin, margin, side - margin, side - margin)).resize(
        (int(SIZE * ORB_SHARE),) * 2, Image.LANCZOS)
    layer = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    offset = (SIZE - orb.width) // 2
    layer.paste(orb, (offset, offset))
    # Ядро чуть ярче, чтобы значок читался и в 48 точек.
    boost = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    r = SIZE * 0.13
    centre = SIZE / 2
    ImageDraw.Draw(boost).ellipse((centre - r, centre - r, centre + r, centre + r), fill=(170, 110, 50))
    layer = ImageChops.add(layer, boost.filter(ImageFilter.GaussianBlur(SIZE * 0.06)))
    return screen(image, layer)


def small_icon(size: int) -> Image.Image:
    """Простая версия для 16–32 точек: ядро и одно кольцо."""
    scale = 8
    big = size * scale
    image = tile(big)
    light = Image.new("RGB", (big, big), (0, 0, 0))
    draw = ImageDraw.Draw(light)
    c = big / 2
    glow_r = big * 0.36
    draw.ellipse((c - glow_r, c - glow_r, c + glow_r, c + glow_r), fill=(200, 90, 30))
    light = light.filter(ImageFilter.GaussianBlur(big * 0.09))
    ring = Image.new("L", (big, big), 0)
    ImageDraw.Draw(ring).ellipse((big * 0.1, big * 0.34, big * 0.9, big * 0.66), outline=255,
                                 width=max(scale, int(big * 0.055)))
    ring = ring.rotate(-24, resample=Image.BICUBIC)
    light = ImageChops.add(light, Image.merge("RGB", [ring.point(lambda v: v * 0.85)] * 3))
    core = Image.new("RGB", (big, big), (0, 0, 0))
    core_r = big * 0.2
    ImageDraw.Draw(core).ellipse((c - core_r, c - core_r, c + core_r, c + core_r), fill=CORE)
    light = ImageChops.add(light, core)
    return screen(image, light).resize((size, size), Image.LANCZOS)


def main() -> None:
    """Делает значки всех размеров из снимка сферы, указанного в командной строке."""
    if len(sys.argv) != 2:
        sys.exit("Укажите снимок сферы: python tools/create_icon.py снимок.png")
    large = large_icon(Image.open(sys.argv[1]))
    large.resize((256, 256), Image.LANCZOS).save(IMAGES_FOLDER / "icon.png")
    large.resize((512, 512), Image.LANCZOS).save(IMAGES_FOLDER / "icon_512.png")
    images = {size: small_icon(size) for size in SMALL_SIZES}
    images.update({size: large.resize((size, size), Image.LANCZOS) for size in LARGE_SIZES})
    biggest = images[256]
    biggest.save(IMAGES_FOLDER / "icon.ico", sizes=[(s, s) for s in sorted(images)],
                 append_images=[images[s] for s in sorted(images) if s != 256])
    print("Значок готов:", IMAGES_FOLDER / "icon.ico")


if __name__ == "__main__":
    main()
