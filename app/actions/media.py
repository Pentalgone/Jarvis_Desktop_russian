"""Видео и звук: ролики из картинок, обрезка, соединение и запись экрана.

Видео создаёт библиотека PyAV. Она загружается, только когда нужна, поэтому
без неё остальные возможности Джарвиса работают как обычно.
"""

import logging
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np
from PIL import Image, ImageDraw, ImageGrab, ImageOps

from app.actions.file_tools import free_path
from app.actions.pictures import PictureProblem, load_font, open_picture, wrap_text

logger = logging.getLogger(__name__)

VIDEO_SIZE = (1280, 720)
FPS = 25
AUDIO_RATE = 44_100
AUDIO_BLOCK = 1024
VIDEO_BITRATE = 4_000_000
AUDIO_BITRATE = 160_000
# Первый кодировщик встроен в Windows. Второй проще и нужен, если первого нет.
VIDEO_ENCODERS = ("h264_mf", "mpeg4")

MAX_SCENES = 40
MIN_SCENE_SECONDS, MAX_SCENE_SECONDS = 1, 30
DEFAULT_SCENE_SECONDS = 5
FADE_SECONDS = 0.5
# За одну сцену картинка плавно увеличивается на столько процентов.
ZOOM = 0.06
MUSIC_VOLUME = 0.22
SCENE_PAUSE = 0.6
BACKGROUND = (11, 23, 34)
TITLE_COLOR = (255, 224, 168)

MAX_VIDEO_SECONDS = 20 * 60
MAX_JOINED_VIDEOS = 10
VIDEO_TYPES = {".mp4", ".mkv", ".avi", ".mov", ".webm"}
AUDIO_TYPES = {".mp3", ".wav", ".flac", ".ogg", ".m4a"}

SCREEN_FPS = 10
MAX_SCREEN_SECONDS = 10 * 60
MAX_VOICE_SECONDS = 30 * 60
VOICE_RATE = 44_100
STOP_WAIT_SECONDS = 15


class MediaProblem(Exception):
    """С видео или звуком не получилось выполнить действие."""


@dataclass(frozen=True)
class Scene:
    """Часть ролика: картинка или фон, подпись и озвучка."""

    text: str = ""
    picture: Path | None = None
    seconds: float = DEFAULT_SCENE_SECONDS
    # Звук: один канал, числа от -1 до 1, частота AUDIO_RATE.
    speech: np.ndarray | None = None

    @property
    def duration(self) -> float:
        """Сцена не закончится раньше, чем прозвучит её текст."""
        speech = len(self.speech) / AUDIO_RATE + SCENE_PAUSE if self.speech is not None else 0
        return max(self.seconds, speech)


def _load_library():
    try:
        import av
    except ImportError as error:
        raise MediaProblem("в этой сборке нет библиотеки для работы с видео") from error
    return av


# ---------- Звук ----------

def to_audio(samples: np.ndarray, rate: int) -> np.ndarray:
    """Переводит 16-битный звук в один канал с частотой ролика."""
    sound = samples.astype(np.float32) / 32768
    if sound.ndim == 2:
        sound = sound.mean(axis=1)
    if rate != AUDIO_RATE and len(sound):
        positions = np.linspace(0, len(sound) - 1, round(len(sound) * AUDIO_RATE / rate))
        sound = np.interp(positions, np.arange(len(sound)), sound).astype(np.float32)
    return sound


def read_audio(path: Path, start: float = 0, end: float | None = None) -> np.ndarray:
    """Читает звук файла. Если звука нет, возвращает пустой массив."""
    av = _load_library()
    finish = end if end is not None else start + MAX_VIDEO_SECONDS
    parts = []
    try:
        with av.open(str(path)) as source:
            if not source.streams.audio:
                return np.zeros(0, dtype=np.float32)
            converter = av.AudioResampler(format="flt", layout="mono", rate=AUDIO_RATE)
            for frame in source.decode(source.streams.audio[0]):
                moment = frame.time or 0
                if moment >= finish:
                    break
                for part in converter.resample(frame):
                    parts.append((moment, part.to_ndarray().reshape(-1)))
            # В преобразователе остаётся самый конец звука.
            last = parts[-1][0] if parts else 0
            for part in converter.resample(None):
                parts.append((last, part.to_ndarray().reshape(-1)))
    except (av.error.FFmpegError, OSError, ValueError) as error:
        raise MediaProblem("звук этого файла не открылся") from error
    if not parts:
        return np.zeros(0, dtype=np.float32)
    # Звук мог начаться позже видео, поэтому отсчитываем время от его первой части.
    first = parts[0][0]
    sound = np.concatenate([part for _, part in parts])
    if first > 0:
        sound = np.concatenate([np.zeros(round(first * AUDIO_RATE), dtype=np.float32), sound])
    stop = round(finish * AUDIO_RATE)
    return sound[round(start * AUDIO_RATE):stop]


