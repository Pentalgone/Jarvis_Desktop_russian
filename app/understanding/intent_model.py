"""Мини-модель, которая определяет, что хочет пользователь.

Это логистическая регрессия на кусочках слов. Из-за кусочков она понимает
фразы с опечатками и другими окончаниями: у слов «презентация» и «презу»
есть общее начало. Обучение идёт прямо на компьютере.
"""

import json
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.understanding.intent_rules import fits_intent
from app.understanding.text_tools import normalize_text, words_to_digits

FEATURE_COUNT = 8192
TRAINING_STEPS = 260
LEARNING_RATE = 0.12
WEIGHT_DECAY = 1e-4
# Фраза пользователя важнее общих примеров, поэтому у неё больший вес.
USER_EXAMPLE_WEIGHT = 4.0

MIN_CONFIDENCE = 0.42
MIN_MARGIN = 0.12
# Доля кусочков фразы, которые встречались при обучении. Если она мала,
# модель видит незнакомые слова, и её уверенности верить нельзя.
MIN_KNOWN_SHARE = 0.5

# Программу и сайт легко перепутать: «открой твич» подходит к обоим. Если одно не
# нашлось, Джарвис откроет другое, поэтому сомнение между ними не мешает.
INTERCHANGEABLE_INTENTS = {"open_program", "open_website"}

@dataclass(frozen=True)
class Prediction:
    """Выбранное действие и то, насколько модель в нём уверена."""

    intent: str
    confidence: float
    is_confident: bool
    alternative: str = ""


def _text_pieces(text: str) -> list[tuple[str, float]]:
    """Делит фразу на слова, пары слов и кусочки по 3–5 букв с разным весом."""
    words = words_to_digits(normalize_text(text)).split()
    words = ["0" if word.isdigit() else word for word in words]
    pieces: list[tuple[str, float]] = []
    for word in words:
        pieces.append((f"w:{word}", 1.0))
        padded = f"<{word}>"
        for size in (3, 4, 5):
            for start in range(len(padded) - size + 1):
                pieces.append((f"c:{padded[start:start + size]}", 0.5))
    for left, right in zip(words, words[1:]):
        pieces.append((f"b:{left} {right}", 0.7))
    return pieces


def _piece_index(piece: str) -> int:
    # Встроенный hash() меняется при каждом запуске, а crc32 всегда одинаковый.
    return zlib.crc32(piece.encode("utf-8")) % FEATURE_COUNT


def _vectorize(text: str) -> np.ndarray:
    vector = np.zeros(FEATURE_COUNT, dtype=np.float32)
    for piece, weight in _text_pieces(text):
        vector[_piece_index(piece)] += weight
    length = np.linalg.norm(vector)
    return vector / length if length else vector


