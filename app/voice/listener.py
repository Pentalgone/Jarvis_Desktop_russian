"""Распознавание речи без интернета и отклик на слово для вызова, по умолчанию «Джарвис»."""

import json
import logging
import queue
import re
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice

from app.understanding import text_tools

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK_SIZE = 2000
MAX_QUEUED_BLOCKS = 50
MAX_SAMPLE_VALUE = 32768
COMMAND_WAIT_SECONDS = 8
ANSWER_WAIT_SECONDS = 20
# После имени человек часто сразу продолжает. Отвечаем, только если он замолчал.
CALL_DELAY_SECONDS = 1.5

# Так распознавание иногда слышит имя. Это обычные слова, поэтому засчитываем их
# только в начале фразы и только если дальше идёт команда.
MISHEARD_NAME = re.compile(r"^(?:джерри|жары|джарви)\s+(?=\S)", re.IGNORECASE)


class ListeningSession:
    """Решает, обращаются ли к Джарвису или просто разговаривают рядом."""

    def __init__(self) -> None:
        self._listen_until = 0.0

    def is_waiting(self, now: float) -> bool:
        """Ждёт ли Джарвис команду без повторного обращения по имени."""
        return now < self._listen_until

    def expect_answer(self, now: float) -> None:
        """После вопроса Джарвиса отвечать можно без имени."""
        self._listen_until = now + ANSWER_WAIT_SECONDS

    def wait_for_command(self, now: float) -> None:
        """После ответа на имя заново отсчитывает время для команды."""
        self._listen_until = now + COMMAND_WAIT_SECONDS

    def accept(self, phrase: str, now: float) -> str | None:
        """Возвращает команду или None, если фраза была не для Джарвиса."""
        text = phrase.strip()
        # Похожие слова засчитываем только для имени «Джарвис».
        if text_tools.get_wake_word() == text_tools.DEFAULT_WAKE_WORD:
            text = MISHEARD_NAME.sub("джарвис ", text)
        if not text:
            return None
        named = text_tools.find_name(text)
        if named:
            command = named[0].strip()
            # Если прозвучало только имя, ждём команду в следующей фразе.
            only_name = not text_tools.remove_wake_word(command)[1]
            self._listen_until = now + COMMAND_WAIT_SECONDS if only_name else 0.0
            return command
        if self.is_waiting(now):
            self._listen_until = 0.0
            return text
        return None