def fit_audio(sound: np.ndarray, seconds: float) -> np.ndarray:
    """Делает звук точно такой же длины, как видео."""
    length = round(seconds * AUDIO_RATE)
    return np.pad(sound[:length], (0, max(0, length - len(sound))))


def mix_audio(scenes: list[Scene], music: np.ndarray | None) -> np.ndarray | None:
    """Ставит озвучку на места и добавляет тихую музыку."""
    total = round(sum(scene.duration for scene in scenes) * AUDIO_RATE)
    has_speech = any(scene.speech is not None for scene in scenes)
    has_music = music is not None and len(music) > 0
    if not has_speech and not has_music:
        return None
    result = np.zeros(total, dtype=np.float32)
    if has_music:
        # Короткая музыка повторяется, пока ролик не закончится.
        looped = np.resize(music, total) * (MUSIC_VOLUME if has_speech else 0.7)
        fade = min(total, AUDIO_RATE * 2)
        looped[total - fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
        result += looped
    moment = 0.0
    for scene in scenes:
        if scene.speech is not None:
            start = round(moment * AUDIO_RATE)
            part = scene.speech[:total - start]
            result[start:start + len(part)] += part
        moment += scene.duration
    # Сумма голоса и музыки может стать слишком громкой и захрипеть.
    peak = float(np.abs(result).max()) if total else 0
    return result / peak if peak > 1 else result


def save_wav(path: Path, sound: np.ndarray, rate: int = AUDIO_RATE) -> None:
    """Сохраняет звук в 16-битный файл WAV."""
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())


# ---------- Создание видео ----------

def _prepare_scene(scene: Scene) -> Image.Image:
    """Готовит картинку чуть крупнее кадра, чтобы её можно было приближать."""
    size = tuple(round(side * (1 + ZOOM)) for side in VIDEO_SIZE)
    if scene.picture is None:
        return Image.new("RGB", size, BACKGROUND)
    try:
        image = open_picture(scene.picture.read_bytes()).convert("RGBA")
    except (OSError, PictureProblem) as error:
        raise MediaProblem("одна из картинок не открылась") from error
    background = Image.new("RGB", image.size, "white")
    background.paste(image, mask=image)
    return ImageOps.fit(background, size)


def _prepare_caption(scene: Scene) -> Image.Image | None:
    """Рисует подпись отдельно, чтобы она не двигалась вместе с картинкой."""
    text = scene.text.strip()
    if not text:
        return None
    width, height = VIDEO_SIZE
    layer = Image.new("RGBA", VIDEO_SIZE)
    draw = ImageDraw.Draw(layer)
    is_title = scene.picture is None
    margin = 70
    limit = height - margin * 2 if is_title else height // 3
    for size in range(64 if is_title else 38, 15, -2):
        font = load_font(size)
        wrapped = wrap_text(draw, text, font, width - margin * 2)
        left, top, right, bottom = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=10)
        if bottom - top <= limit:
            break
    text_height = bottom - top
    if is_title:
        position_top = (height - text_height) / 2
    else:
        position_top = height - text_height - 45
        draw.rectangle((0, position_top - 25, width, height), fill=(0, 0, 0, 165))
    position = ((width - (right - left)) / 2 - left, position_top - top)
    color = TITLE_COLOR if is_title else "white"
    draw.multiline_text(position, wrapped, font=font, fill=color, spacing=10, align="center")
    return layer


