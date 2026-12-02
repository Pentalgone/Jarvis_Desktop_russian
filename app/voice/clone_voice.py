"""Клон голоса: связь с отдельным процессом, в котором работает модель XTTS-v2.

Модель и её библиотеки занимают несколько гигабайт, поэтому они лежат отдельно
от приложения. Без них Джарвис говорит голосом Piper. Процесс общается только
через стандартные потоки: сеть и открытые порты не нужны.
"""

import base64
import json
import logging
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_CLONE_FOLDER = Path(r"D:\JarvisVoice")
# Модель плохо читает длинные русские фразы, поэтому текст делится на части.
CHUNK_LIMIT = 180
# Длинное начало делим по запятой, чтобы ответ зазвучал раньше.
FIRST_PART_LIMIT = 80
FIRST_PART_MIN = 15

# Модель иногда добавляет до или после речи короткий стук. Узнаём его так:
# он длится недолго и отделён от речи заметной тишиной.
FRAME_SECONDS = 0.01
QUIET_LEVEL = 10 ** (-48 / 20)
MAX_KNOCK_SECONDS = 0.12
MIN_GAP_SECONDS = 0.15
EDGE_SECONDS = 0.05
FADE_SECONDS = 0.01
# При сбое модель отвечает на короткую фразу долгим шумом.
MAX_SECONDS_PER_LETTER = 0.2
EXTRA_SECONDS = 2.5
# Дольше этого одна часть не создаётся даже на медленной видеокарте.
ANSWER_SECONDS = 60
# Модель загружается около минуты. Запас нужен для медленного диска.
LOAD_SECONDS = 180


def clone_folder() -> Path:
    """Папка с моделью. JARVIS_CLONE_DIR позволяет её поменять."""
    return Path(os.environ.get("JARVIS_CLONE_DIR") or DEFAULT_CLONE_FOLDER)


def split_for_clone(text: str, limit: int = CHUNK_LIMIT) -> list[str]:
    """Делит текст на части по предложениям, а слишком длинные — по словам."""
    parts: list[str] = []
    for sentence in re.split(r"(?<=[.!?…;])\s+|\n+", text):
        current = ""
        for word in sentence.split():
            while len(word) > limit:
                if current:
                    parts.append(current)
                    current = ""
                parts.append(word[:limit])
                word = word[limit:]
            if current and len(current) + 1 + len(word) > limit:
                parts.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        if current:
            parts.append(current)
    if parts and len(parts[0]) > FIRST_PART_LIMIT:
        pauses = [match.end() for match in re.finditer(r"[,:—](?= )", parts[0])]
        suitable = [end for end in pauses if FIRST_PART_MIN <= end <= FIRST_PART_LIMIT]
        if suitable:
            parts[:1] = [parts[0][:suitable[-1]], parts[0][suitable[-1]:].strip()]
    # Часть из одних знаков препинания модель превращает в странные звуки.
    return [part for part in parts if any(symbol.isalnum() for symbol in part)]


