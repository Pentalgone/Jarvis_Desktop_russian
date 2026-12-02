"""Картинки: поиск свободных фото, хранение и простое редактирование.

У каждой картинки есть короткое имя вроде img1. По нему её находят ИИ,
презентации и документы, а путь к файлу ИИ не видит.
"""

import io
import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode, urlsplit

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from app.actions.knowledge import KnowledgeProblem, download, html_to_text

COMMONS_URL = "https://commons.wikimedia.org/w/api.php"
PICTURE_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
# Эти лицензии разрешают использовать и изменять картинку. Автора указываем всегда.
FREE_LICENSE = re.compile(r"^(?:public domain|pd\b.*|cc0\b.*|cc by(?:-sa)? \d\.\d\b.*)$", re.IGNORECASE)
PHOTO_TYPES = {"image/jpeg", "image/png"}
SEARCH_LIMIT = 30
# Джарвисом пользуются школьники, поэтому такие фото не нужны даже по просьбе.
FORBIDDEN_WORDS = re.compile(
    r"\b(?:nudes?|nudity|naked|topless|erotica?|sexual\w*|porn\w*|penis\w*|breasts?|genital\w*|"
    r"tattoos?|tattooed|corpses?|dead bod(?:y|ies)|executions?|torture|gore|nazi\w*|swastikas?|"
    # Наркотики, табак и алкоголь. Сорт конопли зовётся «Northern Lights», как северное сияние.
    r"cannabis|marijuana|marihuana|hashish|cocaine|heroin|opium|narcotics?|"
    r"tobacco|cigarettes?|cigars?|vap(?:e|es|ing)|beers?|vodka|whisk(?:e)?y|liquors?|alcoholic)\b",
    re.IGNORECASE,
)
# Изображение предмета хуже самого предмета, поэтому такие фото идут последними.
SECONDARY_WORDS = re.compile(
    r"\b(?:monuments?|statues?|busts?|memorials?|plaques?|graves?|graffiti|murals?|sculptures?|"
    r"toys?|illustrations?|cartoons?|visuals|artworks?)\b",
    re.IGNORECASE,
)
# Так называют места в честь людей: «Yuri Gagarin Training Center». Самого человека там нет.
NAMED_PLACE_WORDS = re.compile(
    r"\b(?:cent(?:er|re)|museum|street|avenue|square|airport|school|stadium|station|ship|vessel|"
    r"replica|art|space ?suit)s?\b",
    re.IGNORECASE,
)
SECONDARY_PENALTY = 10
# Без прямой просьбы военные фото, картины и схемы вместо фотографий не нужны.
UNWANTED_WORDS = re.compile(
    r"\b(?:military|army|armed forces|air force|soldiers?|troops?|marines?|navy|naval|war|wars|"
    r"warfare|battles?|weapons?|missiles?|combat|airmen|airman|defense department|"
    r"department of defense|paintings?|painters?|drawings?|engravings?|etchings?|lithographs?|"
    r"sketch(?:es)?|posters?|logos?|diagrams?|screenshots?|maps?|stamps?|coins?|"
    r"coats? of arms|book covers?|scans?)\b",
    re.IGNORECASE,
)
# Запятые и предлоги не помогают понять, что на фото.
QUERY_WORD = re.compile(r"[a-zа-яё0-9]{3,}", re.IGNORECASE)
STEM_LENGTH = 5
# Эти слова описывают картинку вообще, а не то, что на ней видно.
VAGUE_WORDS = {
    "concept", "background", "abstract", "photo", "photos", "picture", "image", "icon", "icons",
    "illustration", "with", "and", "the", "for", "near", "from", "example", "view",
}
# Какая часть слов запроса должна быть в подписи. Одно общее слово ничего не значит:
# по запросу «digital security» нашлась бы и дорога «security road».
MIN_MATCHED_PART = 0.6
MIN_PHOTO_SIDE = 500
# Очень вытянутые картинки плохо смотрятся на слайде.
MAX_SIDE_RATIO = 2.6
PHOTO_WIDTH = 1280
MAX_AUTHOR_LENGTH = 300

MAX_PICTURE_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 50_000_000
MAX_SIDE = 2400
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP", "BMP", "GIF", "TIFF")
PREVIEW_SIDE = 480