def _draw_frames(scenes: list[Scene]) -> Iterator[Image.Image]:
    """Создаёт кадры по одному, чтобы длинный ролик не занимал всю память."""
    previous: Image.Image | None = None
    finished = 0.0
    shown = 0
    for scene in scenes:
        image, caption = _prepare_scene(scene), _prepare_caption(scene)
        finished += scene.duration
        # Считаем кадры от начала ролика: так ошибка округления не накапливается.
        count = max(1, round(finished * FPS) - shown)
        shown += count
        fade_frames = min(round(FADE_SECONDS * FPS), count // 2)
        frame = image
        for number in range(count):
            # От всей картинки постепенно переходим к её середине размером с кадр.
            left, top = (
                (full - side) / 2 * number / count for full, side in zip(image.size, VIDEO_SIZE)
            )
            frame = image.resize(
                VIDEO_SIZE, Image.Resampling.BILINEAR,
                box=(left, top, image.width - left, image.height - top))
            if caption:
                frame.paste(caption, mask=caption)
            if previous is not None and number < fade_frames:
                frame = Image.blend(previous, frame, (number + 1) / fade_frames)
            yield frame
        previous = frame


class _VideoWriter:
    """Записывает кадры и звук в MP4. Неготовый файл удаляет."""

    def __init__(self, path: Path, size: tuple[int, int], fps: int, has_audio: bool) -> None:
        av = _load_library()
        self._av = av
        self._path = path
        self._fps = fps
        self._count = 0
        self._audio_position = 0
        path.parent.mkdir(parents=True, exist_ok=True)
        self._output = av.open(str(path), "w", format="mp4")
        self._audio = None
        try:
            self._video = self._add_video(size)
            if has_audio:
                self._audio = self._output.add_stream("aac", rate=AUDIO_RATE, layout="mono")
                self._audio.bit_rate = AUDIO_BITRATE
        except Exception:
            self.abort()
            raise

    def _add_video(self, size: tuple[int, int]):
        for name in VIDEO_ENCODERS:
            try:
                # Проверяем заранее: кодировщик может быть в списке, но не работать.
                codec = self._av.CodecContext.create(name, "w")
                codec.width, codec.height = size
                codec.pix_fmt = "yuv420p"
                codec.time_base = Fraction(1, self._fps)
                codec.framerate = Fraction(self._fps, 1)
                codec.bit_rate = VIDEO_BITRATE
                codec.open()
            except (self._av.error.FFmpegError, ValueError, LookupError):
                logger.warning("Кодировщик %s не подошёл", name)
                continue
            stream = self._output.add_stream(name, rate=self._fps)
            stream.width, stream.height = size
            stream.pix_fmt = "yuv420p"
            stream.bit_rate = VIDEO_BITRATE
            return stream
        raise MediaProblem("Windows не смогла создать видео на этом компьютере")

    def add_frame(self, image: Image.Image, number: int | None = None) -> None:
        """Добавляет кадр. number задаёт его место, если кадры идут неравномерно."""
        frame = self._av.VideoFrame.from_image(image)
        frame.pts = self._count if number is None else number
        frame.time_base = Fraction(1, self._fps)
        self._count = frame.pts + 1
        self._output.mux(self._video.encode(frame))

    @property
    def seconds(self) -> float:
        """Длительность уже добавленных кадров."""
        return self._count / self._fps

    def add_audio(self, sound: np.ndarray) -> None:
        """Добавляет звук частями, размер которых нужен кодировщику."""
        if self._audio is None:
            return
        for start in range(0, len(sound), AUDIO_BLOCK):
            block = np.ascontiguousarray(
                np.clip(sound[start:start + AUDIO_BLOCK], -1, 1).astype(np.float32).reshape(1, -1))
            frame = self._av.AudioFrame.from_ndarray(block, format="fltp", layout="mono")
            frame.sample_rate = AUDIO_RATE
            frame.pts = self._audio_position
            frame.time_base = Fraction(1, AUDIO_RATE)
            self._audio_position += block.shape[1]
            self._output.mux(self._audio.encode(frame))

    def finish(self) -> None:
        """Дописывает последние кадры и звук, затем закрывает файл."""
        self._output.mux(self._video.encode(None))
        if self._audio is not None:
            self._output.mux(self._audio.encode(None))
        self._output.close()

    def abort(self) -> None:
        """Закрывает и удаляет незаконченный файл."""
        try:
            self._output.close()
        except (self._av.error.FFmpegError, ValueError, OSError):
            # Пустой файл нельзя правильно закончить, но его всё равно нужно удалить.
            pass
        self._path.unlink(missing_ok=True)


def _write(path: Path, size: tuple[int, int], fps: int, has_audio: bool,
           fill: Callable[[_VideoWriter], None]) -> Path:
    """Создаёт видео в отдельном потоке.

    Кодировщик Windows не запускается в потоке, который уже работал с Office:
    им нужны разные режимы COM.
    """
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="video") as executor:
        return executor.submit(_write_file, path, size, fps, has_audio, fill).result()


