"""Точное распознавание команды через Fish Audio.

Офлайн-модель на компьютере слушает всё время и ловит слово для вызова. Звук самой команды
после этого слова уходит в Fish Audio, и оттуда приходит точный текст. Без интернета или
если сервис отказал, остаётся текст офлайн-модели.
Документация: https://docs.fish.audio/features/speech-to-text
"""

import io
import json
import logging
import uuid
import wave
from typing import Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.secure_connection import SECURE_CONTEXT

logger = logging.getLogger(__name__)

ASR_URL = "https://api.fish.audio/v1/asr"
ASR_MODEL = "transcribe-1-pro"
SAMPLE_RATE = 16000
TIMEOUT_SECONDS = 6
# Короче этого сервис не принимает, длиннее для команды не бывает.
MIN_SECONDS = 0.3
MAX_SECONDS = 30
BROKEN_KEY_CODES = {401, 402, 403}
BUSY_CODE = 429


def make_wav(pcm: bytes) -> bytes:
    """Оборачивает звук с микрофона в WAV: голые отсчёты сервис не принимает."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(pcm)
    return buffer.getvalue()


def _make_form(wav: bytes) -> tuple[bytes, str]:
    """Собирает multipart/form-data вручную, чтобы не тянуть лишние библиотеки."""
    boundary = uuid.uuid4().hex
    fields = {"language": "ru", "ignore_timestamps": "true", "tag_audio_events": "false",
              "diarize": "false"}
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields.items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="command.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n".encode() + wav + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class FishHearing:
    """Переводит звук команды в текст через Fish Audio."""

    def __init__(
        self, get_keys: Callable[[], list[str]], is_enabled: Callable[[], bool],
        open_url: Callable = urlopen,
    ) -> None:
        self._get_keys = get_keys
        self._is_enabled = is_enabled
        self._open_url = open_url
        # Ключи, которые сервис отверг (неверный ключ или кончились кредиты).
        self._broken_keys: set[str] = set()

    def refine(self, pcm: bytes, offline_text: str) -> str:
        """Возвращает точный текст команды или, если не получилось, текст офлайн-модели."""
        seconds = len(pcm) / 2 / SAMPLE_RATE
        if not self._is_enabled() or not MIN_SECONDS <= seconds <= MAX_SECONDS:
            return offline_text
        text = self._transcribe(make_wav(pcm))
        return text or offline_text

    def _transcribe(self, wav: bytes) -> str:
        body, content_type = _make_form(wav)
        for api_key in [key for key in self._get_keys() if key not in self._broken_keys]:
            request = Request(ASR_URL, data=body, headers={
                "Authorization": f"Bearer {api_key}", "Content-Type": content_type,
                "model": ASR_MODEL, "User-Agent": "desktop-assistant",
            })
            try:
                with self._open_url(request, timeout=TIMEOUT_SECONDS, context=SECURE_CONTEXT) as answer:
                    return str(json.load(answer).get("text", "")).strip()
            except HTTPError as error:
                if error.code in BROKEN_KEY_CODES:
                    self._broken_keys.add(api_key)
                elif error.code != BUSY_CODE:
                    logger.warning("Fish Audio не распознал команду: ошибка %d", error.code)
                    return ""
            except (OSError, ValueError) as error:
                # Нет связи или странный ответ: хватит и офлайн-распознавания.
                logger.info("Точное распознавание недоступно: %s", type(error).__name__)
                return ""
        return ""