COLLAGE_CELL = 600
COLLAGE_GAP = 16
MAX_COLLAGE_PICTURES = 9
MAX_CAPTION_LENGTH = 120


class PictureProblem(Exception):
    """С этой картинкой не получилось выполнить действие."""


@dataclass(frozen=True)
class Picture:
    """Картинка и сведения о том, откуда она взялась."""

    id: str
    path: Path
    title: str
    # Подпись с автором и лицензией. Для своих картинок она пустая.
    credit: str = ""
    source: str = ""


@dataclass(frozen=True)
class FoundPhoto:
    """Фото из поиска: ссылка на файл, автор и страница с лицензией."""

    title: str
    url: str
    credit: str
    source: str


def open_picture(content: bytes) -> Image.Image:
    """Проверяет и открывает картинку. Защищает от подделок и огромных файлов."""
    if len(content) > MAX_PICTURE_BYTES:
        raise PictureProblem("картинка больше 15 МБ")
    try:
        # Размер известен до загрузки самих пикселей, поэтому проверяем его сразу.
        with Image.open(io.BytesIO(content), formats=ALLOWED_FORMATS) as picture:
            if picture.width * picture.height > MAX_PIXELS:
                raise PictureProblem("у картинки слишком большое разрешение")
            picture.load()
            # Фото с телефона часто повёрнуты только по записи в самом файле.
            result = ImageOps.exif_transpose(picture)
    except PictureProblem:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise PictureProblem("это не картинка, или файл повреждён") from error
    result.thumbnail((MAX_SIDE, MAX_SIDE))
    # Прозрачность остаётся только там, где она есть.
    return result.convert("RGBA" if "A" in result.getbands() or "transparency" in result.info else "RGB")


# ---------- Поиск свободных фото ----------

def _describe_photo(page: dict) -> FoundPhoto | None:
    """Проверяет лицензию и размер. None — картинка не подходит."""
    try:
        info = page["imageinfo"][0]
        details = {name: str(item["value"]) for name, item in info["extmetadata"].items()}
        width, height = int(info["width"]), int(info["height"])
        url = info.get("thumburl") or info["url"]
        # Короткая ссылка на страницу с автором, лицензией и оригиналом.
        source = f"https://commons.wikimedia.org/?curid={int(page['pageid'])}"
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None
    license_name = html_to_text(details.get("LicenseShortName", ""))
    is_suitable = (
        info.get("mime") in PHOTO_TYPES
        and FREE_LICENSE.match(license_name)
        # Здесь бывают отметки о товарных знаках и правах людей на фото.
        and not details.get("Restrictions", "").strip()
        and min(width, height) >= MIN_PHOTO_SIDE
        and max(width, height) / min(width, height) <= MAX_SIDE_RATIO
        and urlsplit(url).scheme == "https" and urlsplit(url).hostname in PICTURE_HOSTS
    )
    if not is_suitable:
        return None
    title = re.sub(r"^[^:]+:|\.\w+$", "", page["title"]).replace("_", " ").strip()
    author = re.sub(r"\s+", " ", html_to_text(details.get("Artist", ""))).strip()
    author = author[:MAX_AUTHOR_LENGTH] or "автор не указан"
    return FoundPhoto(title, url, f"{author}, {license_name}, {source}", source)


def _read_photo_texts(page: dict) -> tuple[str, str]:
    """Возвращает название с категориями и отдельно описание: оно менее точное."""
    try:
        details = page["imageinfo"][0]["extmetadata"]
        texts = {
            name: html_to_text(str(details[name]["value"])) if name in details else ""
            for name in ("ObjectName", "Categories", "ImageDescription")
        }
    except (KeyError, IndexError, TypeError):
        return str(page.get("title", "")), ""
    exact = f"{page.get('title', '')} {texts['ObjectName']} {texts['Categories']}"
    return exact.replace("_", " "), texts["ImageDescription"]


def _is_unwanted(page: dict, query: str) -> bool:
    """Отсеивает недопустимые фото, а военные, картины и схемы — если их не просили."""
    texts = " ".join(_read_photo_texts(page))
    if FORBIDDEN_WORDS.search(texts):
        return True
    return not UNWANTED_WORDS.search(query) and UNWANTED_WORDS.search(texts) is not None