def _write_file(path: Path, size: tuple[int, int], fps: int, has_audio: bool,
                fill: Callable[[_VideoWriter], None]) -> Path:
    """Создаёт файл целиком или не оставляет его совсем."""
    av = _load_library()
    target = free_path(path)
    writer = _VideoWriter(target, size, fps, has_audio)
    try:
        fill(writer)
        writer.finish()
    except (av.error.FFmpegError, OSError, ValueError, MemoryError) as error:
        logger.warning("Видео не создано: %s", type(error).__name__)
        writer.abort()
        raise MediaProblem("видео не получилось создать") from error
    except BaseException:
        writer.abort()
        raise
    return target


def create_video(scenes: list[Scene], path: Path, music: Path | None = None) -> Path:
    """Собирает ролик с плавными переходами, подписями, озвучкой и музыкой."""
    if not 1 <= len(scenes) <= MAX_SCENES:
        raise MediaProblem(f"в ролике может быть от 1 до {MAX_SCENES} сцен")
    if any(not MIN_SCENE_SECONDS <= scene.seconds <= MAX_SCENE_SECONDS for scene in scenes):
        raise MediaProblem(
            f"сцена может длиться от {MIN_SCENE_SECONDS} до {MAX_SCENE_SECONDS} секунд")
    if sum(scene.duration for scene in scenes) > MAX_VIDEO_SECONDS:
        raise MediaProblem("ролик получится длиннее 20 минут")
    sound = mix_audio(scenes, read_audio(music) if music else None)

    def fill(writer: _VideoWriter) -> None:
        for frame in _draw_frames(scenes):
            writer.add_frame(frame)
        if sound is not None:
            writer.add_audio(fit_audio(sound, writer.seconds))

    return _write(path, VIDEO_SIZE, FPS, sound is not None, fill)


# ---------- Готовые видео ----------

def get_info(path: Path) -> dict[str, Any]:
    """Возвращает длительность и размер видео или звука."""
    av = _load_library()
    try:
        with av.open(str(path)) as source:
            seconds = source.duration / av.time_base if source.duration else 0
            video = source.streams.video[0] if source.streams.video else None
            return {
                "seconds": round(float(seconds), 1),
                "has_audio": bool(source.streams.audio),
                "width": video.width if video else 0, "height": video.height if video else 0,
            }
    except (av.error.FFmpegError, OSError, ValueError, IndexError) as error:
        raise MediaProblem("файл не открылся: он повреждён или другого типа") from error


def _read_frames(path: Path, start: float, end: float) -> Iterator[tuple[float, Image.Image]]:
    av = _load_library()
    with av.open(str(path)) as source:
        if not source.streams.video:
            raise MediaProblem("в этом файле нет видео")
        stream = source.streams.video[0]
        if start > 1:
            # Переходим к ближайшему опорному кадру, чтобы не читать всё начало.
            source.seek(int(start / stream.time_base), stream=stream)
        for frame in source.decode(stream):
            moment = float(frame.time or 0)
            if moment >= end:
                return
            if moment >= start - 1 / FPS:
                yield moment, frame.to_image()