class Listener:
    """Слушает микрофон в отдельном потоке. Запись звука нигде не сохраняется."""

    def __init__(
        self,
        get_model_folder: Callable[[], Path],
        is_speaking: Callable[[], bool],
        on_command: Callable[[str], None],
        on_partial: Callable[[str, bool], None],
        on_level: Callable[[float], None],
        on_error: Callable[[str], None],
        on_interrupt: Callable[[], None] = lambda: None,
        refine: Callable[[bytes, str], str] = lambda sound, text: text,
    ) -> None:
        self._get_model_folder = get_model_folder
        self._is_speaking = is_speaking
        self._on_command = on_command
        self._on_partial = on_partial
        self._on_level = on_level
        self._on_error = on_error
        # Вызывается, когда человек назвал имя, пока Джарвис говорит: речь надо остановить.
        self._on_interrupt = on_interrupt
        # Уточняет текст команды по её звуку. Без интернета возвращает текст как есть.
        self._refine = refine
        # Звук текущей фразы: он нужен, если фраза окажется командой.
        self._utterance = bytearray()
        self._session = ListeningSession()
        # Когда ответить на имя, если команды так и не будет.
        self._call_at: float | None = None
        self._model = None
        self._stop_event: threading.Event | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        """Включает микрофон в отдельном потоке."""
        with self._lock:
            if self._stop_event and not self._stop_event.is_set():
                return
            # У каждого запуска свой сигнал остановки. Поэтому при быстром
            # выключении и включении старый поток не продолжит работу.
            self._stop_event = threading.Event()
            threading.Thread(
                target=self._run, args=(self._stop_event,), name="listener", daemon=True
            ).start()

    def stop(self) -> None:
        """Выключает микрофон."""
        with self._lock:
            if self._stop_event:
                self._stop_event.set()

    def expect_answer(self) -> None:
        """Разрешает ответить без слова «Джарвис»."""
        self._session.expect_answer(time.monotonic())

    def _run(self, stop_event: threading.Event) -> None:
        try:
            self._listen(stop_event)
        except Exception:
            logger.exception("Микрофон не запустился или отключился")
            if not stop_event.is_set():
                stop_event.set()
                self._on_error("Не получилось включить микрофон. Проверьте, что он подключён "
                               "и что в Windows ему разрешён доступ.")

    def _listen(self, stop_event: threading.Event) -> None:
        from vosk import KaldiRecognizer, Model, SetLogLevel

        if self._model is None:
            SetLogLevel(-1)
            self._model = Model(str(self._get_model_folder()))
        recognizer = KaldiRecognizer(self._model, SAMPLE_RATE)
        # Второй распознаватель слушает только во время речи Джарвиса и ищет его имя.
        interrupter = KaldiRecognizer(self._model, SAMPLE_RATE)
        self._call_at = None
        blocks: queue.Queue[bytes] = queue.Queue(maxsize=MAX_QUEUED_BLOCKS)

        def receive_sound(data, frame_count, time_info, status) -> None:
            try:
                blocks.put_nowait(bytes(data))
            except queue.Full:
                # Если компьютер не успевает, лучше пропустить звук, чем отвечать с опозданием.
                pass

        was_speaking = False
        with sounddevice.RawInputStream(
            samplerate=SAMPLE_RATE, blocksize=BLOCK_SIZE, dtype="int16", channels=1,
            callback=receive_sound,
        ) as stream:
            while not stop_event.is_set():
                try:
                    block = blocks.get(timeout=0.3)
                except queue.Empty:
                    if not stream.active:
                        raise OSError("Микрофон отключён")
                    continue

                if self._is_speaking():
                    # Команды в это время не принимаем, иначе Джарвис ответит сам себе.
                    # Но имя слышим: тогда он замолкает и ждёт, что ему скажут.
                    was_speaking = True
                    self._call_at = None
                    self._listen_for_name(interrupter, block)
                    continue
                if was_speaking:
                    recognizer.Reset()
                    self._utterance.clear()
                    was_speaking = False
                self._process_block(recognizer, block)

    def _listen_for_name(self, recognizer, block: bytes) -> None:
        """Останавливает речь Джарвиса, если человек назвал его по имени."""
        is_final = recognizer.AcceptWaveform(block)
        result = json.loads(recognizer.Result() if is_final else recognizer.PartialResult())
        heard = result.get("text" if is_final else "partial", "")
        if heard and text_tools.find_name(heard):
            recognizer.Reset()
            self._session.wait_for_command(time.monotonic())
            self._on_interrupt()

    def _process_block(self, recognizer, block: bytes) -> None:
        samples = np.frombuffer(block, dtype=np.int16).astype(np.float32) / MAX_SAMPLE_VALUE
        self._on_level(min(1.0, float(np.sqrt(np.mean(samples ** 2))) * 6))

        now = time.monotonic()
        self._utterance.extend(block)
        if not recognizer.AcceptWaveform(block):
            partial = json.loads(recognizer.PartialResult()).get("partial", "")
            is_for_assistant = self._session.is_waiting(now) or bool(text_tools.find_name(partial))
            # Чужие разговоры на экране не показываем.
            self._on_partial(partial if is_for_assistant else "", self._session.is_waiting(now))
            if partial:
                self._call_at = None
            elif self._call_at is not None and now >= self._call_at:
                self._call_at = None
                self._session.wait_for_command(now)
                self._on_command(text_tools.get_wake_word())
            return

        phrase = json.loads(recognizer.Result()).get("text", "")
        sound = bytes(self._utterance)
        self._utterance.clear()
        command = self._session.accept(phrase, now)
        self._on_partial("", self._session.is_waiting(now))
        if not command:
            return
        if not text_tools.remove_wake_word(command)[1]:
            self._call_at = now + CALL_DELAY_SECONDS
            return
        self._call_at = None
        # Точный текст приходит из интернета, поэтому ждём его в отдельном потоке:
        # микрофон в это время продолжает слушать.
        threading.Thread(
            target=lambda: self._on_command(self._refine(sound, command) or command),
            name="refine_command", daemon=True,
        ).start()
