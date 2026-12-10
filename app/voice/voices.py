"""Список голосов и обработка звука в стиле Джарвиса."""

from dataclasses import dataclass

import numpy as np

from app.paths import app_folder

DEFAULT_VOICE = "jarvis_radio"
DEFAULT_SPEED = "normal"
# Если готовой записи нет, ответ озвучивает голос в стиле Джарвиса, а не тишина.
DEFAULT_OTHER_VOICE = "jarvis_radio"
# Голос из готовых записей и режим, в котором остальные ответы видны только на экране.
RECORDINGS_VOICE = "recordings"
SILENT_VOICE = "none"
# Клон голоса из отдельной установки. Без неё вместо него говорит Piper.
CLONE_VOICE = "clone"
# Голос из интернета. Если связи нет, вместо него говорит Piper.
FISH_VOICE = "fish"
# Агенты, которые говорят голосами из библиотеки Fish Audio. Номер голоса взят из его ссылки.
# Без интернета Джарвис говорит готовыми записями, а остальные — голосом Piper.
FISH_AGENT_VOICES = {
    RECORDINGS_VOICE: "3fc339d7c6474b11a221708e2a7b1c4b",
    "jarvis_deep": "cef90f44d531418080fadf6fac929956",
}

# Длительность звуков: чем больше число, тем медленнее речь.
SPEEDS = {"slow": 1.2, "normal": 1.0, "fast": 0.85}

MAX_SAMPLE_VALUE = 32767
# Короткие тихие отражения звука: задержка в секундах и громкость.
# Так голос звучит, будто в зале, но речь остаётся разборчивой.
ROOM_REFLECTIONS = ((0.013, 0.20), (0.029, 0.15), (0.047, 0.10), (0.083, 0.06))


@dataclass(frozen=True)
class Voice:
    """Голос: модель Piper и обработка, которая меняет его звучание."""

    id: str
    title: str
    description: str
    model_path: str
    length_scale: float = 1.0
    has_room_effect: bool = False
    # Высота голоса: 1 — обычная, меньше 1 — ниже.
    pitch: float = 1.0
    # Обработка звука: clean — без неё, warm — мягче, radio — как из динамика.
    sound: str = "clean"


def _piper_path(name: str) -> str:
    # Dmitri was distributed separately and is not part of the reproducible
    # installer. Keep it when present; otherwise use the verified Ruslan model.
    if name == "dmitri":
        dmitri = app_folder() / "voice_models" / "piper_dmitri" / "ru_RU-dmitri-medium.onnx"
        if not dmitri.is_file():
            name = "ruslan"
    return f"voice_models/piper_{name}/ru_RU-{name}-medium.onnx"


VOICES = {
    voice.id: voice
    for voice in (
        Voice("jarvis_deep", "Титан", "Глубокий живой голос из Fish Audio", _piper_path("ruslan"),
              length_scale=1.08, has_room_effect=True, pitch=0.90, sound="warm"),
        Voice("jarvis_radio", "Джарвис из динамика", "Чёткий, как из шлема", _piper_path("dmitri"),
              length_scale=1.03, has_room_effect=True, pitch=0.96, sound="radio"),
        Voice("dmitri", "Дмитрий", "Мужской, без эффекта", _piper_path("dmitri")),
        Voice("ruslan", "Руслан", "Мужской", _piper_path("ruslan")),
        Voice("irina", "Ирина", "Женский", _piper_path("irina")),
    )
}


def add_room_effect(audio: np.ndarray, rate: int) -> np.ndarray:
    """Добавляет к речи короткое эхо небольшого зала."""
    if not len(audio):
        return audio
    speech = audio.astype(np.float32)
    tail = int(max(delay for delay, _ in ROOM_REFLECTIONS) * rate)
    mixed = np.concatenate([speech, np.zeros(tail, dtype=np.float32)])
    for delay, volume in ROOM_REFLECTIONS:
        start = int(delay * rate)
        mixed[start:start + len(speech)] += speech * volume

    # Сумма отражений может выйти за допустимые числа и захрипеть.
    peak = float(np.abs(mixed).max())
    if peak > MAX_SAMPLE_VALUE:
        mixed *= MAX_SAMPLE_VALUE / peak
    return mixed.astype(np.int16)


def lower_pitch(audio: np.ndarray, pitch: float) -> np.ndarray:
    """Меняет высоту голоса. Чем ниже голос, тем длиннее становится запись."""
    if pitch == 1 or not len(audio):
        return audio
    positions = np.linspace(0, len(audio) - 1, round(len(audio) / pitch))
    return np.interp(positions, np.arange(len(audio)), audio).astype(np.int16)


def _change_tone(audio: np.ndarray, rate: int, sound: str) -> np.ndarray:
    """Делает одни частоты громче, а другие тише."""
    if sound == "clean" or not len(audio):
        return audio
    spectrum = np.fft.rfft(audio.astype(np.float32))
    frequencies = np.fft.rfftfreq(len(audio), 1 / rate)
    if sound == "warm":
        # Чуть больше низких частот и меньше резких высоких.
        volume = 1 + 0.35 * np.exp(-((frequencies - 180) / 120) ** 2)
        volume /= np.sqrt(1 + (frequencies / 6500) ** 4)
    else:
        # Маленький динамик плохо передаёт и самые низкие, и самые высокие частоты.
        low_cut = 1 / np.sqrt(1 + (220 / np.maximum(frequencies, 1)) ** 4)
        volume = low_cut / np.sqrt(1 + (frequencies / 4800) ** 6)
    changed = np.fft.irfft(spectrum * volume, len(audio))
    peak = float(np.abs(changed).max())
    if peak > MAX_SAMPLE_VALUE:
        changed *= MAX_SAMPLE_VALUE / peak
    return changed.astype(np.int16)


def shape_voice(audio: np.ndarray, rate: int, voice: Voice) -> np.ndarray:
    """Применяет все настройки звучания выбранного голоса."""
    shaped = _change_tone(lower_pitch(audio, voice.pitch), rate, voice.sound)
    return add_room_effect(shaped, rate) if voice.has_room_effect else shaped
