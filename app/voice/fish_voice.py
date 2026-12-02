"""Голос из интернета через официальный API Fish Audio.

Звук приходит частями, поэтому Джарвис начинает говорить, не дожидаясь конца фразы.
Документация: https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech
"""

import json
import logging
import re
from typing import Any, Callable, Iterator
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np

from app.secure_connection import SECURE_CONTEXT

logger = logging.getLogger(__name__)

SPEECH_URL = "https://api.fish.audio/v1/tts"
# Эта модель бесплатная, но скорость ответа для неё не гарантируется.
FREE_MODEL = "s2.1-pro-free"
SAMPLE_RATE = 24_000
BYTES_PER_SAMPLE = 2
TIMEOUT_SECONDS = 12
READ_BYTES = 4096
# Сколько звука накопить перед началом. Без запаса речь прерывалась бы.
START_SECONDS = 0.35
CHUNK_SECONDS = 0.2
MAX_TEXT_LENGTH = 4000

VOICE_ID = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
ERROR_MESSAGES = {
    400: "голос не найден, проверьте ссылку на него",
    401: "Fish Audio не принял ключ",
    402: "для этого голоса закончился баланс Fish Audio",
    403: "Fish Audio отказал в доступе",
    404: "голос не найден, проверьте ссылку на него",
    # Так же отвечают, когда с одного ключа идёт больше пяти запросов сразу.
    429: "Fish Audio занят, попробуйте чуть позже",
    500: "у Fish Audio внутренняя ошибка 500, попробуйте чуть позже",
    503: "Fish Audio временно не работает (ошибка 503), попробуйте чуть позже",
}


# После этих ответов ключ больше не берём: он неверный или на нём кончились деньги.
BROKEN_KEY_CODES = {401, 402, 403}
# Сервис занят. Пробуем следующий ключ, но этот не выбрасываем.
BUSY_CODE = 429


class FishError(Exception):
    """Озвучить не получилось. Текст ошибки можно показать пользователю."""


def find_voice_id(text: str) -> str:
    """Находит номер голоса в ссылке или возвращает пустую строку."""
    match = VOICE_ID.search(text.lower())
    return match[0] if match else ""


def _split_sound(read: Callable[[int], bytes]) -> Iterator[np.ndarray]:
    """Собирает байты в части звука. Первая длиннее остальных, чтобы был запас."""
    buffer = b""
    needed = int(START_SECONDS * SAMPLE_RATE) * BYTES_PER_SAMPLE
    while True:
        content = read(READ_BYTES)
        buffer += content
        if len(buffer) >= needed or not content:
            # Граница части могла попасть в середину числа. Остаток ждёт продолжения.
            size = len(buffer) - len(buffer) % BYTES_PER_SAMPLE
            if size:
                yield np.frombuffer(buffer[:size], dtype="<i2").astype(np.int16)
            buffer = buffer[size:]
            needed = int(CHUNK_SECONDS * SAMPLE_RATE) * BYTES_PER_SAMPLE
        if not content:
            return


class FishVoice:
    """Отправляет текст в Fish Audio и по частям получает речь."""

    def __init__(
        self, get_options: Callable[[], tuple[Any, str]], open_url: Callable = urlopen
    ) -> None:
        # Возвращает ключи (один или список, лучший первым) и номер голоса.
        # Их могут изменить без перезапуска.
        self._get_options = get_options
        self._open_url = open_url
        # Ключи, которые сервис отверг. До перезапуска их не трогаем.
        self._broken_keys: set[str] = set()

    def _list_keys(self) -> tuple[list[str], str]:
        api_keys, voice_id = self._get_options()
        if isinstance(api_keys, str):
            api_keys = [api_keys]
        return [key for key in api_keys or [] if key and key not in self._broken_keys], voice_id

    @property
    def has_keys(self) -> bool:
        """Есть ли хотя бы один рабочий ключ."""
        return bool(self._list_keys()[0])

    @property
    def is_ready(self) -> bool:
        """Есть ли рабочий ключ и голос."""
        api_keys, voice_id = self._list_keys()
        return bool(api_keys and voice_id)

    def _open(self, body: dict) -> Any:
        """Пробует ключи по очереди, пока один не сработает."""
        api_keys, _ = self._list_keys()
        last_error = FishError("нет рабочего ключа Fish Audio")
        for api_key in api_keys:
            request = Request(SPEECH_URL, data=json.dumps(body).encode("utf-8"), headers={
                "Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
                "model": FREE_MODEL, "User-Agent": "desktop-assistant",
            })
            try:
                return self._open_url(request, timeout=TIMEOUT_SECONDS, context=SECURE_CONTEXT)
            except HTTPError as error:
                message = ERROR_MESSAGES.get(error.code, f"Fish Audio ответил ошибкой {error.code}")
                last_error = FishError(message)
                if error.code in BROKEN_KEY_CODES:
                    self._broken_keys.add(api_key)
                elif error.code != BUSY_CODE:
                    raise last_error from error
                # В журнал попадает только номер ключа по порядку, без самого ключа.
                logger.warning("Ключ Fish Audio №%d не подошёл (%d), беру следующий",
                               api_keys.index(api_key) + 1, error.code)
        raise last_error

    def stream(self, text: str, speed: float = 1.0, voice: str = "") -> Iterator[np.ndarray]:
        """Возвращает части речи по мере готовности. voice заменяет голос из настроек."""
        api_keys, voice_id = self._list_keys()
        voice_id = voice or voice_id
        if not api_keys or not voice_id:
            raise FishError("нет рабочего ключа или голоса Fish Audio")
        body = {
            "text": text[:MAX_TEXT_LENGTH], "reference_id": voice_id, "format": "pcm",
            "sample_rate": SAMPLE_RATE, "latency": "balanced", "language": "ru",
            "prosody": {"speed": speed},
        }
        try:
            with self._open(body) as response:
                # read1 отдаёт уже пришедшие данные и не ждёт, пока заполнится весь буфер.
                yield from _split_sound(response.read1)
        except OSError as error:
            raise FishError("нет связи с Fish Audio") from error

    def start(
        self, text: str, speed: float = 1.0, voice: str = ""
    ) -> Iterator[np.ndarray] | None:
        """Ждёт первую часть речи. None — не получилось, нужен другой голос."""
        sounds = self.stream(text, speed, voice)
        try:
            first = next(sounds, None)
        except FishError as error:
            logger.warning("Fish Audio не произнёс фразу: %s", error)
            return None
        return None if first is None else self._continue(first, sounds)

    @staticmethod
    def _continue(first: np.ndarray, sounds: Iterator[np.ndarray]) -> Iterator[np.ndarray]:
        try:
            yield first
            yield from sounds
        except FishError as error:
            # Начало уже прозвучало. Другой голос посреди фразы звучал бы странно.
            logger.warning("Речь Fish Audio прервалась: %s", error)
        finally:
            # Если речь остановили, соединение тоже больше не нужно.
            sounds.close()
