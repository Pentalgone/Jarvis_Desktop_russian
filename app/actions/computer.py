"""Все действия Джарвиса на компьютере собраны в одном месте."""

import ctypes
import io
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np
import psutil
import segno
from PIL import ImageGrab

from app.actions import (
    document_editor, file_tools, games, knowledge, media, research, scripts, study,
    system_settings, weather, web_links, web_pages,
    window_control,
)
from app.actions.files import SKIPPED_FOLDERS, FileManager, FileProblem, get_user_folders
from app.actions.office_documents import DocumentResult, OfficeDocuments
from app.actions.pictures import Picture, PictureLibrary, PictureProblem
from app.actions.slides import DEFAULT_THEME, Slide
from app.actions.program_launcher import NO_CONSOLE_WINDOW, ProgramLauncher
from app.paths import system_program

KEY_RELEASED = 0x0002
KEY_MUTE, KEY_VOLUME_DOWN, KEY_VOLUME_UP = 0xAD, 0xAE, 0xAF
KEY_NEXT, KEY_PREVIOUS, KEY_PLAY_PAUSE = 0xB0, 0xB1, 0xB3
# Одно нажатие клавиши громкости меняет её на 2 %.
VOLUME_STEP_PERCENT = 2
VOLUME_CHANGE_PRESSES = 5
SHUTDOWN_DELAY_SECONDS = 15
LOAD_MEASURE_SECONDS = 0.3
BYTES_IN_GIGABYTE = 1024 ** 3
MAX_QR_LENGTH = 1000


def _press_key(key_code: int, times: int = 1) -> None:
    for _ in range(times):
        ctypes.windll.user32.keybd_event(key_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key_code, 0, KEY_RELEASED, 0)


def _run_shutdown_command(*arguments: str) -> None:
    result = subprocess.run(
        [system_program("shutdown.exe"), *arguments], capture_output=True, stdin=subprocess.DEVNULL,
        creationflags=NO_CONSOLE_WINDOW,
    )
    if result.returncode:
        raise OSError("Windows отклонила команду")


