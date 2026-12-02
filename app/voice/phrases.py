"""Короткие ответы готовыми записями.

Сначала берутся записи из личной папки пользователя, а если её нет — из программы.

Файлы называются по смыслу и номеру, например done_1.wav и done_2.wav.
Записи проигрываются без обработки.
"""

import logging
import random
import wave
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

# Когда звучит каждая группа записей. Другие названия файлов не используются.
PHRASE_KINDS = {
    "called": "услышал своё имя",
    "greeting": "поздоровался",
    "morning": "поздоровался утром",
    "thanks": "ответил на «спасибо»",
    "done": "успешно выполнил просьбу",
    "working": "услышал команду и начал её выполнять",
    "accepted": "согласился отменить действие",
    "diagnostics": "закончил проверку компьютера",
    "opening": "открывает программу или сайт",
    "image": "сделал снимок экрана",
    "ready": "запустился не утром или ответил на «как дела»",
    "noted": "запомнил факт или личную команду",
    "power_off": "выключает компьютер после подтверждения",
    "unknown": "не понял команду",
    "failed": "не смог выполнить действие",
    "nothing": "ничего не нашёл",
    "quote": "услышал просьбу «скажи фразу»",
    "song": "услышал просьбу «спой песню»",
}
# Если нужной записи нет, подойдёт близкая по смыслу.
SIMILAR_KINDS = {"opening": "done", "image": "done", "ready": "greeting"}
BYTES_PER_SAMPLE = 2
MAX_RECORDING_SECONDS = 15
# Цитаты и песню просят послушать нарочно, поэтому они могут быть длиннее.
LONG_RECORDING_SECONDS = {"quote": 30, "song": 240}

CHIME_RATE = 44100
CHIME_VOLUME = 9000
# Частота в герцах и длительность в секундах каждой ноты.
CHIME_NOTES = ((660, 0.16), (880, 0.34))


class PhraseLibrary:
    """Выбирает подходящую запись и не повторяет одну и ту же подряд."""

    def __init__(self, folder: Path, bundled_folder: Path | None = None) -> None:
        self._folder = folder
        # Записи, которые поставляются вместе с программой.
        self._bundled_folder = bundled_folder
        self._last_choice: dict[str, Path] = {}

    def choose(self, kind: str) -> Path | None:
        """Возвращает случайную запись нужной группы."""
        if kind not in PHRASE_KINDS:
            return None
        # Наборы не смешиваем: у личных записей может быть другой голос.
        has_own = any(self._folder.glob("*.wav"))
        folder = self._folder if has_own or not self._bundled_folder else self._bundled_folder
        recordings = sorted(folder.glob(f"{kind}_*.wav"))
        if not recordings:
            return self.choose(SIMILAR_KINDS.get(kind, ""))
        last_choice = self._last_choice.get(kind)
        # Если запись всего одна, повторить её всё равно придётся.
        others = [path for path in recordings if path != last_choice] or recordings
        choice = random.choice(others)
        self._last_choice[kind] = choice
        return choice

    def load(self, kind: str) -> tuple[np.ndarray, int] | None:
        """Читает запись как есть и возвращает звук и его частоту."""
        path = self.choose(kind)
        if path is None:
            return None
        try:
            with wave.open(str(path), "rb") as file:
                rate, channels = file.getframerate(), file.getnchannels()
                # Группа записана в начале имени: done_1.wav относится к done.
                group = path.stem.rsplit("_", 1)[0]
                limit = LONG_RECORDING_SECONDS.get(group, MAX_RECORDING_SECONDS)
                is_too_long = file.getnframes() > rate * limit
                if file.getsampwidth() != BYTES_PER_SAMPLE or is_too_long:
                    raise ValueError(f"нужна 16-битная запись не длиннее {limit} секунд")
                samples = np.frombuffer(file.readframes(file.getnframes()), dtype=np.int16)
            return samples.reshape(-1, channels), rate
        except (OSError, EOFError, ValueError, wave.Error):
            # Одна испорченная запись не должна мешать ответу на экране.
            logger.exception("Запись %s не открылась", path.name)
            return None


def make_chime() -> tuple[np.ndarray, int]:
    """Создаёт короткий сигнал для напоминаний, у которых нет готовой записи."""
    notes = []
    for frequency, duration in CHIME_NOTES:
        seconds = np.arange(int(CHIME_RATE * duration)) / CHIME_RATE
        # Громкость плавно снижается, поэтому нота не обрывается щелчком.
        volume = CHIME_VOLUME * np.exp(-seconds * 7)
        notes.append(np.sin(2 * np.pi * frequency * seconds) * volume)
    return np.concatenate(notes).astype(np.int16), CHIME_RATE