def _get_query_stems(query: str) -> set[str]:
    """Возвращает начала слов: они совпадают и во множественном числе."""
    words = set(QUERY_WORD.findall(query.lower()))
    return {word[:max(STEM_LENGTH, len(word) - 2)] for word in words - VAGUE_WORDS}


def _matches_query(page: dict, query: str) -> bool:
    """Проверяет, что в подписи есть большинство слов запроса."""
    stems = _get_query_stems(query)
    caption = " ".join(_read_photo_texts(page)).lower()
    matched = sum(stem in caption for stem in stems)
    # По русскому запросу сервис находит фото с английскими подписями. Сравнить их нельзя.
    return not query.isascii() or matched >= MIN_MATCHED_PART * len(stems)


def _rate_photo(page: dict, query: str) -> int:
    """Считает, насколько подпись к фото похожа на запрос."""
    exact, description = (text.lower() for text in _read_photo_texts(page))
    is_secondary = SECONDARY_WORDS.search(exact) and not SECONDARY_WORDS.search(query)
    title = str(page.get("title", ""))
    is_named_place = NAMED_PLACE_WORDS.search(title) and not NAMED_PLACE_WORDS.search(query)
    rating = -SECONDARY_PENALTY if is_secondary or is_named_place else 0
    for stem in _get_query_stems(query):
        rating += 2 * (stem in exact) + (stem in description)
    return rating


def search_photos(query: str, get: Callable = download) -> list[FoundPhoto]:
    """Ищет фото со свободной лицензией, самые подходящие идут первыми."""
    parameters = {
        "action": "query", "format": "json", "formatversion": 2, "generator": "search",
        "gsrnamespace": 6, "gsrlimit": SEARCH_LIMIT, "gsrsearch": f"{query} filetype:bitmap",
        "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size", "iiurlwidth": PHOTO_WIDTH,
        "iiextmetadatafilter": (
            "LicenseShortName|Artist|Restrictions|Categories|ImageDescription|ObjectName"),
    }
    content, _, _ = get(f"{COMMONS_URL}?{urlencode(parameters)}")
    try:
        pages = json.loads(content).get("query", {}).get("pages", [])
        pages = sorted(pages, key=lambda page: page.get("index", 0))
    except (ValueError, AttributeError, TypeError) as error:
        raise PictureProblem("сервис картинок прислал непонятный ответ") from error
    # Сортировка не меняет порядок одинаково подходящих фото, его задаёт сам сервис.
    pages = sorted(
        (
            page for page in pages
            if not _is_unwanted(page, query) and _matches_query(page, query)
        ),
        key=lambda page: _rate_photo(page, query), reverse=True,
    )
    return [photo for photo in map(_describe_photo, pages) if photo]


# ---------- Редактирование ----------

