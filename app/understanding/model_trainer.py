"""Загрузка готовой модели и обучение на новых фразах пользователя."""

import hashlib
import json
import logging
import threading
from pathlib import Path

from app.memory.memory_store import MemoryStore
from app.understanding.intent_model import IntentModel
from app.understanding.training_phrases import TRAINING_PHRASES

logger = logging.getLogger(__name__)

# Число нужно увеличить, если изменится устройство самой модели.
MODEL_VERSION = 1


class ModelTrainer:
    """Обучает модель заново, только если примеры изменились."""

    def __init__(
        self,
        memory: MemoryStore,
        model_path: Path,
        phrases: dict[str, list[str]] | None = None,
    ) -> None:
        self._memory = memory
        self._model_path = model_path
        self._phrases = phrases or TRAINING_PHRASES
        self._lock = threading.Lock()

    def load_or_train(self) -> IntentModel:
        """Возвращает модель, которая знает все текущие примеры."""
        # Блокировка нужна, чтобы два обучения не записали файл одновременно.
        with self._lock:
            examples = self._memory.list_examples()
            source = json.dumps([MODEL_VERSION, self._phrases, examples], ensure_ascii=False)
            # По этой подписи видно, на каких примерах обучали сохранённую модель.
            signature = hashlib.sha256(source.encode("utf-8")).hexdigest()

            model = IntentModel()
            if model.load(self._model_path, signature):
                return model
            model.train(self._phrases, examples)
            try:
                model.save(self._model_path, signature)
            except OSError:
                # Модель уже работает. Просто при следующем запуске обучим её снова.
                logger.exception("Не получилось сохранить модель")
            return model
