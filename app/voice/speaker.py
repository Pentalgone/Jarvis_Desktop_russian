"""Голос Джарвиса. Речь создаётся на компьютере, интернет не нужен."""

import logging
import queue
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Iterator

import numpy as np
import sounddevice

from app.voice.clone_voice import CloneVoice, split_for_clone
from app.voice.fish_voice import SAMPLE_RATE, FishVoice
from app.voice.phrases import PhraseLibrary, make_chime
from app.voice.voices import (
    CLONE_VOICE, DEFAULT_VOICE, FISH_VOICE, RECORDINGS_VOICE, SILENT_VOICE, SPEEDS, VOICES,
    Voice, shape_voice,
)

logger = logging.getLogger(__name__)

LEVELS_PER_SECOND = 30
MAX_SAMPLE_VALUE = 32768
# После речи в комнате ещё остаётся эхо, и микрофон может его услышать.
ECHO_SECONDS = 0.4

SPEECH_REPLACEMENTS = [
    # Вместо полного пути произносим только имя файла.
    (r"[A-Za-z]:\\(?:[^\\\n]+\\)*([^\\\n]+?)\.\w{2,4}(?=\W|$)", r"\1"),
    (r"(?<!\w)\+(\d+)°", r"плюс \1 градусов"),
    (r"(?<!\w)[-−](\d+)°", r"минус \1 градусов"),
    (r"(\d+)°", r"\1 градусов"),
    (r"(\d)\s*м/с", r"\1 метров в секунду"),
    (r"(\d)\s*%", r"\1 процентов"),
    (r"[«»\"*_#]", ""),
]


def prepare_for_speech(text: str) -> str:
    """Заменяет значки словами, чтобы голос правильно их прочитал."""
    for pattern, replacement in SPEECH_REPLACEMENTS:
        text = re.sub(pattern, replacement, text)
    return text.strip()