class IntentModel:
    """Определяет намерение и доучивается на фразах пользователя."""

    def __init__(self) -> None:
        self.intents: list[str] = []
        self._weights = np.zeros((FEATURE_COUNT, 0), dtype=np.float32)
        self._bias = np.zeros(0, dtype=np.float32)
        self._known_pieces: set[str] = set()
        self._user_phrases: dict[str, str] = {}

    def train(
        self,
        phrases_by_intent: dict[str, list[str]],
        user_examples: list[tuple[str, str]] | None = None,
    ) -> None:
        """Обучает модель с нуля на общих примерах и фразах пользователя."""
        user_examples = user_examples or []
        samples = [
            (phrase, intent, 1.0)
            for intent, phrases in phrases_by_intent.items()
            for phrase in phrases
        ]
        samples += [
            (phrase, intent, USER_EXAMPLE_WEIGHT)
            for phrase, intent in user_examples
            if intent in phrases_by_intent
        ]

        intents = sorted(phrases_by_intent)
        intent_index = {intent: index for index, intent in enumerate(intents)}
        features = np.stack([_vectorize(phrase) for phrase, _, _ in samples])
        labels = np.array([intent_index[intent] for _, intent, _ in samples])
        sample_weights = np.array([weight for _, _, weight in samples], dtype=np.float32)

        # Действия с малым числом примеров получают больший вес, чтобы их не вытеснили.
        class_totals = np.bincount(labels, weights=sample_weights, minlength=len(intents))
        sample_weights /= np.sqrt(class_totals[labels]).astype(np.float32)
        sample_weights /= sample_weights.sum()

        weights, bias = self._fit(features, labels, sample_weights, len(intents))
        known_pieces = {
            piece for phrase, _, _ in samples for piece, _ in _text_pieces(phrase)
        }
        user_phrases = {
            normalize_text(phrase): intent
            for phrase, intent in user_examples
            if intent in phrases_by_intent
        }

        # Всё заменяем только в конце, чтобы при ошибке осталась рабочая модель.
        self.intents = intents
        self._weights, self._bias = weights, bias
        self._known_pieces, self._user_phrases = known_pieces, user_phrases

    @staticmethod
    def _fit(
        features: np.ndarray,
        labels: np.ndarray,
        sample_weights: np.ndarray,
        intent_count: int,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Подбирает веса методом Adam: он сам меняет шаг для каждого веса."""
        # Последний столбец из единиц заменяет отдельный сдвиг (bias).
        inputs = np.hstack([features, np.ones((len(features), 1), dtype=np.float32)])
        targets = np.eye(intent_count, dtype=np.float32)[labels]
        parameters = np.zeros((inputs.shape[1], intent_count), dtype=np.float32)
        momentum = np.zeros_like(parameters)
        velocity = np.zeros_like(parameters)

        for step in range(1, TRAINING_STEPS + 1):
            probabilities = _softmax(inputs @ parameters)
            error = (probabilities - targets) * sample_weights[:, None]
            gradient = inputs.T @ error + WEIGHT_DECAY * parameters
            momentum = 0.9 * momentum + 0.1 * gradient
            velocity = 0.999 * velocity + 0.001 * gradient ** 2
            corrected_momentum = momentum / (1 - 0.9 ** step)
            corrected_velocity = velocity / (1 - 0.999 ** step)
            parameters -= LEARNING_RATE * corrected_momentum / (np.sqrt(corrected_velocity) + 1e-8)

        return parameters[:-1], parameters[-1]

    def save(self, path: Path, signature: str) -> None:
        """Сохраняет модель, чтобы не обучать её при каждом запуске."""
        details = json.dumps({
            "signature": signature,
            "intents": self.intents,
            "known_pieces": sorted(self._known_pieces),
            "user_phrases": self._user_phrases,
        })
        temporary_path = path.with_suffix(".tmp.npz")
        np.savez_compressed(
            temporary_path, weights=self._weights, bias=self._bias, details=np.array(details)
        )
        # Замена файла происходит целиком, поэтому сбой не оставит половину модели.
        temporary_path.replace(path)

    def load(self, path: Path, signature: str) -> bool:
        """Загружает модель. Вернёт False, если файл устарел или повреждён."""
        try:
            with np.load(path, allow_pickle=False) as stored:
                details = json.loads(str(stored["details"]))
                weights, bias = stored["weights"], stored["bias"]
            expected_shape = (FEATURE_COUNT, len(details["intents"]))
            if details["signature"] != signature or weights.shape != expected_shape:
                return False
            known_pieces = set(details["known_pieces"])
            user_phrases = dict(details["user_phrases"])
        except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile, zlib.error):
            return False

        self.intents = details["intents"]
        self._weights, self._bias = weights, bias
        self._known_pieces, self._user_phrases = known_pieces, user_phrases
        return True

    def predict(self, text: str) -> Prediction:
        """Возвращает самое вероятное действие для фразы."""
        learned_intent = self._user_phrases.get(normalize_text(text))
        if learned_intent:
            return Prediction(learned_intent, 1.0, True)

        pieces = _text_pieces(text)
        if not pieces or not self.intents:
            return Prediction("", 0.0, False)

        probabilities = _softmax((_vectorize(text) @ self._weights + self._bias)[None, :])[0]
        order = np.argsort(probabilities)[::-1]
        confidence = float(probabilities[order[0]])
        runner_up = order[1]
        if {self.intents[order[0]], self.intents[order[1]]} == INTERCHANGEABLE_INTENTS:
            confidence += float(probabilities[order[1]])
            runner_up = order[2]
        margin = confidence - float(probabilities[runner_up])
        known_share = sum(piece in self._known_pieces for piece, _ in pieces) / len(pieces)

        # Текст после «напиши» или «загугли» может быть любым. Поэтому для длинных
        # фраз хватает знакомого начала: именно в нём обычно стоит команда.
        opening = " ".join(normalize_text(text).split()[:3])
        opening_pieces = _text_pieces(opening)
        opening_share = sum(
            piece in self._known_pieces for piece, _ in opening_pieces
        ) / len(opening_pieces)

        intent = self.intents[order[0]]
        is_confident = (
            intent != "unknown"
            and fits_intent(intent, normalize_text(text))
            and confidence >= MIN_CONFIDENCE
            and margin >= MIN_MARGIN
            and max(known_share, opening_share) >= MIN_KNOWN_SHARE
        )
        return Prediction(intent, confidence, is_confident, self.intents[order[1]])


def _softmax(scores: np.ndarray) -> np.ndarray:
    """Превращает оценки в вероятности, сумма которых равна единице."""
    # Вычитаем максимум, чтобы экспонента не вышла за допустимые числа.
    exponents = np.exp(scores - scores.max(axis=1, keepdims=True))
    return exponents / exponents.sum(axis=1, keepdims=True)
