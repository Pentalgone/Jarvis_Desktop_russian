"""Запуск Джарвиса: python main.py"""

import hashlib
import json
import logging
import os
import sys
import threading
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import webview
import win32api
import win32con
import win32event
import win32gui
import winerror

from app import paths
from app.actions.computer import Computer
from app.actions.media import MediaProblem
from app.assistant import Assistant
from app.brain.cloud_brain import CloudBrain
from app.game_store import GameStore
from app.memory.memory_store import MemoryStore
from app.settings import SettingsStore
from app.shortcuts import ensure_shortcuts, find_launch
from app.shared_key import load_fish_keys, load_fish_voice, load_shared_key
from app.understanding.text_tools import set_wake_word
from app.understanding.model_trainer import ModelTrainer
from app.voice.clone_voice import CloneVoice, clone_folder
from app.voice.fish_hearing import FishHearing
from app.voice.fish_voice import FishVoice
from app.voice.listener import Listener
from app.voice.model_files import copy_to_latin_path
from app.voice.phrases import PhraseLibrary
from app.voice.speaker import Speaker
from app.window_api import WindowApi
from app.window_frame import WindowFrame

logger = logging.getLogger(__name__)

WINDOW_TITLE = "Джарвис"
WINDOW_SIZE = (1240, 780)
MIN_WINDOW_SIZE = (360, 560)
BACKGROUND_COLOR = "#08131D"
REMINDER_CHECK_SECONDS = 1
CLOSE_WAIT_SECONDS = 3
SPEECH_MODEL = Path("voice_models/vosk_ru")


def set_up_logging(folder: Path) -> None:
    """Записывает ошибки в файл. Сообщения пользователя туда не попадают."""
    handler = RotatingFileHandler(
        folder / "errors.log", maxBytes=500_000, backupCount=1, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.WARNING, handlers=[handler],
        format="%(asctime)s %(name)s %(levelname)s: %(message)s",
    )