def loudness_levels(
    audio: np.ndarray, rate: int, levels_per_second: int = LEVELS_PER_SECOND
) -> list[float]:
    """Считает громкость по частям, чтобы сфера двигалась вместе с речью."""
    part_size = max(1, rate // levels_per_second)
    samples = audio.astype(np.float32) / MAX_SAMPLE_VALUE
    if samples.ndim == 2:
        samples = samples.mean(axis=1)
    levels = []
    for start in range(0, len(samples), part_size):
        part = samples[start:start + part_size]
        # Обычная громкость речи невелика, поэтому усиливаем её для анимации.
        loudness = float(np.sqrt(np.mean(part ** 2))) * 3
        levels.append(round(min(1.0, loudness), 3))
    return levels


def prepare_ahead(parts: Iterator) -> Iterator:
    """Готовит следующую часть, пока звучит текущая, чтобы не было долгих пауз."""
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prepare_voice")
    try:
        upcoming = executor.submit(next, parts, None)
        while (part := upcoming.result()) is not None:
            upcoming = executor.submit(next, parts, None)
            yield part
    finally:
        # После остановки не ждём часть, которая уже никому не нужна.
        executor.shutdown(wait=False, cancel_futures=True)


class Speaker:
    """Произносит фразы по очереди в отдельном потоке."""

    _clone: CloneVoice | None = None
    _fish: FishVoice | None = None
    # Без настройки ни один агент не говорит через Fish Audio.
    _get_fish_voice: Callable[[str], str] = staticmethod(lambda agent: "")
    _stop_requested: threading.Event | None = None

    def __init__(
        self,
        app_folder: Path,
        get_voice: Callable[[], tuple[str, str]],
        get_other_voice: Callable[[], str],
        recordings: PhraseLibrary,
        get_espeak_folder: Callable[[], Path],
        on_start: Callable[[list[float]], None],
        on_end: Callable[[], None],
        clone: CloneVoice | None = None,
        fish: FishVoice | None = None,
        get_fish_voice: Callable[[str], str] = lambda agent: "",
    ) -> None:
        self._app_folder = app_folder
        self._get_voice = get_voice
        self._get_other_voice = get_other_voice
        self._recordings = recordings
        self._model_path = ""
        self._model = None
        self._get_espeak_folder = get_espeak_folder
        self._on_start = on_start
        self._on_end = on_end
        self._clone = clone
        self._fish = fish
        # Каким голосом Fish Audio говорит агент. Пустая строка — агент говорит без интернета.
        self._get_fish_voice = get_fish_voice
        # Отдельная модель для файлов: основная в это время может произносить ответ.
        self._file_model = None
        self._file_lock = threading.Lock()
        # Текст, вид записи и голос для прослушивания. Обычно голос берётся из настроек.
        self._phrases: queue.Queue[tuple[str, str, str]] = queue.Queue()
        self._stop_requested = threading.Event()
        self._busy = False
        self._playing = False
        self._quiet_after = 0.0
        threading.Thread(target=self._run, name="speaker", daemon=True).start()

    @property
    def is_speaking(self) -> bool:
        """Говорит ли Джарвис сейчас, включая короткое эхо после речи."""
        # Пока фраза только готовится, Джарвис молчит и микрофон должен слушать.
        return self._playing or time.monotonic() < self._quiet_after

    @property
    def clone_available(self) -> bool:
        """Установлен ли клон голоса."""
        return self._clone is not None and self._clone.is_installed

    def _uses_clone(self) -> bool:
        voice_id = self._get_voice()[0]
        if voice_id == RECORDINGS_VOICE:
            voice_id = self._get_other_voice()
        return voice_id == CLONE_VOICE

    def warm_up(self) -> None:
        """Заранее загружает клон, если он выбран, и выгружает, если нет."""
        if self._clone is None:
            return
        self._clone.start() if self._uses_clone() else self._clone.stop()

    def say(self, text: str, phrase: str = "") -> None:
        """Озвучивает ответ. phrase подсказывает, какая готовая запись подходит."""
        self.stop()
        self._phrases.put((text, phrase, ""))

    def say_next(self, text: str, phrase: str = "") -> None:
        """Озвучивает ответ после текущей фразы, не обрывая её."""
        self._phrases.put((text, phrase, ""))

    def preview(self, text: str, voice_id: str) -> None:
        """Произносит пример этим голосом, но в настройках ничего не меняет."""
        self.stop()
        self._phrases.put((text, "greeting", voice_id))

    def acknowledge(self) -> None:
        """Сразу подтверждает, что команда услышана."""
        self.say("Принято.", "working")

    def stop(self) -> None:
        """Останавливает речь и очищает очередь фраз."""
        while not self._phrases.empty():
            try:
                self._phrases.get_nowait()
            except queue.Empty:
                break
        if self._busy:
            self._stop_requested.set()

    def _run(self) -> None:
        try:
            self.warm_up()
            # Заранее загружаем выбранный голос, чтобы приветствие прозвучало быстрее.
            voice = VOICES.get(self._get_voice()[0]) or VOICES.get(self._get_other_voice())
            if self._uses_clone():
                # Пока клон загружается, отвечает запасной голос.
                voice = VOICES[DEFAULT_VOICE]
            if voice:
                self._load_model(voice)
        except Exception:
            # Без голоса приложение продолжает работать и показывает ответы текстом.
            logger.exception("Голос не загрузился")

        while True:
            text, phrase, preview_voice = self._phrases.get()
            self._stop_requested.clear()
            self._busy = True
            try:
                # Клон отдаёт длинный ответ частями: первая звучит, не дожидаясь остальных.
                for audio, rate in prepare_ahead(
                    self._prepare_sounds(text, phrase, preview_voice)
                ):
                    if self._stop_requested.is_set():
                        break
                    # Голос из интернета приходит частями, и длина ещё неизвестна.
                    is_stream = not isinstance(audio, np.ndarray)
                    if is_stream or len(audio):
                        self._playing = True
                        try:
                            if is_stream:
                                self._play_stream(audio, rate)
                            else:
                                self._play(audio, rate)
                        finally:
                            self._quiet_after = time.monotonic() + ECHO_SECONDS
                            self._playing = False
            except Exception:
                logger.exception("Не получилось произнести фразу")
            finally:
                self._busy = False
                self._on_end()

    def _load_model(self, voice: Voice):
        """Загружает модель голоса, только если выбран другой голос."""
        if self._model_path != voice.model_path:
            from piper import PiperVoice

            self._model = PiperVoice.load(
                str(self._app_folder / voice.model_path),
                espeak_data_dir=str(self._get_espeak_folder()),
            )
            self._model_path = voice.model_path
        return self._model

    def _prepare_sounds(
        self, text: str, phrase: str, preview_voice: str = ""
    ) -> Iterator[tuple[np.ndarray | Iterator[np.ndarray], int]]:
        """Выбирает готовую запись, голос из интернета, клон, Piper или тишину."""
        voice_id, speed = self._get_voice()
        voice_id = preview_voice or voice_id
        if self._clone is not None and not self._uses_clone() and voice_id != CLONE_VOICE:
            # Клон больше не выбран, поэтому видеокарта ему не нужна.
            self._clone.stop()
        fish_voice = self._get_fish_voice(voice_id)
        if fish_voice and self._fish is not None and self._fish.has_keys:
            # Агент с голосом из Fish Audio говорит им всё. Без связи — как раньше.
            sounds = self._fish.start(
                prepare_for_speech(text), round(1 / SPEEDS[speed], 2), fish_voice)
            if sounds is not None:
                yield sounds, SAMPLE_RATE
                return
        if voice_id == RECORDINGS_VOICE:
            recording = self._recordings.load(phrase)
            if recording:
                yield recording
                return
            voice_id = self._get_other_voice()
            if voice_id == SILENT_VOICE:
                # Напоминание нельзя пропустить, поэтому о нём всегда сообщает сигнал.
                is_reminder = phrase == "reminder"
                yield make_chime() if is_reminder else (np.array([], dtype=np.int16), 0)
                return
        if voice_id == CLONE_VOICE and phrase == "working":
            # Клон медленный, а запоздалое «Принято» только задержит ответ.
            yield np.array([], dtype=np.int16), 0
        elif voice_id == CLONE_VOICE:
            yield from self._clone_sounds(text, speed)
        elif voice_id == FISH_VOICE:
            yield self._fish_sound(text, speed)
        else:
            yield self._synthesize(text, VOICES[voice_id], speed)

    def _fish_sound(
        self, text: str, speed: str
    ) -> tuple[np.ndarray | Iterator[np.ndarray], int]:
        """Начинает речь через интернет. Если не получилось, фразу читает Piper."""
        if self._fish and self._fish.is_ready:
            # SPEEDS задаёт длительность, а сервису нужна скорость.
            sounds = self._fish.start(prepare_for_speech(text), round(1 / SPEEDS[speed], 2))
            if sounds is not None:
                return sounds, SAMPLE_RATE
        return self._synthesize(text, VOICES[DEFAULT_VOICE], speed)

    def _clone_sounds(self, text: str, speed: str) -> Iterator[tuple[np.ndarray, int]]:
        """Озвучивает части клоном. Если он не готов, остаток читает Piper."""
        parts = split_for_clone(prepare_for_speech(text))
        for number, part in enumerate(parts):
            # SPEEDS задаёт длительность, а клону нужна скорость.
            sound = None
            if self._clone:
                sound = self._clone.synthesize(
                    part, round(1 / SPEEDS[speed], 2), cancelled=self._is_cancelled
                )
            if self._is_cancelled():
                return
            if sound is None:
                yield self._synthesize(" ".join(parts[number:]), VOICES[DEFAULT_VOICE], speed)
                return
            yield sound

    def _is_cancelled(self) -> bool:
        return self._stop_requested is not None and self._stop_requested.is_set()

    def _prepare_sound(self, text: str, phrase: str) -> tuple[np.ndarray, int]:
        """Первая часть озвучки. Для всех голосов, кроме клона, она единственная."""
        return next(self._prepare_sounds(text, phrase))

    def _synthesize(self, text: str, voice: Voice, speed: str) -> tuple[np.ndarray, int]:
        """Создаёт речь выбранным голосом и возвращает звук и его частоту."""
        from piper import SynthesisConfig

        model = self._load_model(voice)
        # Понижение голоса удлиняет запись, поэтому сначала создаём чуть более быструю речь.
        length_scale = voice.length_scale * SPEEDS[speed] * voice.pitch
        config = SynthesisConfig(length_scale=length_scale)
        chunks = list(model.synthesize(prepare_for_speech(text), config))
        if not chunks:
            return np.array([], dtype=np.int16), model.config.sample_rate
        audio = np.concatenate([chunk.audio_int16_array for chunk in chunks])
        rate = chunks[0].sample_rate
        return shape_voice(audio, rate, voice), rate

    def create_speech(self, text: str) -> tuple[np.ndarray, int]:
        """Создаёт озвучку для файла и не мешает Джарвису говорить.

        Здесь всегда используется обычный голос Piper. Клон и готовые записи в файлы
        не попадают.
        """
        from piper import PiperVoice, SynthesisConfig

        voice = VOICES[DEFAULT_VOICE]
        with self._file_lock:
            if self._file_model is None:
                self._file_model = PiperVoice.load(
                    str(self._app_folder / voice.model_path),
                    espeak_data_dir=str(self._get_espeak_folder()),
                )
            chunks = list(self._file_model.synthesize(
                prepare_for_speech(text), SynthesisConfig(length_scale=voice.length_scale)))
        if not chunks:
            return np.array([], dtype=np.int16), self._file_model.config.sample_rate
        audio = np.concatenate([chunk.audio_int16_array for chunk in chunks])
        return audio, chunks[0].sample_rate

    def _play(self, audio: np.ndarray, rate: int) -> None:
        """Проигрывает звук короткими частями, чтобы его можно было сразу остановить."""
        part_size = rate // 10
        # У записей бывает два канала (стерео), а у созданной речи всегда один.
        sound = audio if audio.ndim == 2 else audio.reshape(-1, 1)
        channels = sound.shape[1]
        with sounddevice.OutputStream(samplerate=rate, channels=channels, dtype="int16") as stream:
            self._on_start(loudness_levels(audio, rate))
            for start in range(0, len(sound), part_size):
                if self._stop_requested.is_set():
                    stream.abort()
                    return
                # Запись из файла бывает только для чтения, а драйверу нужна обычная копия.
                stream.write(np.array(sound[start:start + part_size], order="C"))

    def _play_stream(self, sounds: Iterator[np.ndarray], rate: int) -> None:
        """Проигрывает речь, которая ещё приходит из интернета."""
        part_size = rate // 10
        try:
            with sounddevice.OutputStream(
                samplerate=rate, channels=1, dtype="int16", latency="high",
            ) as stream:
                for sound in sounds:
                    if self._is_cancelled():
                        stream.abort()
                        return
                    # Громкость следующих частей ещё неизвестна, поэтому сообщаем её по одной.
                    self._on_start(loudness_levels(sound, rate))
                    for start in range(0, len(sound), part_size):
                        if self._is_cancelled():
                            stream.abort()
                            return
                        stream.write(sound[start:start + part_size].reshape(-1, 1))
        finally:
            sounds.close()