class Computer:
    """Выполняет действия в Windows."""

    def __init__(self, documents_folder: Path) -> None:
        self._folder = documents_folder
        self._documents = OfficeDocuments(documents_folder)
        self.recorder = media.Recorder(documents_folder)
        # Озвучку создаёт модуль речи. main.py подключает его после запуска.
        self.create_speech: Callable[[str], tuple[np.ndarray, int]] | None = None
        # Открывает страницу на вкладке «Игры». main.py подключает её к окну.
        self.show_page: Callable[[str], None] = lambda name: None
        self._launcher = ProgramLauncher()
        # Что переместила последняя сортировка, чтобы её можно было отменить.
        self._sorted: list[tuple[Path, Path]] = []
        self.pictures = PictureLibrary(documents_folder / "pictures")
        self._files = FileManager([*get_user_folders(), documents_folder], documents_folder)

    def prepare(self) -> None:
        """Заранее собирает список программ, чтобы первая команда не ждала."""
        self._launcher.refresh()

    def open_folder(self) -> None:
        """Открывает папку с файлами Джарвиса."""
        self._folder.mkdir(parents=True, exist_ok=True)
        os.startfile(self._folder)

    def create_presentation(self, slides: list[Slide], theme: str = DEFAULT_THEME) -> DocumentResult:
        """Создаёт презентацию и открывает её."""
        return self._documents.create_presentation(slides, theme)

    def create_document(
        self, title: str, text: str, pictures: dict[str, tuple[Path, str]] | None = None
    ) -> DocumentResult:
        """Создаёт документ и открывает его."""
        return self._documents.create_document(title, text, pictures)

    # ---------- Видео и звук ----------

    def _find_media(self, name: str, types: set[str]) -> Path:
        """Находит видео или музыку в папке Джарвиса или по полному пути."""
        is_full_path = Path(name).is_absolute()
        # У видео свой предел по длительности, поэтому размер файла здесь не проверяется.
        path = self._files.check(name if is_full_path else str(self._folder / Path(name).name))
        if not path.is_file() or path.suffix.lower() not in types:
            raise FileProblem("нужен файл другого типа")
        return path

    def _find_video(self, name: str) -> Path:
        return self._find_media(name, media.VIDEO_TYPES)

    def _new_file(self, title: str, extension: str) -> Path:
        return self._folder / f"{file_tools.clean_name(title)}{extension}"

    def _speak(self, text: str) -> np.ndarray:
        if self.create_speech is None:
            raise media.MediaProblem("голос ещё не готов")
        return media.to_audio(*self.create_speech(text))

    def create_video(
        self, title: str, scenes: list[dict], music: str, credits: list[str]
    ) -> Path:
        """Готовит озвучку сцен и собирает из них видео."""
        prepared = [
            media.Scene(
                scene["text"], scene["picture"], scene["seconds"],
                self._speak(scene["narration"]) if scene["narration"].strip() else None,
            )
            for scene in scenes
        ]
        # Длинный список авторов не поместится на одном экране.
        for start in range(0, len(credits), 4):
            text = "Источники изображений\n" + "\n".join(credits[start:start + 4])
            prepared.append(media.Scene(text, seconds=6))
        music_path = self._find_media(music, media.AUDIO_TYPES) if music.strip() else None
        path = media.create_video(prepared, self._new_file(title, ".mp4"), music_path)
        os.startfile(path)
        return path

    def cut_video(self, file: str, start: int, end: int) -> str:
        """Сохраняет часть видео в новый файл."""
        source = self._find_video(file)
        target = self._folder / f"{source.stem} (часть).mp4"
        return f"Создан файл «{media.cut_and_join([(source, start, end)], target).name}»"

    def join_videos(self, files: list) -> str:
        """Соединяет несколько видео в новый файл."""
        if len(files) < 2 or not all(isinstance(file, str) for file in files):
            raise media.MediaProblem("нужно хотя бы два видео")
        parts = [(self._find_video(file), 0, None) for file in files]
        target = media.cut_and_join(parts, self._folder / "Соединённое видео.mp4")
        return f"Создан файл «{target.name}»"

    def extract_audio(self, file: str) -> str:
        """Сохраняет звук из видео отдельным файлом."""
        source = self._find_video(file)
        target = media.extract_audio(source, self._folder / f"{source.stem}.wav")
        return f"Создан файл «{target.name}»"

    def get_video_frame(self, file: str, second: int) -> Picture:
        """Сохраняет кадр из видео как картинку."""
        source = self._find_video(file)
        buffer = io.BytesIO()
        media.grab_frame(source, second).save(buffer, "PNG")
        return self.pictures.add(buffer.getvalue(), f"Кадр {source.stem}")

    def get_media_info(self, file: str) -> dict:
        """Возвращает сведения о видео или звуке."""
        return media.get_info(self._find_media(file, media.VIDEO_TYPES | media.AUDIO_TYPES))

    def create_voiceover(self, title: str, text: str) -> str:
        """Читает текст голосом и сохраняет запись."""
        if not 1 <= len(text.strip()) <= 5000:
            raise media.MediaProblem("текст должен быть не длиннее 5000 символов")
        path = file_tools.free_path(self._new_file(title, ".wav"))
        self._folder.mkdir(parents=True, exist_ok=True)
        media.save_wav(path, self._speak(text))
        return f"Создан файл «{path.name}»"

    def start_recording(self, what: str, seconds: int | None = None) -> str:
        """Начинает запись. Если указать seconds, она закончится сама."""
        if seconds is not None and seconds < 1:
            raise media.MediaProblem("запись должна длиться хотя бы секунду")
        if what == "screen":
            self.recorder.start_screen(seconds)
            title, limit = "экрана началась. Звук не записывается", "10 минут"
        else:
            self.recorder.start_voice(seconds)
            title, limit = "голоса началась", "30 минут"
        end = f"Предел — {limit}"
        if seconds:
            end = f"Она закончится и сохранится сама через {seconds} с, останавливать её не нужно"
        return f"Запись {title}. {end}"

    def stop_recording(self) -> str:
        """Останавливает запись и сообщает имя файла."""
        return f"Запись сохранена: «{self.recorder.stop().name}»"

    # ---------- Игры, подсказки и учёба ----------

    def open_game(self, game: str) -> str:
        """Открывает игру на вкладке «Игры»."""
        # Название попадает в адрес страницы, поэтому принимаем только известные.
        if game not in games.GAMES:
            raise ValueError("такой игры нет")
        self.show_page(game)
        return f"Игра «{games.GAMES[game]}» открыта на вкладке «Игры». Играть нужно там"

    def open_pomodoro(self) -> str:
        """Открывает таймер для учёбы на вкладке «Игры»."""
        self.show_page(games.POMODORO)
        return "Таймер открыт на вкладке «Игры». Чтобы он пошёл, нужно нажать «Начать»"

    def capture_window(self, name: str = "") -> Picture:
        """Снимает одно окно и возвращает снимок как картинку."""
        image, title = window_control.capture_window(name)
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return self.pictures.add(buffer.getvalue(), f"Снимок {title}")

    def plot_functions(self, formulas: list, start: int, end: int) -> Picture:
        """Строит графики функций и возвращает картинку."""
        buffer = io.BytesIO()
        study.plot_functions(formulas, start, end).save(buffer, "PNG")
        return self.pictures.add(buffer.getvalue(), "График")

    def convert_units(self, value: str, source: str, target: str) -> str:
        """Переводит число из одной единицы измерения в другую."""
        return study.convert_units(value, source, target)

    def create_trainer(self, title: str, items: list) -> str:
        """Создаёт страницу, на которой ответы нужно писать самому."""
        return self._open_page(title, web_pages.build_trainer(title, items))

    def create_calendar_event(self, title: str, start: datetime, minutes: int, place: str) -> str:
        """Создаёт файл события и открывает его в календаре."""
        content = study.build_event(title, start, minutes, place)
        self._folder.mkdir(parents=True, exist_ok=True)
        path = file_tools.free_path(self._new_file(title, ".ics"))
        path.write_bytes(content.encode("utf-8"))
        os.startfile(path)
        return f"Событие на {start:%d.%m.%Y %H:%M} открыто. Осталось сохранить его в календаре"

    # ---------- Изменение готовых файлов ----------

    def list_recent_files(self) -> list[Path]:
        """Последние документы Office. Их можно изменить по просьбе пользователя."""
        return document_editor.list_recent_files(self._folder)

    def list_other_recent_files(self) -> list[Path]:
        """Последние видео, звук и другие файлы, которые создал Джарвис."""
        return document_editor.list_recent_files(
            self._folder, types=document_editor.OTHER_RECENT_TYPES)

    def is_own_file(self, name: str) -> bool:
        """Отличает файлы из папки Джарвиса от остальных файлов пользователя."""
        try:
            return self._find_document(name).parent == self._folder.resolve()
        except FileProblem:
            # Файла нет. Об этом сообщит само действие, спрашивать разрешение незачем.
            return True

    def _find_document(self, name: str) -> Path:
        """Находит файл по названию в папке Джарвиса или по полному пути."""
        is_full_path = Path(name).is_absolute()
        path = self._files.check_public(name if is_full_path else str(self._folder / Path(name).name))
        if path.suffix.lower() not in document_editor.RECENT_TYPES:
            raise FileProblem("это не документ Office")
        return path

    def _find_document_of(self, name: str, file_type: str) -> Path:
        path = self._find_document(name)
        if path.suffix.lower() != file_type:
            raise FileProblem(f"нужен файл {file_type}")
        return path

    def read_presentation(self, file: str) -> list[dict]:
        """Возвращает содержание слайдов презентации."""
        path = self._find_document_of(file, document_editor.PRESENTATION)
        return document_editor.read_presentation(path)

    def edit_presentation(
        self, file: str, changes: list, theme: str, choose: document_editor.ChoosePicture
    ) -> tuple[Path, int, list[str]]:
        """Меняет презентацию. Возвращает копию, число слайдов и слайды без картинок."""
        path = self._find_document_of(file, document_editor.PRESENTATION)
        # Картинки могут скачиваться долго. Файл закрываем только перед самой заменой.
        prepared = {
            change["picture"]: choose(change["picture"])
            for change in changes if change.get("picture")
        }
        document_editor.close_in_office(path)
        try:
            return document_editor.edit_presentation(path, changes, theme, prepared.get)
        finally:
            # Даже после ошибки возвращаем файл на экран.
            os.startfile(path)

    def read_document(self, file: str) -> list[dict]:
        """Возвращает абзацы документа с номерами."""
        return document_editor.read_document(
            self._find_document_of(file, document_editor.DOCUMENT))

    def edit_document(
        self, file: str, changes: list, pictures: dict[str, tuple[Path, str]]
    ) -> Path:
        """Изменяет документ и сохраняет его прежнюю версию."""
        path = self._find_document_of(file, document_editor.DOCUMENT)
        document_editor.close_in_office(path)
        try:
            return document_editor.edit_document(path, changes, pictures)
        finally:
            os.startfile(path)

    def open_picture(self, picture: Picture) -> None:
        """Открывает картинку в программе для просмотра."""
        os.startfile(picture.path)

    def create_spreadsheet(
        self, title: str, rows: list[list], chart: str = ""
    ) -> DocumentResult:
        """Создаёт таблицу, при необходимости с диаграммой, и открывает её."""
        return self._documents.create_spreadsheet(title, rows, chart)

    # ---------- Учёба и творчество ----------

    def _open_page(self, title: str, content: str) -> str:
        return f"Открыто в браузере: {self._documents.create_page(title, content).name}"

    def create_quiz(self, title: str, questions: list) -> str:
        """Создаёт и открывает тест, который сам проверяет ответы."""
        return self._open_page(title, web_pages.build_quiz(title, questions))

    def create_flashcards(self, title: str, cards: list) -> str:
        """Создаёт и открывает карточки для запоминания."""
        return self._open_page(title, web_pages.build_flashcards(title, cards))

    def create_web_page(self, title: str, html: str) -> str:
        """Создаёт страницу из готового HTML и открывает её."""
        return self._open_page(title, web_pages.protect_page(html))

    def create_qr(self, text: str) -> Picture:
        """Создаёт картинку с QR-кодом."""
        if not 1 <= len(text) <= MAX_QR_LENGTH:
            raise PictureProblem(f"в QR-код помещается от 1 до {MAX_QR_LENGTH} символов")
        buffer = io.BytesIO()
        segno.make(text, error="m", micro=False).save(buffer, kind="png", scale=10, border=4)
        return self.pictures.add(buffer.getvalue(), "QR-код")

    def add_picture_file(self, path: str) -> Picture:
        """Добавляет картинку с компьютера, чтобы с ней можно было работать."""
        source = self._files.check_public(path)
        return self.pictures.add(source.read_bytes(), source.stem)

    def run_script(self, purpose: str, code: str) -> str:
        """Запускает скрипт, код которого пользователь уже увидел и подтвердил."""
        return scripts.run_script(code, self._folder / "scripts")

    # ---------- Файлы ----------

    def find_files(self, query: str) -> list[str]:
        """Ищет файлы и папки по названию."""
        return [str(path) for path in self._files.find(query)]

    def open_file(self, path: str) -> str:
        """Открывает файл или папку."""
        return f"Открыто: {self._files.open(path)}"

    def read_file(self, path: str) -> str:
        """Возвращает текст файла."""
        return self._files.read(path)

    def create_text_file(self, name: str, text: str) -> str:
        """Создаёт текстовый файл в папке Джарвиса."""
        # Полный путь раскрыл бы ИИ имя пользователя Windows.
        return f"Создан файл {self._files.create_text(name, text).name}"

    def create_folder(self, parent: str, name: str) -> str:
        """Создаёт папку внутри указанной."""
        return f"Создана папка {self._files.create_folder(parent, name)}"

    def copy_file(self, path: str, folder: str) -> str:
        """Копирует файл в указанную папку."""
        return f"Скопировано: {self._files.copy(path, folder)}"

    def move_file(self, path: str, folder: str) -> str:
        """Перемещает файл или папку."""
        return f"Перемещено: {self._files.move(path, folder)}"

    def rename_file(self, path: str, new_name: str) -> str:
        """Переименовывает файл или папку."""
        return f"Новое название: {self._files.rename(path, new_name)}"

    def delete_file(self, path: str) -> str:
        """Перемещает файл или папку в корзину."""
        return f"В корзине: {self._files.recycle(path)}"

    def create_archive(self, paths: list, name: str) -> str:
        """Собирает файлы и папки в ZIP-архив."""
        if not paths or not all(isinstance(path, str) for path in paths):
            raise FileProblem("нужен список полных путей")
        sources = [self._files.check(path) for path in paths]
        # Из названия берём только последнюю часть, чтобы оно не увело в другую папку.
        stem = Path(name.replace(":", " ").strip()).stem or "Архив"
        target = file_tools.create_archive(sources, self._folder / f"{stem}.zip")
        return f"Создан архив {target}"

    def extract_archive(self, path: str) -> str:
        """Распаковывает архив в новую папку."""
        target = file_tools.extract_archive(self._files.check(path), self._folder)
        return f"Распаковано в папку {target}"

    def convert_file(self, path: str, new_format: str) -> str:
        """Создаёт копию файла в другом формате."""
        source = self._files.check(path)
        return f"Создан файл {file_tools.convert_file(source, new_format, self._folder)}"

    def merge_pdfs(self, paths: list, name: str) -> str:
        """Объединяет файлы PDF в новый файл."""
        if not all(isinstance(path, str) for path in paths):
            raise FileProblem("нужен список полных путей")
        sources = [self._files.check_public(path) for path in paths]
        return f"Создан файл «{file_tools.merge_pdfs(sources, self._new_file(name, '.pdf')).name}»"

    def extract_pdf_pages(self, path: str, pages: str) -> str:
        """Сохраняет выбранные страницы PDF в новый файл."""
        source = self._files.check_public(path)
        target = self._folder / f"{source.stem} (страницы).pdf"
        return f"Создан файл «{file_tools.extract_pdf_pages(source, pages, target).name}»"

    def find_duplicates(self, path: str) -> list[list[str]]:
        """Находит в папке файлы с одинаковым содержимым."""
        folder = self._files.check(path)
        if not folder.is_dir():
            raise FileProblem("это не папка")
        groups = file_tools.find_duplicates(folder, SKIPPED_FOLDERS)
        return [[str(item) for item in group] for group in groups]

    def describe_sorting(self, path: str) -> str:
        """Заранее показывает, сколько файлов попадёт в каждую папку."""
        counts: dict[str, int] = {}
        folder = self._files.check(path)
        for _, target in file_tools.plan_sorting(folder):
            counts[target.parent.name] = counts.get(target.parent.name, 0) + 1
        items = ", ".join(f"{name}: {count}" for name, count in counts.items())
        return f"Папка «{folder.name}». {items or 'Подходящих файлов нет'}."

    def sort_folder(self, path: str) -> str:
        """Раскладывает файлы по типам и запоминает, откуда они взяты."""
        folder = self._files.check(path)
        if not folder.is_dir():
            raise FileProblem("это не папка")
        moves = file_tools.plan_sorting(folder)
        self._sorted = file_tools.move_files(moves)
        skipped = len(moves) - len(self._sorted)
        return f"Перемещено файлов: {len(self._sorted)}, осталось на месте: {skipped}"

    def undo_sorting(self) -> str:
        """Возвращает файлы на места после последней сортировки."""
        if not self._sorted:
            raise FileProblem("отменять нечего")
        total, restored = len(self._sorted), file_tools.undo_moves(self._sorted)
        self._sorted = []
        return f"Возвращено файлов: {restored} из {total}"

    # ---------- Окна и буфер обмена ----------

    def list_windows(self) -> list[str]:
        """Возвращает заголовки открытых окон."""
        return window_control.list_windows()

    def control_window(self, name: str, action: str) -> str:
        """Меняет положение окна или переключается на него."""
        return f"Готово: {window_control.control_window(name, action)}"

    def show_desktop(self) -> str:
        """Показывает рабочий стол."""
        window_control.show_desktop()
        return "Готово"

    def type_text(self, window: str, text: str) -> str:
        """Вставляет текст в указанное окно."""
        return f"Текст вставлен в окно «{window_control.type_text(window, text)}»"

    def copy_text(self, text: str) -> str:
        """Копирует текст в буфер обмена."""
        window_control.copy_text(text)
        return "Текст скопирован"

    def read_clipboard(self) -> str:
        """Возвращает текст из буфера обмена."""
        return window_control.read_clipboard()

    def set_theme(self, is_dark: bool) -> str:
        """Включает тёмную или светлую тему Windows."""
        window_control.set_dark_theme(is_dark)
        return "Тема изменена"

    # ---------- Информация и сайты ----------

    def search_wikipedia(self, query: str) -> list[dict]:
        """Ищет статьи в Википедии."""
        return [
            {"title": page.get("title"), "text": page.get("extract", "")[:1500]}
            for page in knowledge.search_wikipedia(query)
        ]

    def research(self, query: str, language: str = "ru") -> list[dict]:
        """Собирает сведения по теме и ссылки на источники."""
        return research.research(query, language)

    def get_news(self, topic: str = "") -> list[dict]:
        """Возвращает свежие новости, при необходимости по теме."""
        return research.get_news(topic)

    def get_currency(self, code: str = "") -> str:
        """Возвращает официальный курс Банка России."""
        return research.get_currency(code)

    def get_forecast(self, city: str, days: int = 3) -> str:
        """Возвращает прогноз погоды на несколько дней."""
        return weather.get_forecast(city, days)

    def find_short_answer(self, question: str) -> str | None:
        """Ищет короткий ответ на вопрос без ИИ."""
        return knowledge.find_short_answer(question)

    def read_web_page(self, url: str) -> str:
        """Возвращает текст веб-страницы."""
        return knowledge.read_page(url)

    def play_video(self, query: str) -> str:
        """Открывает поиск видео на YouTube."""
        web_links.search_video(query)
        return "Результаты открыты на YouTube. Видео выберет пользователь"

    # ---------- Программы и система ----------

    def open_program(self, name: str) -> str | None:
        """Открывает программу и возвращает её название. None — программы нет."""
        return self._launcher.open(name)

    def close_program(self, name: str) -> int:
        """Просит окна программы закрыться и возвращает их число."""
        return self._launcher.close(name)

    def open_website(self, address: str) -> bool:
        """Открывает сайт. False — адрес непонятен."""
        url = web_links.resolve_address(address)
        if url:
            web_links.open_address(url)
        return url is not None

    def search_web(self, query: str) -> None:
        """Открывает поиск в браузере."""
        web_links.search(query)

    def get_weather(self, city: str) -> str:
        """Возвращает текущую погоду в городе."""
        return weather.get_weather(city)

    def set_brightness(self, level: int) -> str:
        """Меняет яркость встроенного экрана."""
        system_settings.set_brightness(level)
        return "Яркость изменена"

    def open_settings(self, page: str) -> str:
        """Открывает раздел настроек Windows."""
        system_settings.open_settings(page)
        return "Настройки открыты"

    def list_heavy_programs(self) -> list[str]:
        """Возвращает программы, которые занимают больше всего памяти."""
        return system_settings.list_heavy_programs()

    def change_volume(self, direction: int) -> None:
        """Делает звук громче или тише на несколько шагов."""
        _press_key(KEY_VOLUME_UP if direction > 0 else KEY_VOLUME_DOWN, VOLUME_CHANGE_PRESSES)

    def set_volume(self, level: int) -> None:
        """Устанавливает громкость в процентах."""
        # Сначала убавляем до нуля, потому что текущая громкость неизвестна.
        _press_key(KEY_VOLUME_DOWN, 100 // VOLUME_STEP_PERCENT)
        _press_key(KEY_VOLUME_UP, round(level / VOLUME_STEP_PERCENT))

    def toggle_mute(self) -> None:
        """Выключает звук или включает его снова."""
        _press_key(KEY_MUTE)

    def play_pause(self) -> None:
        """Включает воспроизведение или ставит его на паузу."""
        _press_key(KEY_PLAY_PAUSE)

    def next_track(self) -> None:
        """Включает следующую запись."""
        _press_key(KEY_NEXT)

    def previous_track(self) -> None:
        """Включает предыдущую запись."""
        _press_key(KEY_PREVIOUS)

    def get_status(self) -> str:
        """Описывает загрузку процессора, память, место на диске и заряд, если есть батарея."""
        memory = psutil.virtual_memory()
        free_disk = psutil.disk_usage("C:\\").free / BYTES_IN_GIGABYTE
        parts = [
            f"процессор загружен на {psutil.cpu_percent(interval=0.3):.0f}%",
            f"память занята на {memory.percent:.0f}%",
            f"на диске C свободно {free_disk:.0f} ГБ",
        ]
        battery = psutil.sensors_battery()
        if battery:
            parts.append(f"заряд {battery.percent:.0f}%")
        return ", ".join(parts)

    def get_load(self) -> dict[str, int]:
        """Возвращает загрузку процессора, памяти и диска в процентах."""
        return {
            # Каждый запрос приходит из нового потока, поэтому нужен короткий замер.
            "processor": round(psutil.cpu_percent(interval=LOAD_MEASURE_SECONDS)),
            "memory": round(psutil.virtual_memory().percent),
            "disk": round(psutil.disk_usage("C:\\").percent),
        }

    def take_screenshot(self) -> Path:
        """Сохраняет снимок всех экранов."""
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"Снимок {datetime.now():%Y-%m-%d %H-%M-%S}.png"
        ImageGrab.grab(all_screens=True).save(path)
        return path

    def lock(self) -> None:
        """Блокирует компьютер."""
        if not ctypes.windll.user32.LockWorkStation():
            raise OSError("Windows отклонила команду")

    def shutdown(self) -> None:
        """Назначает выключение. До него остаётся время на отмену."""
        _run_shutdown_command("/s", "/t", str(SHUTDOWN_DELAY_SECONDS))

    def restart(self) -> None:
        """Назначает перезагрузку. До неё остаётся время на отмену."""
        _run_shutdown_command("/r", "/t", str(SHUTDOWN_DELAY_SECONDS))

    def cancel_shutdown(self) -> bool:
        """Возвращает True, если выключение было назначено и теперь отменено."""
        try:
            _run_shutdown_command("/a")
            return True
        except OSError:
            return False
