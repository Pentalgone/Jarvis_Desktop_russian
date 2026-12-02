"""Функции, которые окно вызывает из JavaScript.

Библиотека pywebview открывает странице все методы без подчёркивания
в начале имени. Поэтому внутренние поля и методы здесь начинаются с него.
"""

import base64
import logging
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app.about import AUTHOR_URL
from app.actions import games
from app.actions.media import MediaProblem
from app.actions.pictures import MAX_PICTURE_BYTES, Picture, PictureProblem
from app.assistant import Assistant
from app.assistant_reply import Reply
from app.assistant_rules import MAX_ATTACHED_PICTURES
from app.brain.cloud_brain import BrainError, CloudBrain
from app.game_store import GameStore
from app.memory.city_names import to_nominative
from app.memory.fact_finder import find_facts
from app.memory.memory_store import REPEAT_TITLES, MemoryStore
from app.problems import explain_problem
from app.settings import SettingsStore, extract_api_key
from app.understanding.model_trainer import ModelTrainer
from app.understanding.text_tools import remove_wake_word, set_wake_word
from app.voice.fish_voice import FishError, FishVoice, find_voice_id
from app.voice.voices import CLONE_VOICE, FISH_VOICE, RECORDINGS_VOICE, VOICES

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 2000
MAX_ITEM_LENGTH = 300
MAX_KEY_FILE_BYTES = 10_000
FISH_CHECK_PHRASE = "Проверка голоса."
VOICE_PREVIEW = "Добрый вечер, сэр. Все системы готовы к работе."


def _reply_to_dict(reply: Reply, pictures: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "pictures": pictures,
        "details": reply.details,
        "text": reply.text,
        "needsConfirmation": reply.needs_confirmation,
        "suggestions": reply.suggestions,
        "needsAiSetup": reply.needs_ai_setup,
    }


def _find_item_problem(text: Any) -> str:
    # Пустая строка означает, что запись можно сохранить.
    if not isinstance(text, str) or not text.strip():
        return "Сначала напишите текст."
    if len(text) > MAX_ITEM_LENGTH:
        return f"Запись длиннее {MAX_ITEM_LENGTH} символов. Сократите её."
    return ""