def show_running_window() -> None:
    """Показывает уже открытое окно Джарвиса поверх остальных."""
    window = win32gui.FindWindow(None, WINDOW_TITLE)
    if window:
        win32gui.ShowWindow(window, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(window)


def find_espeak_folder() -> Path:
    """Возвращает папку с данными espeak, которые нужны голосам Piper."""
    import piper

    return Path(piper.__file__).parent / "espeak-ng-data"


class Application:
    """Создаёт все части приложения и управляет его запуском."""

    def __init__(self, data_folder: Path) -> None:
        self._window: webview.Window | None = None
        self._is_page_ready = threading.Event()
        self._is_closing = threading.Event()
        self._brain: CloudBrain | None = None
        self._brain_providers: list = []

        app_folder = paths.app_folder()
        self._memory = MemoryStore(data_folder / "memory.db")
        bundled_phrases = app_folder / "voice_phrases"
        self._settings = SettingsStore(
            data_folder, load_shared_key(), has_recordings=any(bundled_phrases.glob("*.wav")),
            fish_keys=tuple(load_fish_keys()), fish_voice=load_fish_voice(),
        )
        # Помощник откликается на слово, которое выбрал пользователь.
        set_wake_word(self._settings.get("wake_word"))
        self._computer = Computer(paths.documents_folder())
        trainer = ModelTrainer(self._memory, data_folder / "intent_model.npz")

        self._speaker = Speaker(
            app_folder,
            lambda: (self._settings.get("voice"), self._settings.get("voice_speed")),
            lambda: self._settings.get("other_voice"),
            PhraseLibrary(data_folder / "voice_phrases", bundled_phrases),
            lambda: copy_to_latin_path(find_espeak_folder(), paths.latin_model_folders()),
            on_start=lambda levels: self._emit("speech_start", levels=levels),
            on_end=lambda: self._emit("speech_end"),
            fish=FishVoice(self._settings.get_fish_options),
            get_fish_voice=self._settings.fish_voice_for,
            clone=CloneVoice(clone_folder(), app_folder / "app/voice/clone_worker.py"),
        )
        self._computer.create_speech = self._speaker.create_speech
        self._computer.show_page = self._show_page
        self._computer.recorder.on_change = lambda kind: self._emit("recording", kind=kind)
        self._listener = Listener(
            lambda: copy_to_latin_path(app_folder / SPEECH_MODEL, paths.latin_model_folders()),
            is_speaking=lambda: self._speaker.is_speaking,
            on_command=self._run_voice_command,
            on_partial=lambda text, waiting: self._emit("hearing", text=text, waiting=waiting),
            on_level=lambda level: self._emit("microphone_level", level=level),
            on_error=self._report_microphone_error,
            on_interrupt=self._interrupt_speech,
            refine=FishHearing(
                lambda: self._settings.get_fish_options()[0],
                lambda: self._settings.get("cloud_hearing"),
            ).refine,
        )
        assistant = Assistant(
            self._memory, trainer.load_or_train(), self._computer, self._get_brain,
            on_example_learned=lambda: self.api._retrain_in_background(),
            on_accepted=lambda: self.api._acknowledge(),
            get_permissions=lambda: self._settings.get("permissions"),
        )
        self.api = WindowApi(
            assistant, self._memory, self._settings, trainer,
            self._speaker, self._listener, self._computer, self._emit, self._choose_key_file,
            GameStore(data_folder),
        )

    def _get_brain(self) -> CloudBrain | None:
        if not self._settings.get("brain_enabled"):
            return None
        providers = self._settings.list_providers()
        if providers != self._brain_providers:
            # Пока ключи и сервис прежние, оставляем тот же объект:
            # он помнит найденную бесплатную модель.
            self._brain = CloudBrain(providers) if providers else None
            self._brain_providers = providers
        return self._brain

    def _emit(self, kind: str, /, **data: Any) -> None:
        """Отправляет событие на страницу."""
        if not self._window or not self._is_page_ready.is_set():
            return
        # json.dumps экранирует кавычки, и текст не может превратиться в код.
        event = json.dumps({"type": kind, **data})
        try:
            self._window.run_js(f"window.receiveEvent && window.receiveEvent({event})")
        except Exception:
            # Окно могло закрыться как раз во время отправки события.
            logger.debug("Событие %s не доставлено", kind)

    def _show_page(self, name: str) -> None:
        self._emit("open_page", name=name)

    def _choose_key_file(self) -> Path | None:
        """Показывает окно, в котором пользователь сам выбирает файл с ключом."""
        selected = self._window.create_file_dialog(
            webview.FileDialog.OPEN, directory=str(paths.app_folder().parent),
            file_types=("Текстовые файлы (*.txt)",),
        )
        return Path(selected[0]) if selected else None

    def _run_voice_command(self, phrase: str) -> None:
        # Отдельный поток нужен, чтобы долгое действие не остановило микрофон.
        threading.Thread(
            target=self.api.handle_voice_command, args=(phrase,), name="voice_command", daemon=True
        ).start()

    def _interrupt_speech(self) -> None:
        """Человек сказал «Джарвис», пока тот говорил: замолкаем и слушаем."""
        self._speaker.stop()
        self._emit("hearing", text="", waiting=True)

    def _report_microphone_error(self, message: str) -> None:
        self._settings.update({"microphone_enabled": False})
        self._emit("microphone_error", text=message)

    def _watch_reminders(self) -> None:
        self._is_page_ready.wait()
        # wait() делает паузу, но сразу завершает её, когда приложение закрывается.
        while not self._is_closing.wait(REMINDER_CHECK_SECONDS):
            try:
                self.api.check_reminders(datetime.now())
            except Exception:
                logger.exception("Не получилось проверить напоминания")

    def _prepare_computer(self) -> None:
        try:
            self._computer.prepare()
        except Exception:
            logger.exception("Не получилось получить список программ")

    def _on_page_loaded(self) -> None:
        if self._is_page_ready.is_set():
            return
        self._is_page_ready.set()
        if self._settings.get("microphone_enabled"):
            self._listener.start()

    def _finish_recording(self) -> None:
        """Сохраняет запись, если окно закрыли раньше, чем её остановили."""
        if self._computer.recorder.is_active:
            try:
                self._computer.recorder.stop()
            except MediaProblem:
                logger.warning("Запись не сохранилась при закрытии")

    def run(self) -> None:
        """Открывает окно и ждёт его закрытия, затем сохраняет всё начатое."""
        self._window = webview.create_window(
            WINDOW_TITLE, str(paths.app_folder() / "user_interface" / "index.html"),
            js_api=self.api, width=WINDOW_SIZE[0], height=WINDOW_SIZE[1],
            min_size=MIN_WINDOW_SIZE, background_color=BACKGROUND_COLOR, text_select=True,
            # Рамку и кнопки окна рисует страница в стиле Джарвиса.
            frameless=True, easy_drag=False, shadow=True,
        )
        self.api.frame = WindowFrame(lambda: self._window)
        self._window.events.shown += self.api.frame.round_corners
        self._window.events.loaded += self._on_page_loaded
        reminders = threading.Thread(target=self._watch_reminders, name="reminders", daemon=True)
        reminders.start()
        threading.Thread(target=self._prepare_computer, name="programs", daemon=True).start()

        debug_port = os.environ.get("JARVIS_DEBUG_PORT")
        if debug_port:
            # Нужен только для автоматических проверок окна во время разработки.
            webview.settings["REMOTE_DEBUGGING_PORT"] = int(debug_port)
        # Без этого заставка осталась бы без звука: обычно звук включается только
        # после первого щелчка. Открываем мы только свои страницы.
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
            "--autoplay-policy=no-user-gesture-required")
        webview.start()

        self._listener.stop()
        self._speaker.stop()
        self._finish_recording()
        # Сначала ждём проверку напоминаний: после закрытия памяти она вызвала бы ошибку.
        self._is_closing.set()
        self._is_page_ready.set()
        reminders.join(timeout=CLOSE_WAIT_SECONDS)
        self._memory.close()


def main() -> None:
    """Запускает одну копию Джарвиса. Если она уже есть, показывает её окно."""
    data_folder = paths.data_folder()
    set_up_logging(data_folder)

    # Вторая копия одновременно слушала бы микрофон и повторяла напоминания.
    # Поэтому вместо неё показываем окно, которое уже открыто.
    folder_hash = hashlib.sha256(str(data_folder).encode()).hexdigest()[:16]
    instance_lock = win32event.CreateMutex(None, False, f"Jarvis-{folder_hash}")
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        show_running_window()
        return

    if not os.environ.get("JARVIS_DATA_DIR"):
        # Ярлыки на рабочем столе и в «Пуске». Проверки с временной папкой их не создают.
        threading.Thread(
            target=lambda: ensure_shortcuts(data_folder, find_launch(paths.app_folder())),
            name="shortcuts", daemon=True,
        ).start()
    try:
        Application(data_folder).run()
    except Exception:
        logger.exception("Джарвис не запустился")
        win32api.MessageBox(
            0, f"Джарвис не запустился. Подробности в файле:\n{data_folder / 'errors.log'}",
            WINDOW_TITLE, win32con.MB_ICONERROR,
        )
        sys.exit(1)
    finally:
        win32api.CloseHandle(instance_lock)


if __name__ == "__main__":
    main()