def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Загружает первый доступный жирный шрифт."""
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    """Переносит слова, чтобы строки поместились по ширине."""
    lines = [""]
    for word in text.split():
        candidate = f"{lines[-1]} {word}".strip()
        if lines[-1] and draw.textlength(candidate, font=font) > width:
            lines.append(word)
        else:
            lines[-1] = candidate
    return "\n".join(lines)


def add_caption(picture: Image.Image, text: str) -> Image.Image:
    """Пишет текст внизу картинки на тёмной полосе, чтобы он читался на любом фоне."""
    text = text.strip()[:MAX_CAPTION_LENGTH]
    if not text:
        raise PictureProblem("для подписи нужен текст")
    result = picture.convert("RGBA")
    layer = Image.new("RGBA", result.size)
    draw = ImageDraw.Draw(layer)
    font = load_font(max(16, result.width // 18))
    margin = max(8, result.width // 30)
    text = wrap_text(draw, text, font, result.width - margin * 2)
    left, top, right, bottom = draw.multiline_textbbox((0, 0), text, font=font)
    strip_top = max(0, result.height - int(bottom - top) - margin * 2)
    draw.rectangle((0, strip_top, result.width, result.height), fill=(0, 0, 0, 170))
    position = ((result.width - (right - left)) / 2 - left, strip_top + margin - top)
    draw.multiline_text(position, text, font=font, fill="white", align="center")
    result = Image.alpha_composite(result, layer)
    return result if picture.mode == "RGBA" else result.convert("RGB")


def _with_alpha(picture: Image.Image, change: Callable[[Image.Image], Image.Image]) -> Image.Image:
    """Меняет цвета, но сохраняет прозрачность."""
    result = change(picture.convert("RGB"))
    if picture.mode == "RGBA":
        result.putalpha(picture.getchannel("A"))
    return result


def _crop_square(picture: Image.Image) -> Image.Image:
    side = min(picture.size)
    return ImageOps.fit(picture, (side, side))


def _make_round(picture: Image.Image) -> Image.Image:
    result = _crop_square(picture).convert("RGBA")
    mask = Image.new("L", (result.width * 2, result.height * 2))
    # Круг рисуем вдвое крупнее, чтобы после уменьшения край был гладким.
    ImageDraw.Draw(mask).ellipse((0, 0, mask.width - 1, mask.height - 1), fill=255)
    result.putalpha(mask.resize(result.size))
    return result


def _sepia(picture: Image.Image) -> Image.Image:
    return ImageOps.colorize(ImageOps.grayscale(picture), (40, 26, 13), (255, 240, 205))


EDITS: dict[str, Callable[[Image.Image], Image.Image]] = {
    "rotate_left": lambda picture: picture.transpose(Image.Transpose.ROTATE_90),
    "rotate_right": lambda picture: picture.transpose(Image.Transpose.ROTATE_270),
    "mirror": ImageOps.mirror,
    "crop_square": _crop_square,
    "round": _make_round,
    "half_size": lambda picture: picture.resize(
        (max(1, picture.width // 2), max(1, picture.height // 2))),
    "grayscale": lambda picture: _with_alpha(
        picture, lambda image: ImageOps.grayscale(image).convert("RGB")),
    "sepia": lambda picture: _with_alpha(picture, _sepia),
    "blur": lambda picture: picture.filter(
        ImageFilter.GaussianBlur(max(2, min(picture.size) // 100))),
    "sharpen": lambda picture: _with_alpha(
        picture, lambda image: image.filter(ImageFilter.UnsharpMask(2, 150, 3))),
    "brighter": lambda picture: _with_alpha(
        picture, lambda image: ImageEnhance.Brightness(image).enhance(1.25)),
    "darker": lambda picture: _with_alpha(
        picture, lambda image: ImageEnhance.Brightness(image).enhance(0.75)),
    "contrast": lambda picture: _with_alpha(
        picture, lambda image: ImageEnhance.Contrast(image).enhance(1.35)),
    "vivid": lambda picture: _with_alpha(
        picture, lambda image: ImageEnhance.Color(image).enhance(1.5)),
}


def make_collage(pictures: list[Image.Image]) -> Image.Image:
    """Собирает картинки в ровную сетку."""
    if not 2 <= len(pictures) <= MAX_COLLAGE_PICTURES:
        raise PictureProblem(f"для коллажа нужно от 2 до {MAX_COLLAGE_PICTURES} картинок")
    columns = 2 if len(pictures) <= 4 else 3
    rows = -(-len(pictures) // columns)
    step = COLLAGE_CELL + COLLAGE_GAP
    result = Image.new("RGB", (columns * step + COLLAGE_GAP, rows * step + COLLAGE_GAP), "white")
    for index, picture in enumerate(pictures):
        cell = ImageOps.fit(picture.convert("RGBA"), (COLLAGE_CELL, COLLAGE_CELL))
        row, column = divmod(index, columns)
        # Если последний ряд неполный, ставим его посередине.
        in_row = min(columns, len(pictures) - row * columns)
        shift = (columns - in_row) * step // 2
        position = (COLLAGE_GAP + column * step + shift, COLLAGE_GAP + row * step)
        result.paste(cell, position, cell)
    return result


# ---------- Хранение ----------

class PictureLibrary:
    """Сохраняет картинки и помнит их имена, пока Джарвис запущен."""

    def __init__(self, folder: Path, search: Callable = search_photos,
                 get: Callable = download) -> None:
        self._folder = folder
        self._search = search
        self._get = get
        self._pictures: dict[str, Picture] = {}
        self._new: list[Picture] = []
        # Картинку могут прикрепить в окне, пока ИИ создаёт другую.
        self._lock = threading.Lock()

    def add(self, content: bytes, title: str, credit: str = "", source: str = "") -> Picture:
        """Проверяет картинку и сохраняет её заново, без скрытых данных вроде места съёмки."""
        return self._save(open_picture(content), title, credit, source)

    def _save(self, image: Image.Image, title: str, credit: str = "", source: str = "") -> Picture:
        self._folder.mkdir(parents=True, exist_ok=True)
        extension, options = (".png", {}) if image.mode == "RGBA" else (".jpg", {"quality": 92})
        name = re.sub(r"[^\w\s-]", "", title)
        name = re.sub(r"\s+", " ", name).strip()[:50].strip() or "Картинка"
        with self._lock:
            path, number = self._folder / f"{name}{extension}", 2
            while path.exists():
                path = self._folder / f"{name} {number}{extension}"
                number += 1
            # Копия без info не сохраняет сведения о камере и координаты.
            clean = image.copy()
            clean.info = {}
            clean.save(path, **options)
            picture = Picture(f"img{len(self._pictures) + 1}", path, title, credit, source)
            self._pictures[picture.id] = picture
        return picture

    def get(self, picture_id: str) -> Picture:
        """Возвращает картинку по имени вроде img1."""
        picture = self._pictures.get(picture_id.strip().lower())
        if picture is None or not picture.path.is_file():
            raise PictureProblem(f"картинки {picture_id} нет")
        return picture

    def has(self, picture_id: str) -> bool:
        """Проверяет, есть ли картинка с таким именем."""
        return picture_id.strip().lower() in self._pictures

    def _open(self, picture_id: str) -> tuple[Picture, Image.Image]:
        picture = self.get(picture_id)
        return picture, open_picture(picture.path.read_bytes())

    def find(self, query: str, count: int = 1, skip: frozenset[str] = frozenset()) -> list[Picture]:
        """Скачивает свободные фото. Одна неудачная загрузка не мешает остальным."""
        found: list[Picture] = []
        try:
            photos = self._search(query)
        except KnowledgeProblem as error:
            raise PictureProblem(str(error)) from error
        for photo in photos:
            if len(found) >= count:
                break
            if photo.source in skip:
                continue
            try:
                content, _, _ = self._get(photo.url, MAX_PICTURE_BYTES + 1)
                found.append(self.add(content, photo.title, photo.credit, photo.source))
            except (KnowledgeProblem, PictureProblem):
                continue
        return found

    def edit(self, picture_id: str, action: str, text: str = "") -> Picture:
        """Создаёт изменённую копию. Исходная картинка остаётся прежней."""
        picture, image = self._open(picture_id)
        if action == "caption":
            result = add_caption(image, text)
        elif action in EDITS:
            result = EDITS[action](image)
        else:
            raise PictureProblem("такого изменения нет")
        # По лицензии нужно сообщить, что картинку изменили.
        credit = picture.credit
        if credit and not credit.endswith("(изменено)"):
            credit += " (изменено)"
        return self._save(result, picture.title, credit, picture.source)

    def collage(self, picture_ids: list[str]) -> Picture:
        """Собирает коллаж и сохраняет сведения обо всех авторах."""
        opened = [self._open(picture_id) for picture_id in picture_ids[:MAX_COLLAGE_PICTURES + 1]]
        result = make_collage([image for _, image in opened])
        credits = "; ".join(dict.fromkeys(picture.credit for picture, _ in opened if picture.credit))
        sources = " ".join(dict.fromkeys(picture.source for picture, _ in opened if picture.source))
        return self._save(result, "Коллаж", credits, sources)

    def preview(self, picture: Picture) -> bytes:
        """Маленькая копия, которую можно быстро показать в окне."""
        image = open_picture(picture.path.read_bytes()).convert("RGBA")
        image.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE))
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image)
        buffer = io.BytesIO()
        background.save(buffer, "JPEG", quality=85)
        return buffer.getvalue()

    # ---------- Что показать в разговоре ----------

    def show(self, picture: Picture) -> None:
        """Добавляет картинку к следующему ответу Джарвиса."""
        self._new.append(picture)

    def take_shown(self) -> list[Picture]:
        """Возвращает картинки, которые ещё не показаны в разговоре, и очищает их список."""
        shown, self._new = list(dict.fromkeys(self._new)), []
        return shown