class WindowApi:
    """Связывает окно, голос, память и логику Джарвиса."""

    def __init__(
        self,
        assistant: Assistant,
        memory: MemoryStore,
        settings: SettingsStore,
        trainer: ModelTrainer,
        speaker: Any,
        listener: Any,
        computer: Any,
        emit: Callable[..., None],
        choose_file: Callable[[], Path | None] = lambda: None,
        game_store: GameStore | None = None,
    ) -> None:
        self._assistant = assistant
        self._memory = memory
        self._settings = settings
        self._trainer = trainer
        self._speaker = speaker
        self._listener = listener
        self._computer = computer
        self._emit = emit
        # Своя рамка окна. Её задаёт main.py, когда окно уже создано.
        self.frame: Any = None
        self._choose_file = choose_file
        self._game_store = game_store
        # Команда с клавиатуры и голосом идут в разных потоках, и у каждой своё «Есть».
        self._accepted = threading.local()
        # Открытый чат. Новый создаётся с первым сообщением, а после перезапуска
        # продолжается последний.
        self._chat_lock = threading.Lock()
        self._chat_id = memory.latest_chat_id() if memory is not None else None
        if self._chat_id is not None:
            self._restore_conversation(self._chat_id)

    # ---------- Разговор ----------

    def get_greeting(self) -> dict[str, Any]:
        """Возвращает приветствие для окна и произносит его."""
        reply = self._assistant.greeting()
        self._speak(reply)
        return self._describe_reply(reply)

    def send_message(self, text: Any, picture_ids: Any = None) -> dict[str, Any]:
        """Отвечает на сообщение, набранное в окне, и на картинки к нему."""
        picture_ids = picture_ids or []
        if not isinstance(picture_ids, list) or len(picture_ids) > MAX_ATTACHED_PICTURES:
            return {"error": f"К сообщению можно добавить до {MAX_ATTACHED_PICTURES} картинок."}
        if not isinstance(text, str) or not (text.strip() or picture_ids):
            return {"error": "Введите команду или вопрос."}
        if len(text) > MAX_MESSAGE_LENGTH:
            return {"error": f"Сообщение длиннее {MAX_MESSAGE_LENGTH} символов. Сократите его."}
        try:
            attached = [self._computer.pictures.get(str(name)) for name in picture_ids]
        except PictureProblem:
            return {"error": "Картинка не найдена. Прикрепите её ещё раз."}
        self._speaker.stop()
        reply = self._assistant.handle(text, attached) if attached else self._assistant.handle(text)
        self._speak(reply)
        described = self._describe_reply(reply)
        self._save_exchange(text, [picture.id for picture in attached], described)
        return described

    def attach_picture(self, name: Any, content: Any) -> dict[str, Any]:
        """Проверяет и сохраняет картинку, которую добавили в окне."""
        if not isinstance(name, str) or not isinstance(content, str):
            return {"error": "Окно передало картинку не полностью. Добавьте её ещё раз."}
        # В Base64 каждые три байта занимают четыре символа.
        if len(content) > MAX_PICTURE_BYTES * 4 // 3 + 4:
            return {"error": "Картинка больше 15 МБ."}
        try:
            data = base64.b64decode(content, validate=True)
            picture = self._computer.pictures.add(data, Path(name).stem or "Картинка")
            return self._describe_picture(picture)
        except ValueError:
            # Сюда относятся и ошибки Base64, и русские буквы внутри него.
            return {"error": "Окно передало картинку с ошибкой. Добавьте её ещё раз."}
        except PictureProblem as error:
            return {"error": f"Картинка не добавлена: {error}."}
        except OSError as error:
            logger.exception("Картинка не сохранена")
            return {"error": f"Картинка не сохранена: {explain_problem(error)}."}

    def open_picture(self, picture_id: Any) -> dict[str, Any] | None:
        """Открывает картинку из разговора."""
        try:
            self._computer.open_picture(self._computer.pictures.get(str(picture_id)))
        except PictureProblem as error:
            return {"error": f"Картинка не открылась: {error}."}
        except OSError as error:
            return {"error": f"Картинка не открылась: {explain_problem(error)}."}
        return None

    def _describe_picture(self, picture: Picture) -> dict[str, str]:
        preview = base64.b64encode(self._computer.pictures.preview(picture)).decode("ascii")
        return {
            "id": picture.id, "title": picture.title, "credit": picture.credit,
            "image": f"data:image/jpeg;base64,{preview}",
        }

    def _describe_reply(self, reply: Reply) -> dict[str, Any]:
        pictures = []
        for picture in reply.pictures:
            try:
                pictures.append(self._describe_picture(picture))
            except (PictureProblem, OSError):
                # Файл могли удалить сразу после создания. Текст ответа всё равно нужен.
                logger.warning("Картинка %s не показана", picture.id)
        return _reply_to_dict(reply, pictures)

    # ---------- Чаты ----------

    def _restore_conversation(self, chat_id: int) -> None:
        messages = self._memory.get_chat_messages(chat_id)
        self._assistant.load_conversation([(item["author"], item["text"]) for item in messages])

    def _save_exchange(self, question: str, picture_ids: list[str], reply: dict[str, Any]) -> None:
        """Сохраняет вопрос и ответ в открытый чат, чтобы они остались после перезапуска."""
        if self._memory is None:
            return
        now = datetime.now()
        try:
            with self._chat_lock:
                if self._chat_id is None or not self._memory.has_chat(self._chat_id):
                    self._chat_id = self._memory.create_chat(now)
                self._memory.add_chat_message(
                    self._chat_id, "user", question, {"pictures": picture_ids}, now)
                self._memory.add_chat_message(self._chat_id, "assistant", reply.get("text", ""), {
                    "pictures": [picture["id"] for picture in reply.get("pictures", [])],
                    "suggestions": reply.get("suggestions") or [],
                    "details": reply.get("details") or "",
                    "needsConfirmation": bool(reply.get("needsConfirmation")),
                }, now)
        except Exception as error:
            # Разговор не должен прерываться, даже если записать его не удалось.
            logger.error("Сообщение не сохранено в чат: %s", type(error).__name__)

    def _describe_stored_message(self, message: dict[str, Any]) -> dict[str, Any]:
        pictures = []
        for picture_id in message["extra"].get("pictures") or []:
            try:
                pictures.append(self._describe_picture(self._computer.pictures.get(str(picture_id))))
            except (PictureProblem, OSError):
                # Картинку могли удалить. Тогда показываем только текст.
                continue
        return {
            "author": message["author"], "text": message["text"], "time": message["time"],
            "pictures": pictures, "suggestions": message["extra"].get("suggestions") or [],
            "details": message["extra"].get("details") or "",
            "needsConfirmation": bool(message["extra"].get("needsConfirmation")),
        }

    def get_chats(self) -> dict[str, Any]:
        """Возвращает список сохранённых чатов и номер открытого."""
        return {"current": self._chat_id, "chats": self._memory.list_chats()}

    def open_chat(self, chat_id: Any) -> dict[str, Any]:
        """Открывает сохранённый чат и продолжает разговор с того места."""
        if not isinstance(chat_id, int) or not self._memory.has_chat(chat_id):
            return {"error": "Такого чата нет. Возможно, его удалили."}
        with self._chat_lock:
            self._chat_id = chat_id
        self._restore_conversation(chat_id)
        stored = self._memory.get_chat_messages(chat_id)
        messages = [self._describe_stored_message(item) for item in stored]
        return {"id": chat_id, "messages": messages}

    def new_chat(self) -> dict[str, Any]:
        """Начинает новый чат. Он сохранится, когда появится первое сообщение."""
        with self._chat_lock:
            self._chat_id = None
        self._assistant.forget_conversation()
        return {"id": None}

    def rename_chat(self, chat_id: Any, title: Any) -> dict[str, Any]:
        """Меняет название чата."""
        if not isinstance(chat_id, int) or not isinstance(title, str) or not title.strip():
            return {"error": "Напишите название чата."}
        self._memory.rename_chat(chat_id, title)
        return self.get_chats()

    def delete_chat(self, chat_id: Any) -> dict[str, Any]:
        """Удаляет чат. Если он был открыт, начинается новый."""
        if not isinstance(chat_id, int):
            return {"error": "Такого чата нет."}
        self._memory.delete_chat(chat_id)
        if chat_id == self._chat_id:
            self.new_chat()
        return self.get_chats()

    def preview_voice(self, voice_id: Any) -> None:
        """Произносит пример этим голосом, даже если озвучка ответов выключена."""
        if voice_id in (RECORDINGS_VOICE, CLONE_VOICE, FISH_VOICE, *VOICES):
            self._speaker.preview(VOICE_PREVIEW, voice_id)

    def get_load(self) -> dict[str, int]:
        """Возвращает загрузку компьютера для приборов вокруг сферы."""
        return self._computer.get_load()

    def speak_text(self, text: Any) -> None:
        """Озвучивает ответ ещё раз по кнопке у сообщения."""
        if isinstance(text, str) and text.strip():
            self._speaker.say(text[:MAX_MESSAGE_LENGTH])

    def stop_speaking(self) -> None:
        """Останавливает речь по кнопке в окне."""
        self._speaker.stop()

    def cancel_task(self) -> None:
        """Останавливает долгую задачу после текущего действия."""
        self._assistant.cancel_task()

    def handle_voice_command(self, phrase: str) -> None:
        """Выполняет команду с микрофона и показывает её в окне."""
        _, question = remove_wake_word(phrase)
        self._emit("thinking", question=question)
        reply = self._assistant.handle(phrase, by_voice=True)
        described = self._describe_reply(reply)
        self._save_exchange(question or phrase, [], described)
        self._emit("voice_message", question=question, reply=described)
        self._speak(reply)

    def _acknowledge(self) -> None:
        """Сразу подтверждает команду. Ответ прозвучит после этой фразы."""
        if self._settings.get("voice_enabled"):
            self._accepted.value = True
            self._speaker.acknowledge()

    def _speak(self, reply: Reply) -> None:
        was_accepted = getattr(self._accepted, "value", False)
        self._accepted.value = False
        if self._settings.get("voice_enabled") and not reply.is_silent:
            say = self._speaker.say_next if was_accepted else self._speaker.say
            say(reply.text, reply.phrase)
        if reply.expects_answer:
            self._listener.expect_answer()

    # ---------- Память и дела ----------

    def get_state(self) -> dict[str, Any]:
        """Собирает всё, что показано на вкладках."""
        return {
            "settings": self._settings.public_values(),
            "recordingsVoice": RECORDINGS_VOICE,
            "voices": [
                {"id": voice.id, "title": voice.title, "description": voice.description}
                for voice in VOICES.values()
            ] + self._describe_clone(),
            "facts": [
                {"id": fact_id, "text": self._assistant.describe_fact(kind, text),
                 "raw": to_nominative(text) if kind == "city" else text,
                 "date": created_at, "kind": kind}
                for fact_id, kind, text, created_at in self._memory.list_facts_with_dates()
            ],
            "chats": self._memory.list_chats(),
            "chatMessages": self._memory.count_chat_messages(),
            "interests": [
                {"title": interest.title, "count": interest.count}
                for interest in self._memory.list_interests()
            ],
            "commands": [
                {"title": title, "actions": actions}
                for title, actions in self._memory.list_custom_commands()
            ],
            "learnedPhrases": len(self._memory.list_examples()),
            "notes": [{"id": note.id, "text": note.text} for note in self._memory.list_notes()],
            "tasks": [
                {"id": task.id, "text": task.text, "done": task.is_done}
                for task in self._memory.list_tasks()
            ],
            "reminders": [
                {
                    "id": item.id,
                    "text": item.text,
                    "time": self._assistant.describe_time(item.due_at, datetime.now())
                    + (f", {REPEAT_TITLES[item.repeat]}" if item.repeat in REPEAT_TITLES else ""),
                }
                for item in self._memory.list_reminders()
            ],
        }

    def _describe_clone(self) -> list[dict[str, str]]:
        """Клон есть в списке, только если его модель установлена на этом компьютере."""
        if not getattr(self._speaker, "clone_available", False):
            return []
        return [{
            "id": CLONE_VOICE, "title": "Джарвис (клон)",
            "description": "Нужна видеокарта, загружается около минуты",
        }]

    def get_games(self) -> list[dict[str, str]]:
        """Возвращает список игр для вкладки «Игры»."""
        return games.list_pages()

    def get_game_data(self) -> dict[str, Any]:
        """Возвращает рекорды, настройки и незаконченные партии всех игр."""
        return self._game_store.read() if self._game_store else {}

    def save_game_data(self, name: Any, value: Any) -> dict[str, Any] | None:
        """Сохраняет рекорды, настройки и незаконченную партию одной игры."""
        if not self._game_store:
            return None
        try:
            self._game_store.save(name, value)
        except ValueError as error:
            return {"error": f"Игра не сохранена: {error}."}
        except OSError as error:
            logger.exception("Данные игры не сохранены")
            return {"error": f"Игра не сохранена: {explain_problem(error)}."}
        return None

    def edit_fact(self, fact_id: Any, text: Any) -> dict[str, Any] | None:
        """Исправляет факт на вкладке «Память»."""
        problem = _find_item_problem(text)
        if problem or not isinstance(fact_id, int):
            return {"error": problem or "Такой записи нет."}
        if not self._memory.edit_fact(fact_id, text):
            return {"error": "Такая запись уже есть или её удалили."}
        return None

    def delete_fact(self, fact_id: int) -> None:
        """Удаляет факт с вкладки «Память»."""
        self._memory.delete_fact(fact_id)

    def delete_interest(self, title: str) -> None:
        """Удаляет тему с вкладки «Память»."""
        self._memory.delete_topics(title)

    def delete_command(self, title: str) -> None:
        """Удаляет команду с вкладки «Память»."""
        self._memory.delete_custom_command(title)

    def delete_note(self, note_id: int) -> None:
        """Удаляет заметку."""
        self._memory.delete_note(note_id)

    def add_task(self, text: Any) -> dict[str, Any]:
        """Добавляет дело, которое написали в окне."""
        if problem := _find_item_problem(text):
            return {"error": problem}
        self._memory.add_task(text.strip(), datetime.now())
        return {}

    def add_note(self, text: Any) -> dict[str, Any]:
        """Добавляет заметку, которую написали в окне."""
        if problem := _find_item_problem(text):
            return {"error": problem}
        self._memory.add_note(text.strip(), datetime.now())
        return {}

    def add_reminder(self, text: Any, moment: Any, repeat: Any = "") -> dict[str, Any]:
        """Добавляет напоминание. Время приходит в виде «2026-12-04T18:00»."""
        if problem := _find_item_problem(text):
            return {"error": problem}
        try:
            due_at = datetime.fromisoformat(moment)
        except (TypeError, ValueError):
            return {"error": "Выберите день и время."}
        # Окно присылает местное время без часового пояса. С другим его нельзя сравнить.
        if due_at.tzinfo is not None:
            return {"error": "Выберите день и время."}
        if due_at <= datetime.now():
            return {"error": "Это время уже прошло. Выберите более позднее."}
        if repeat and repeat not in REPEAT_TITLES:
            return {"error": "Такого повтора нет."}
        self._memory.add_reminder(text.strip(), due_at, repeat or "")
        return {}

    def add_fact_of_kind(self, kind: Any, text: Any) -> dict[str, Any]:
        """Добавляет запись в досье: имя, город, обращение, что нравится или нет."""
        if kind not in ("name", "city", "address", "like", "dislike"):
            return {"error": "Такого поля в досье нет."}
        if problem := _find_item_problem(text):
            return {"error": problem}
        value = to_nominative(text) if kind == "city" else text.strip()
        if not self._memory.add_fact(kind, value, datetime.now()):
            return {"error": "Джарвис это уже помнит."}
        return {}

    def add_fact(self, text: Any) -> dict[str, Any]:
        """Запоминает то, что пользователь написал о себе в разделе «Память»."""
        if problem := _find_item_problem(text):
            return {"error": problem}
        # «Меня зовут Аня» становится именем, а непонятную фразу сохраняем целиком.
        facts = find_facts(text) or [("other", text.strip())]
        now = datetime.now()
        is_new = [self._memory.add_fact(kind, fact, now) for kind, fact in facts]
        return {} if any(is_new) else {"error": "Джарвис это уже помнит."}

    def set_task_done(self, task_id: int, is_done: bool) -> None:
        """Отмечает дело выполненным или возвращает его."""
        self._memory.set_task_done(task_id, is_done)

    def delete_task(self, task_id: int) -> None:
        """Удаляет дело."""
        self._memory.delete_task(task_id)

    def stop_recording(self) -> dict[str, Any]:
        """Заканчивает запись кнопкой. ИИ для этого не нужен."""
        try:
            return {"name": self._computer.recorder.stop().name}
        except MediaProblem as error:
            return {"error": f"Не получилось: {error}."}

    def delete_reminder(self, reminder_id: int) -> None:
        """Удаляет напоминание."""
        self._memory.delete_reminder(reminder_id)

    def erase_memory(self) -> None:
        """Стирает память и заново обучает модель уже без личных фраз."""
        self._memory.erase_all()
        self._assistant.forget_conversation()
        with self._chat_lock:
            self._chat_id = None
        self._retrain()

    def check_reminders(self, now: datetime) -> None:
        """Сообщает о напоминаниях, время которых наступило."""
        for reminder in self._memory.take_due_reminders(now):
            reply = self._assistant.describe_reminder(reminder.text)
            self._emit("reminder", text=reply.text)
            self._speak(reply)

    # ---------- Настройки ----------

    def change_setting(self, name: str, value: Any) -> dict[str, Any]:
        """Проверяет и сохраняет настройку, затем сразу применяет её."""
        if name == "wake_word" and isinstance(value, str):
            value = " ".join(value.lower().split())
        try:
            self._settings.update({name: value})
        except ValueError:
            if name == "yandex_folder":
                return {"error": "В каталоге могут быть только строчные латинские буквы и цифры."}
            if name == "wake_word":
                return {"error": "Слово для вызова — одно или два слова из 2–20 букв, "
                                 "без цифр и знаков."}
            return {"error": "Такого значения у этой настройки нет. Выберите другое."}
        except OSError as error:
            logger.exception("Настройка %s не сохранена", name)
            return {"error": f"Настройка не сохранена: {explain_problem(error)}."}
        if name == "wake_word":
            set_wake_word(value)
        if name == "microphone_enabled":
            self._listener.start() if value else self._listener.stop()
        if name == "voice_enabled" and not value:
            self._speaker.stop()
        if name in ("voice", "other_voice") and getattr(self._speaker, "clone_available", False):
            self._speaker.warm_up()
        return self._settings.public_values()

    def save_custom_provider(self, data: Any, editing: Any = "") -> dict[str, Any]:
        """Сохраняет свой сервис ИИ из формы. В ответе нет ни ключа, ни заголовков."""
        try:
            self._settings.save_custom_provider(data, editing if isinstance(editing, str) else "")
        except ValueError as error:
            return {"error": str(error)}
        except Exception as error:
            # В журнал попадает только вид ошибки, без ключа.
            logger.error("Свой сервис не сохранён: %s", type(error).__name__)
            return {"error": f"Сервис не сохранён: {explain_problem(error)}."}
        return self._settings.public_values()

    def delete_custom_provider(self, provider_id: Any) -> dict[str, Any]:
        """Удаляет свой сервис ИИ вместе с ключом."""
        try:
            self._settings.delete_custom_provider(str(provider_id))
        except ValueError as error:
            return {"error": str(error)}
        except OSError as error:
            return {"error": f"Сервис не удалён: {explain_problem(error)}."}
        return self._settings.public_values()

    def save_api_key(self, provider_id: Any, api_key: Any) -> dict[str, Any]:
        """Сохраняет ключ. В ответе и журнале самого ключа нет."""
        if not isinstance(provider_id, str) or not isinstance(api_key, str):
            return {"error": "Ключ и сервис должны быть текстом."}
        try:
            self._settings.save_api_key(provider_id, api_key)
        except ValueError as error:
            # В этих сообщениях есть только название сервиса, ключа в них нет.
            return {"error": str(error)}
        except Exception as error:
            # В журнал попадает только вид ошибки, без ключа.
            logger.error("Ключ не сохранён: %s", type(error).__name__)
            return {"error": "Windows не смогла сохранить ключ."}
        return self._settings.public_values()

    def save_fish_voice(self, api_key: Any, voice_link: Any) -> dict[str, Any]:
        """Сохраняет голос Fish Audio и новый ключ, если его ввели."""
        if not isinstance(api_key, str) or not isinstance(voice_link, str):
            return {"error": "Ключ и ссылка должны быть текстом."}
        voice_id = find_voice_id(voice_link)
        if not voice_id:
            return {"error": "В ссылке нет номера голоса. Скопируйте её со страницы голоса."}
        try:
            if api_key.strip():
                self._settings.save_fish_key(api_key)
            if not self._settings.get_fish_options()[0]:
                return {"error": "Добавьте ключ Fish Audio."}
            self._settings.update({"fish_voice": voice_id})
        except ValueError as error:
            return {"error": str(error)}
        except Exception as error:
            # В журнал попадает только вид ошибки, без ключа.
            logger.error("Голос Fish Audio не сохранён: %s", type(error).__name__)
            return {"error": "Windows не смогла сохранить ключ."}
        return self._settings.public_values()

    def delete_fish_key(self) -> dict[str, Any]:
        """Удаляет ключ Fish Audio с этого компьютера."""
        self._settings.save_fish_key("")
        return self._settings.public_values()

    def check_fish_voice(self) -> dict[str, Any]:
        """Запрашивает короткую фразу, чтобы проверить ключ и голос."""
        started = time.monotonic()
        sounds = FishVoice(self._settings.get_fish_options).stream(FISH_CHECK_PHRASE)
        try:
            if next(sounds, None) is None:
                return {"error": "Fish Audio прислал пустой ответ."}
        except FishError as error:
            return {"error": f"Не получилось: {error}."}
        finally:
            sounds.close()
        seconds = f"{time.monotonic() - started:.1f}".replace(".", ",")
        return {"text": f"Голос работает. Речь началась через {seconds} с."}

    def import_api_key(self, provider_id: Any) -> dict[str, Any]:
        """Сохраняет ключ из файла, который выбрал пользователь. Сам файл не меняет."""
        path = self._choose_file()
        if path is None:
            return {"cancelled": True}
        try:
            with path.open("rb") as file:
                content = file.read(MAX_KEY_FILE_BYTES + 1)
            if len(content) > MAX_KEY_FILE_BYTES:
                return {"error": "Этот файл слишком большой для ключа."}
            # Блокнот Windows сохраняет текст в UTF-8 или UTF-16.
            is_utf16 = content.startswith((b"\xff\xfe", b"\xfe\xff"))
            text = content.decode("utf-16" if is_utf16 else "utf-8-sig")
        except (OSError, UnicodeDecodeError) as error:
            return {"error": f"Файл с ключом не прочитан: {explain_problem(error)}."}
        try:
            api_key = extract_api_key(text, provider_id)
        except ValueError as error:
            return {"error": str(error)}
        return self.save_api_key(provider_id, api_key)

    def check_brain(self) -> dict[str, Any]:
        """Отправляет каждому сервису короткий запрос, чтобы проверить ключ."""
        providers = self._settings.list_providers()
        if not providers:
            return {"error": "Сначала сохраните ключ. Для Алисы AI нужен ещё и каталог."}
        report = []
        for provider, api_key in providers:
            try:
                question = [{"role": "user", "content": "Ответь одним словом: готов?"}]
                CloudBrain([(provider, api_key)]).chat(question, [])
                report.append(f"{provider.title}: работает")
            except BrainError as error:
                report.append(str(error))
        return {"text": "; ".join(report) + "."}

    # ---------- Рамка окна ----------

    def window_drag(self) -> None:
        """Начинает перетаскивание окна за полосу сверху."""
        if self.frame:
            self.frame.drag()

    def window_resize(self, edge: Any) -> None:
        """Начинает менять размер окна за край или угол."""
        if self.frame and isinstance(edge, str):
            self.frame.resize(edge)

    def window_minimize(self) -> None:
        """Сворачивает окно на панель задач."""
        if self.frame:
            self.frame.minimize()

    def window_toggle_maximize(self) -> bool:
        """Разворачивает окно или возвращает прежний размер. Возвращает, развёрнуто ли оно."""
        return self.frame.toggle_maximize() if self.frame else False

    def window_close(self) -> None:
        """Закрывает окно и программу."""
        if self.frame:
            self.frame.close()

    def open_author_page(self) -> None:
        """Открывает страницу автора на GitHub в браузере."""
        webbrowser.open(AUTHOR_URL)

    def open_documents(self) -> None:
        """Открывает папку с файлами Джарвиса."""
        self._computer.open_folder()

    # ---------- Обучение ----------

    def _retrain(self) -> None:
        self._assistant.model = self._trainer.load_or_train()

    def _retrain_in_background(self) -> None:
        """Обучает модель в отдельном потоке, чтобы ответ пришёл сразу."""
        threading.Thread(target=self._retrain, name="trainer", daemon=True).start()