def grab_frame(path: Path, second: float) -> Image.Image:
    """Возвращает кадр из выбранного места."""
    av = _load_library()
    duration = get_info(path)["seconds"]
    if not 0 <= second <= duration:
        raise MediaProblem(f"видео длится {duration} секунд")
    last = None
    try:
        # Если выбран самый конец, подойдёт последний кадр перед ним.
        for moment, image in _read_frames(path, max(0, second - 1), duration + 1):
            last = image
            if moment >= second:
                break
    except (av.error.FFmpegError, OSError, ValueError) as error:
        raise MediaProblem("видео не открылось") from error
    if last is None:
        raise MediaProblem("в этом месте нет кадра")
    return last


def cut_and_join(parts: list[tuple[Path, float, float | None]], path: Path) -> Path:
    """Вырезает части видео и соединяет их. Исходные файлы не меняет."""
    if not 1 <= len(parts) <= MAX_JOINED_VIDEOS:
        raise MediaProblem(f"можно соединить до {MAX_JOINED_VIDEOS} видео")
    prepared = []
    for source, start, end in parts:
        info = get_info(source)
        finish = info["seconds"] if end is None else min(end, info["seconds"])
        if not info["width"]:
            raise MediaProblem(f"в файле «{source.name}» нет видео")
        if not 0 <= start < finish:
            raise MediaProblem(f"видео «{source.name}» длится {info['seconds']} секунд, "
                               "а начало должно быть раньше конца")
        prepared.append((source, start, finish, info))
    total = sum(finish - start for _, start, finish, _ in prepared)
    if total > MAX_VIDEO_SECONDS:
        raise MediaProblem("получится длиннее 20 минут")

    first = prepared[0][3]
    scale = min(1, 1920 / first["width"], 1080 / first["height"])
    # Кодировщику нужны чётные ширина и высота.
    size = tuple(max(2, int(first[name] * scale) // 2 * 2) for name in ("width", "height"))
    has_audio = any(info["has_audio"] for *_, info in prepared)

    def fill(writer: _VideoWriter) -> None:
        sounds = []
        for source, start, finish, info in prepared:
            begin, count = writer.seconds, round((finish - start) * FPS)
            frames = _read_frames(source, start, finish)
            current = following = next(frames, None)
            if current is None:
                raise MediaProblem(f"из видео «{source.name}» не получилось прочитать кадры")
            ready = None
            for number in range(count):
                # Выбираем кадр по времени, поэтому видео с любой частотой идёт с нужной скоростью.
                moment = start + number / FPS
                while following is not None and following[0] <= moment:
                    current, ready = following, None
                    following = next(frames, None)
                if ready is None:
                    ready = ImageOps.pad(current[1], size, color="black")
                writer.add_frame(ready)
            if has_audio:
                sound = read_audio(source, start, finish) if info["has_audio"] \
                    else np.zeros(0, dtype=np.float32)
                sounds.append(fit_audio(sound, writer.seconds - begin))
        if sounds:
            writer.add_audio(np.concatenate(sounds))

    return _write(path, size, FPS, has_audio, fill)


def extract_audio(source: Path, path: Path) -> Path:
    """Сохраняет звук из видео в отдельный WAV."""
    if get_info(source)["seconds"] > MAX_VIDEO_SECONDS:
        raise MediaProblem("файл длиннее 20 минут")
    sound = read_audio(source)
    if not len(sound):
        raise MediaProblem("в этом файле нет звука")
    target = free_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    save_wav(target, sound)
    return target


# ---------- Запись ----------

def grab_screen() -> Image.Image:
    """Делает снимок экрана для записи видео."""
    return ImageGrab.grab()


class Recorder:
    """Записывает экран без звука или микрофон. Сама запись никуда не отправляется."""

    def __init__(
        self, folder: Path, on_change: Callable[[str], None] = lambda kind: None,
        grab: Callable[[], Image.Image] = grab_screen,
    ) -> None:
        self._folder = folder
        # Сообщает окну, что записывается. Пустая строка — запись закончилась.
        self.on_change = on_change
        self._grab = grab
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._started = threading.Event()
        self._thread: threading.Thread | None = None
        self._result: Path | None = None
        self._problem = ""

    @property
    def is_active(self) -> bool:
        """Идёт ли сейчас запись."""
        return self._thread is not None and self._thread.is_alive()

    def start_screen(self, seconds: int | None = None) -> None:
        """Начинает запись экрана. Если указать seconds, она закончится сама."""
        _load_library()
        self._start("screen", self._record_screen, seconds)

    def start_voice(self, seconds: int | None = None) -> None:
        """Начинает запись с микрофона. Если указать seconds, она закончится сама."""
        self._start("voice", self._record_voice, seconds)

    def _stop_later(self, seconds: int) -> None:
        """Сам заканчивает запись, если пользователь не остановил её раньше."""
        recording = self._thread

        def finish() -> None:
            # За это время пользователь мог начать другую запись. Её не трогаем.
            if self._thread is recording:
                self._stop.set()

        timer = threading.Timer(seconds, finish)
        timer.daemon = True
        timer.start()

    def _start(self, kind: str, record: Callable[[], Path], seconds: int | None) -> None:
        with self._lock:
            if self.is_active:
                raise MediaProblem("запись уже идёт, сначала остановите её")
            self._stop.clear()
            self._started.clear()
            self._result, self._problem = None, ""
            self._thread = threading.Thread(
                target=self._run, args=(kind, record), name="recorder", daemon=True)
            self._thread.start()
        # Говорим «записываю», только когда запись действительно началась.
        while not self._started.wait(0.1):
            if not self.is_active:
                raise MediaProblem(self._problem or "запись не началась")
        if seconds:
            self._stop_later(seconds)

    def _run(self, kind: str, record: Callable[[], Path]) -> None:
        try:
            # Предупреждение появляется раньше, чем начинается запись.
            self.on_change(kind)
            self._result = record()
        except MediaProblem as error:
            self._problem = str(error)
        except Exception as error:
            logger.warning("Запись прервалась: %s", type(error).__name__)
            self._problem = "запись прервалась. Проверьте микрофон или доступ к экрану"
        finally:
            self.on_change("")

    def stop(self) -> Path:
        """Заканчивает запись и возвращает готовый файл."""
        with self._lock:
            thread = self._thread
            if thread is None:
                raise MediaProblem("сейчас ничего не записывается")
            self._stop.set()
            thread.join(STOP_WAIT_SECONDS)
            if thread.is_alive():
                raise MediaProblem("файл ещё сохраняется, подождите немного")
            self._thread = None
        if self._result is None:
            raise MediaProblem(self._problem or "запись не сохранилась")
        return self._result

    def _name(self, title: str, extension: str) -> Path:
        return self._folder / f"{title} {datetime.now():%Y-%m-%d %H-%M-%S}{extension}"

    def _record_screen(self) -> Path:
        first = self._grab().convert("RGB")
        scale = min(1, VIDEO_SIZE[0] / first.width)
        size = (int(first.width * scale) // 2 * 2, int(first.height * scale) // 2 * 2)

        def fill(writer: _VideoWriter) -> None:
            started = time.monotonic()
            writer.add_frame(first.resize(size), 0)
            self._started.set()
            number = 0
            while not self._stop.is_set():
                passed = time.monotonic() - started
                if passed >= MAX_SCREEN_SECONDS:
                    return
                # Место кадра зависит от времени, поэтому запись не ускоряется,
                # даже если компьютер не успевает.
                current = int(passed * SCREEN_FPS)
                if current > number:
                    number = current
                    writer.add_frame(self._grab().convert("RGB").resize(size), number)
                self._stop.wait(max(0.005, (number + 1) / SCREEN_FPS - (time.monotonic() - started)))

        return _write(self._name("Запись экрана", ".mp4"), size, SCREEN_FPS, False, fill)

    def _record_voice(self) -> Path:
        import sounddevice

        path = free_path(self._name("Запись голоса", ".wav"))
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with wave.open(str(path), "wb") as file, sounddevice.RawInputStream(
                samplerate=VOICE_RATE, channels=1, dtype="int16", blocksize=VOICE_RATE // 10,
            ) as microphone:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(VOICE_RATE)
                self._started.set()
                limit = time.monotonic() + MAX_VOICE_SECONDS
                while not self._stop.is_set() and time.monotonic() < limit:
                    data, _ = microphone.read(VOICE_RATE // 10)
                    file.writeframes(bytes(data))
        except sounddevice.PortAudioError as error:
            path.unlink(missing_ok=True)
            raise MediaProblem("микрофон не подключён, или Windows не разрешила доступ") from error
        return path