def clean_edges(audio: np.ndarray, rate: int) -> np.ndarray:
    """Убирает стук по краям и щелчки в начале и конце части."""
    frame = int(rate * FRAME_SECONDS)
    count = len(audio) // frame
    if not count:
        return audio
    frames = audio[:count * frame].reshape(count, frame).astype(np.float32) / 32768
    loud = np.flatnonzero(np.sqrt((frames ** 2).mean(axis=1)) > QUIET_LEVEL)
    if not len(loud):
        return audio
    # Соседние громкие места с короткой паузой между ними — это одна речь.
    groups = np.split(loud, np.flatnonzero(np.diff(loud) * FRAME_SECONDS > MIN_GAP_SECONDS) + 1)

    def is_knock(group: np.ndarray) -> bool:
        return (group[-1] - group[0] + 1) * FRAME_SECONDS <= MAX_KNOCK_SECONDS

    speech = list(groups)
    while len(speech) > 1 and is_knock(speech[-1]):
        speech.pop()
    while len(speech) > 1 and is_knock(speech[0]):
        speech.pop(0)
    edge = int(rate * EDGE_SECONDS)
    start, end = 0, len(audio)
    if speech[0] is not groups[0]:
        start = max(0, speech[0][0] * frame - edge)
    if speech[-1] is not groups[-1]:
        end = min(len(audio), (speech[-1][-1] + 1) * frame + edge)
    result = audio[start:end].astype(np.float32)

    fade = min(int(rate * FADE_SECONDS), len(result) // 2)
    if fade:
        curve = np.linspace(0, 1, fade, dtype=np.float32)
        result[:fade] *= curve
        result[-fade:] *= curve[::-1]
    return result.astype(np.int16)


def is_plausible(audio: np.ndarray, rate: int, text: str, speed: float) -> bool:
    """Проверяет, что звук не слишком длинный для такого текста."""
    # Числа записаны короче, чем звучат: «2026» читается как несколько слов.
    letters = sum(6 if symbol.isdigit() else 1 for symbol in text)
    return len(audio) / rate <= (EXTRA_SECONDS + letters * MAX_SECONDS_PER_LETTER) / speed


class CloneVoice:
    """Запускает процесс с моделью и получает от него звук."""

    def __init__(self, folder: Path, worker: Path, python: str | None = None) -> None:
        self._folder = folder
        self._worker = worker
        self._python = Path(python) if python else folder / "venv" / "Scripts" / "python.exe"
        self._lock = threading.Lock()
        # Процесс отвечает по очереди, поэтому и спрашиваем его по одному.
        self._request_lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._answers: queue.Queue[dict] = queue.Queue()
        self._ready = threading.Event()
        # После падения не запускаем процесс снова на каждой фразе.
        self._failed = False

    @property
    def is_installed(self) -> bool:
        """Проверяет, что есть Python клона, модель и образцы голоса."""
        return (
            self._python.is_file()
            and (self._folder / "model" / "model.pth").is_file()
            and any((self._folder / "reference").glob("*.wav"))
        )

    def start(self) -> None:
        """Запускает загрузку модели и сразу возвращается."""
        with self._lock:
            if self._process or self._failed or not self.is_installed:
                return
            self._answers = queue.Queue()
            self._ready = threading.Event()
            try:
                with open(self._folder / "worker.log", "w", encoding="utf-8") as log_file:
                    self._process = subprocess.Popen(
                        [str(self._python), "-I", "-u", str(self._worker), str(self._folder)],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log_file,
                        text=True, encoding="utf-8",
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
            except OSError:
                logger.exception("Процесс клона голоса не запустился")
                self._failed = True
                return
            threading.Thread(
                target=self._read, args=(self._process, self._answers, self._ready),
                name="clone_voice", daemon=True,
            ).start()

    def _read(self, process: subprocess.Popen, answers: queue.Queue, ready: threading.Event) -> None:
        for line in process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("ready"):
                ready.set()
            else:
                answers.put(message)
        with self._lock:
            # Если процесс остановили сами, это не поломка.
            if self._process is process:
                logger.error("Клон голоса остановился. Подробности в %s",
                             self._folder / "worker.log")
                self._process = None
                self._failed = True
                ready.clear()
        answers.put({"error": "процесс остановился"})

    def wait_until_ready(self, seconds: float) -> bool:
        """Ждёт запуска клона. False — время вышло."""
        return self._ready.wait(seconds)

    def synthesize(
        self, text: str, speed: float, cancelled: Callable[[], bool] = lambda: False
    ) -> tuple[np.ndarray, int] | None:
        """Возвращает звук или None, если фразу отменили или клон не смог её создать."""
        self.start()
        with self._request_lock:
            return self._request(text, speed, cancelled)

    def _wait_for_loading(self, cancelled: Callable[[], bool]) -> subprocess.Popen | None:
        """Ждёт загрузку модели. Ожидание прерывают остановка и падение процесса."""
        process, ready = self._process, self._ready
        deadline = time.monotonic() + LOAD_SECONDS
        while process is not None and self._process is process and not cancelled():
            if ready.wait(0.2):
                return process
            if time.monotonic() > deadline:
                logger.error("Клон голоса загружается слишком долго")
                self.stop()
                self._failed = True
        return None

    def _request(
        self, text: str, speed: float, cancelled: Callable[[], bool]
    ) -> tuple[np.ndarray, int] | None:
        process = self._wait_for_loading(cancelled)
        answers = self._answers
        if process is None:
            return None
        try:
            process.stdin.write(json.dumps({"text": text, "speed": speed}) + "\n")
            process.stdin.flush()
            answer = answers.get(timeout=ANSWER_SECONDS)
            if "error" in answer:
                logger.error("Клон не произнёс фразу: %s", answer["error"])
                return None
            audio = np.frombuffer(base64.b64decode(answer["audio"]), dtype=np.int16)
            rate = int(answer["rate"])
            audio = clean_edges(audio, rate)
            if not is_plausible(audio, rate, text, speed):
                logger.error("Клон создал слишком длинный звук, фразу прочитает запасной голос")
                return None
            return audio, rate
        except queue.Empty:
            logger.error("Клон голоса не ответил вовремя")
            self.stop()
            self._failed = True
        except (OSError, KeyError, ValueError):
            logger.exception("Не получилось получить звук от клона")
        return None

    def stop(self) -> None:
        """Завершает процесс и освобождает видеокарту."""
        with self._lock:
            process, self._process = self._process, None
            self._failed = False
            self._ready.clear()
        if process:
            process.kill()
            process.wait()
