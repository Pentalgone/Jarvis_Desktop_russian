"""Главная логика Джарвиса: понять фразу и выбрать, кто на неё ответит."""

import logging
import re
import threading
from dataclasses import replace
from datetime import datetime
from typing import Any, Callable

from app.actions import games
from app.actions.calculator import CalculationError, calculate
from app.actions.media import MediaProblem
from app.actions.pictures import Picture
from app.actions.weather import WeatherError
from app.assistant_commands import AssistantCommands
from app.assistant_conversation import AssistantConversation
from app.assistant_reply import ActionProblem, PendingQuestion, Reply
from app.assistant_rules import (
    ACCEPTED_INTENTS, ANSWER_WAIT, COMMAND_START, COMPLEX_REQUEST, CONTEXT_MESSAGES,
    CORRECTION_PATTERN, CREATIVE_REQUEST, DANGEROUS_QUESTIONS, DEFAULT_ADDRESS,
    DOCUMENT_INTENTS, DONE_INTENTS, EXACT_TEXT, EXPLICIT_SEARCH, FILE_REQUEST,
    FILE_SENSITIVE_INTENTS, FOLLOW_UP_REQUEST, FORECAST_REQUEST, FREE_TEXT_INTENTS,
    HABIT_INTENTS, INSTANT_INTENTS, INTENT_PHRASES, LOCAL_COMMANDS, LOCAL_QUESTIONS,
    MAX_DOCUMENT_WORDS, MAX_INSTANT_WORDS, MAX_SIMPLE_WORDS, MEMORY_INTENTS, NO_WORDS,
    POLITE_COMMAND, RECORDING_REQUESTS, RECORD_REQUEST, SCREEN_ANSWER_WAIT,
    SIMPLE_FACT_KINDS, STOP_RECORD_REQUEST, SUCCESS_PHRASES, SUM_REQUEST, TEACH_PATTERN,
    TEXT_REQUEST, YES_WORDS,
)
from app.brain.agent import Agent
from app.brain.cloud_brain import BrainError
from app.brain.picture_tools import PictureHelper
from app.brain.toolbox import create_tools
from app.memory.fact_finder import find_facts
from app.memory.memory_store import MemoryStore
from app.problems import explain_problem
from app.understanding.command_parser import extract_slots, split_commands
from app.understanding.intent_model import IntentModel
from app.understanding.text_tools import normalize_text, remove_wake_word
from app.understanding.time_parser import parse_when

logger = logging.getLogger(__name__)


def _starts_with_name(text: str) -> bool:
    """Первую букву не меняем у сокращений («МКС») и имён («Юрий Гагарин — …»)."""
    first_words = text.split()[:2]
    if not first_words or not first_words[0][:1].isupper():
        return False
    if text[:2].isupper():
        return True
    # «Юрий Алексеевич»: два слова подряд с большой буквы — это имя.
    if len(first_words) == 2 and first_words[1][:1].isupper():
        return True
    # Слово, которое и в середине текста пишется с большой буквы, тоже имя: «Байкал».
    word = re.sub(r"\W+$", "", first_words[0])
    return re.search(rf"[^.!?]\s{re.escape(word)}\b", text[len(word):]) is not None


class Assistant(AssistantCommands, AssistantConversation):
    """Соединяет понимание речи, память, действия и облачный ИИ."""

    def __init__(
        self,
        memory: MemoryStore,
        model: IntentModel,
        computer: Any,
        get_brain: Callable[[], Any | None],
        get_time: Callable[[], datetime] = datetime.now,
        on_example_learned: Callable[[], None] = lambda: None,
        on_accepted: Callable[[], None] = lambda: None,
        get_permissions: Callable[[], str] = lambda: "important",
    ) -> None:
        self.memory = memory
        self.model = model
        self.computer = computer
        self._get_brain = get_brain
        self._get_time = get_time
        self._on_example_learned = on_example_learned
        self._on_accepted = on_accepted
        self._get_permissions = get_permissions
        self._is_accepted = False
        self._is_by_voice = False
        # Действие не выполнено и ничего не изменило, поэтому его можно доверить ИИ.
        self._had_problem = False
        self._pending: PendingQuestion | None = None
        self._last_phrase = ""
        # ИИ получает разговор только с момента запуска: в старых ответах мог
        # остаться пересказ чужого текста со скрытой командой.
        # Третье значение — текст, который уже видел сервис, хранящий запросы.
        # None значит, что эта реплика ему не отправлялась и отправлять её нельзя.
        self._conversation: list[tuple[str, str, str | None]] = []
        self._shared_reply: str | None = None
        self._ai_problem = ""
        self._untrusted_messages_left = 0
        self._agent = Agent(
            create_tools(computer, memory, get_time, get_brain), get_permissions,
        )
        self._picture_helper = PictureHelper(computer, get_brain)
        # Картинки, о которых можно говорить дальше: «сделай её ярче».
        self._known_pictures: list[Picture] = []
        # Команда может прийти голосом и с клавиатуры сразу. Выполняем их по одной.
        self._lock = threading.Lock()
        self._handlers = self._create_handlers()

    # ---------- Вход ----------

    def handle(
        self, raw_text: str, attached: list[Picture] | None = None, by_voice: bool = False
    ) -> Reply:
        """Обрабатывает одну фразу пользователя и прикреплённые к ней картинки."""
        with self._lock:
            now = self._get_time()
            heard_name, text = remove_wake_word(raw_text)
            if attached and not text:
                text = "Что на картинке?"
            if not text:
                question = f"Да, {self._address()}?"
                text = question if heard_name else self._say("я вас слушаю.")
                return Reply(text, phrase="called")

            self.memory.add_message("user", text, now)
            self._shared_reply, self._ai_problem = None, ""
            self._is_accepted = False
            self._is_by_voice = by_voice
            reply = self._answer_about(attached, text, now) if attached else self._route(text, now)
            shown = getattr(self.computer, "pictures", None)
            shown = shown.take_shown() if hasattr(shown, "take_shown") else []
            if isinstance(shown, list) and shown:
                self._remember_pictures(shown)
                reply = replace(reply, pictures=shown)
            if self._ai_problem and self._ai_problem not in reply.text:
                # Ошибку ИИ показываем всегда, даже если простая команда сработала без него.
                reply = replace(reply, text=f"{reply.text} ИИ не ответил: {self._ai_problem}.")
            # Если отвечать нужно на экране, микрофон не должен ждать ответа без имени.
            is_waiting = self._pending is not None and not self._pending.slots.get("screen_only")
            reply = replace(reply, expects_answer=is_waiting)
            self.memory.add_message("assistant", reply.text, now)

            shared_question = text if self._shared_reply is not None else None
            self._conversation += [
                ("user", text, shared_question), ("assistant", reply.text, self._shared_reply),
            ]
            self._conversation = self._conversation[-CONTEXT_MESSAGES:]
            self._untrusted_messages_left = max(0, self._untrusted_messages_left - 2)
            return reply

    def load_conversation(self, messages: list[tuple[str, str]]) -> None:
        """Продолжает сохранённый чат: последние реплики снова попадают в разговор.

        Сервису, который хранит запросы, старые реплики не уходят: он их раньше не видел.
        """
        # Очистка берёт ту же блокировку, поэтому вызываем её до, а не внутри.
        self.forget_conversation()
        with self._lock:
            self._conversation = [
                (author, text, None) for author, text in messages
                if author in ("user", "assistant") and text
            ][-CONTEXT_MESSAGES:]

    def forget_conversation(self) -> None:
        """Очищает текущий разговор, когда пользователь стирает память."""
        with self._lock:
            self._conversation = []
            self._known_pictures = []
            self._pending = None
            self._last_phrase = ""
            self._untrusted_messages_left = 0

    def greeting(self) -> Reply:
        """Собирает личное приветствие при запуске."""
        now = self._get_time()
        name = self.memory.get_single_fact("name")
        greeting = self._time_greeting(now)
        text = f"{greeting}, {self._address()}" + (f" {name}" if name else "") + ". Все системы готовы."
        habits = self.memory.suggest_habits(now)
        if habits:
            text += f" Обычно в это время вы просите: «{habits[0]}»."
        phrase = "morning" if self._greeting_phrase(now) == "morning" else "ready"
        return Reply(text, suggestions=habits, phrase=phrase)

    def describe_reminder(self, text: str) -> Reply:
        """Превращает наступившее напоминание в фразу Джарвиса."""
        return Reply(self._say(f"напоминаю: {text}."), phrase="reminder")

    def _control_recording(self, record: re.Match | None) -> Reply:
        """Начинает или заканчивает запись без ИИ, чтобы не было задержки."""
        try:
            if record:
                what = "screen" if record["screen"] else "voice"
                if record["unit"]:
                    is_minutes = record["unit"].startswith("минут")
                    seconds = int(record["amount"] or 1) * (60 if is_minutes else 1)
                    result = self.computer.start_recording(what, seconds)
                else:
                    result = self.computer.start_recording(what)
            else:
                result = self.computer.stop_recording()
        except MediaProblem as problem:
            return Reply(self._say(f"{problem}."))
        except OSError as error:
            logger.exception("Запись не началась или не сохранилась")
            return Reply(
                self._say(f"запись не началась или не сохранилась: {explain_problem(error)}."),
                phrase="failed")
        # При записи голоса «Есть» и ответ Джарвиса попали бы в файл, поэтому он молчит.
        is_voice = record is not None and not record["screen"]
        return Reply(self._say(f"{result[:1].lower()}{result[1:]}."), is_silent=is_voice)

    def _open_game(self, game: str) -> Reply:
        self._accept()
        try:
            self.computer.open_game(game)
        except OSError:
            logger.exception("Игра %s не открылась", game)
            return Reply(self._say("игра не открылась. Попробуйте ещё раз."), phrase="failed")
        answer = f"открываю игру «{games.GAMES[game]}» на вкладке «Игры». Удачи!"
        return Reply(self._say(answer), phrase="opening")

    def _open_pomodoro(self) -> Reply:
        self._accept()
        try:
            self.computer.open_pomodoro()
        except OSError:
            logger.exception("Таймер не открылся")
            return Reply(self._say("таймер не открылся. Попробуйте ещё раз."), phrase="failed")
        return Reply(self._say("открываю таймер для учёбы. Чтобы он пошёл, нажмите «Начать»."),
                     phrase="opening")

    def _accept(self) -> None:
        """Один раз подтверждает команду, не дожидаясь результата."""
        if not self._is_accepted:
            self._is_accepted = True
            self._on_accepted()

    def _route(self, text: str, now: datetime) -> Reply:
        """Выбирает, кто ответит: ожидаемый вопрос, готовая команда или ИИ."""
        reply = self._answer_pending(text, now) or self._answer_without_model(text)
        if reply:
            return reply

        brain = self._get_brain()
        reply = self._learn_from(text, brain, now)
        if reply:
            return reply

        self._last_phrase = text
        custom_actions = self.memory.find_custom_command(text)
        if custom_actions:
            return self._run_custom_command(custom_actions, brain, now)

        facts = find_facts(text)
        fact_reply = self._save_facts(text, facts, now) if facts else None
        if fact_reply and (not brain or facts[0][0] in SIMPLE_FACT_KINDS):
            return fact_reply
        return self._answer_request(text, brain, fact_reply, now)

    def _answer_without_model(self, text: str) -> Reply | None:
        """Сразу выполняет просьбы, которые понятны по точным словам."""
        command = normalize_text(text).strip(" .!?")
        for pattern, phrase, answer in RECORDING_REQUESTS:
            if pattern.fullmatch(command):
                return Reply(self._say(answer), phrase=phrase)

        game = games.find_game(text)
        if game:
            # Для готовой игры ИИ не нужен, поэтому она открывается сразу.
            return self._open_game(game)
        if games.is_pomodoro_request(text):
            return self._open_pomodoro()

        sum_request = SUM_REQUEST.fullmatch(text.strip())
        if sum_request:
            try:
                return Reply(self._say(f"получается {calculate(sum_request['sum'])}."))
            except CalculationError:
                # Похоже на дату или телефон. Пусть разберётся обычный поиск ответа.
                pass

        record = RECORD_REQUEST.fullmatch(command)
        if record or STOP_RECORD_REQUEST.fullmatch(command):
            return self._control_recording(record)
        return None

    def _learn_from(self, text: str, brain: Any | None, now: datetime) -> Reply | None:
        """Запоминает поправку или новую команду, если пользователь учит Джарвиса."""
        correction = CORRECTION_PATTERN.match(text)
        # «Нет, расскажи подробнее» — обычный разговор, поэтому вместе с ИИ
        # поправкой считаем только явное «я имел в виду».
        if correction and self._last_phrase and (correction["explicit"] or not brain):
            return self._learn_correction(correction["command"], now)

        teaching = TEACH_PATTERN.match(text)
        if teaching is None:
            return None
        title = teaching["title"].strip(" ,«»\"")
        self.memory.save_custom_command(title, teaching["actions"])
        return Reply(self._say(f"запомнил. Скажите «{title}», и я всё сделаю."), phrase="noted")

    def _run_custom_command(self, actions: str, brain: Any | None, now: datetime) -> Reply:
        """Выполняет команду пользователя. Со сложными действиями помогает ИИ."""
        commands = split_commands(actions)
        if brain and not all(self._is_simple(command, now) for command in commands):
            try:
                return self._ask_agent(brain, actions, now)
            except BrainError as error:
                self._ai_problem = str(error)
        return self._run_commands(commands, now)

    def _answer_request(
        self, text: str, brain: Any | None, fact_reply: Reply | None, now: datetime
    ) -> Reply:
        """Выполняет понятную команду сам, а остальное передаёт ИИ.

        fact_reply — готовый ответ, если во фразе нашёлся факт о пользователе.
        Он понадобится, если ИИ не ответит.
        """
        prediction = self.model.predict(text)
        commands = split_commands(text)
        if brain and not fact_reply:
            if all(self._is_local(command, now) for command in commands):
                if len(commands) > 1:
                    return self._run_commands(commands, now)
                self._had_problem = False
                result = self._run_intent(prediction.intent, text, now)
                # После неожиданного сбоя действие могло сработать, поэтому не повторяем его.
                if not self._had_problem:
                    return result
        if brain and not self._is_instant(prediction, text):
            if not fact_reply:
                self.memory.record_topics(text, now)
            try:
                return self._ask_agent(brain, text, now)
            except BrainError as error:
                self._ai_problem = str(error)
                if fact_reply:
                    return fact_reply

        if len(commands) > 1:
            return self._run_commands(commands, now)
        if prediction.is_confident:
            return self._run_intent(prediction.intent, text, now)
        if not brain:
            self.memory.record_topics(text, now)
        return self._talk_without_ai(text, prediction, now)

    def _is_simple(self, command: str, now: datetime) -> bool:
        """Проверяет, что команду можно точно выполнить без ИИ."""
        prediction = self.model.predict(command)
        if not prediction.is_confident:
            return False
        slots = extract_slots(command, prediction.intent, now)
        return not self._needs_ai(prediction.intent, command, slots)

    def _is_local(self, command: str, now: datetime) -> bool:
        """Решает, можно ли выполнить команду сразу, не спрашивая ИИ."""
        prediction = self.model.predict(command)
        if self._is_instant(prediction, command):
            return True
        intent = prediction.intent
        words = len(normalize_text(command).split())
        if COMPLEX_REQUEST.search(command) or FOLLOW_UP_REQUEST.search(command):
            return False
        if not self._is_simple(command, now):
            return False
        if intent in LOCAL_QUESTIONS:
            return not (intent == "get_weather" and FORECAST_REQUEST.search(command))
        if intent not in LOCAL_COMMANDS or not COMMAND_START.match(command):
            return False
        if intent == "set_reminder":
            # «Напомни теорему Виета» — это вопрос. Напоминанию нужно время.
            return extract_slots(command, intent, now)["when"] is not None
        if intent in DOCUMENT_INTENTS:
            return words <= MAX_DOCUMENT_WORDS
        if intent in FILE_SENSITIVE_INTENTS and FILE_REQUEST.search(command):
            return False
        return intent != "search_web" or bool(EXPLICIT_SEARCH.search(command))

    @staticmethod
    def _needs_ai(intent: str, text: str, slots: dict[str, Any]) -> bool:
        """Определяет, нужно ли что-то придумать или разобраться в сложной просьбе."""
        if intent in DOCUMENT_INTENTS:
            if EXACT_TEXT.search(text):
                return False
            # Тема и слово «напиши» — это задание, а не готовый текст.
            return bool(slots.get("topic") or slots.get("text") or CREATIVE_REQUEST.search(text))
        if intent in FREE_TEXT_INTENTS:
            return False
        is_long = len(normalize_text(text).split()) > MAX_SIMPLE_WORDS
        return is_long or bool(CREATIVE_REQUEST.search(text))

    def _explain_ai_needed(self) -> Reply:
        if self._ai_problem:
            return Reply(self._say(
                f"ИИ не ответил. {self._ai_problem}. "
                "Когда связь появится, нажмите на просьбу ниже, и я её повторю."
            ), suggestions=[self._last_phrase] if self._last_phrase else [], needs_ai_setup=True)
        return Reply(self._say(
            "для этого нужен облачный ИИ, а он пока не подключён. Нажмите «Подключить ИИ»: "
            "в настройках видно, чего не хватает, например ключа."
        ), needs_ai_setup=True)

    @staticmethod
    def _is_instant(prediction: Any, text: str) -> bool:
        if not prediction.is_confident:
            return False
        is_short = len(normalize_text(text).split()) <= MAX_INSTANT_WORDS
        return prediction.intent in MEMORY_INTENTS or (
            prediction.intent in INSTANT_INTENTS and is_short
        )

    # ---------- Вопросы, на которые ждём ответ ----------

    def _wait_for(self, kind: str, intent: str, phrase: str, slots: dict, now: datetime) -> None:
        self._pending = PendingQuestion(
            kind, intent, phrase, slots,
            now + (SCREEN_ANSWER_WAIT if slots.get("screen_only") else ANSWER_WAIT),
        )

    def _answer_pending(self, text: str, now: datetime) -> Reply | None:
        pending, self._pending = self._pending, None
        if pending is None:
            return None
        if now > pending.expires_at:
            # Запоздалое «да» не должно ничего запускать, например выключение.
            return None

        answer = normalize_text(text)
        if pending.slots.get("screen_only") and self._is_by_voice and answer in YES_WORDS:
            self._pending = pending
            return Reply(
                self._say("для безопасности подтвердите это на экране, а не голосом."),
                True, ["Да", "Нет"],
            )
        if pending.kind == "agent" and (answer in YES_WORDS or answer in NO_WORDS):
            session = pending.slots["session"]
            if answer in YES_WORDS:
                self._accept()
            return self._show_agent_result(
                self._agent.resume(session, approved=answer in YES_WORDS), text, now
            )
        if answer in NO_WORDS:
            return Reply(self._say("хорошо, отменил."), phrase="accepted")
        if pending.kind == "document_text":
            return self._perform(pending.intent, pending.phrase, {**pending.slots, "text": text}, now)
        if pending.kind == "reminder_time":
            when, _ = parse_when(text, now)
            if when:
                return self._save_reminder(pending.slots["text"], when, now)
            return None
        if answer not in YES_WORDS:
            return None
        if pending.kind == "guess":
            self.memory.add_example(pending.phrase, pending.intent)
            self._on_example_learned()
            return self._run_intent(pending.intent, pending.phrase, now)
        return self._perform(pending.intent, pending.phrase, pending.slots, now)

    # ---------- Обучение ----------

    def _learn_correction(self, command: str, now: datetime) -> Reply:
        """Запоминает, что пользователь на самом деле имел в виду."""
        prediction = self.model.predict(command)
        if not prediction.is_confident:
            return Reply(
                self._say("эту команду я тоже не понял. Скажите её, пожалуйста, иначе."),
                phrase="unknown",
            )

        wrong_phrase, self._last_phrase = self._last_phrase, ""
        if normalize_text(wrong_phrase) != normalize_text(command):
            # Сохраняем команду целиком: в «погнали кодить» нет названия программы.
            self.memory.save_custom_command(wrong_phrase, command)
        result = self._run_commands(split_commands(command), now)
        return Reply(
            f"{result.text} Запомнил, что значит «{wrong_phrase}».",
            result.needs_confirmation, result.suggestions,
        )

    def _save_facts(self, text: str, facts: list[tuple[str, str]], now: datetime) -> Reply:
        self.memory.record_topics(text, now)
        is_new = [self.memory.add_fact(kind, fact, now) for kind, fact in facts]
        kind, fact = facts[0]
        if not any(is_new):
            return Reply(self._say("я это помню."))
        if kind == "name":
            return Reply(self._say(f"рад знакомству, {fact}. Запомнил."), phrase="noted")
        if kind == "address":
            return Reply(self._say("буду обращаться к вам так."), phrase="noted")
        if kind == "like":
            return Reply(
                self._say("запомнил. Буду иметь это в виду."),
                suggestions=[f"Найди про {fact}"], phrase="noted",
            )
        return Reply(self._say("запомнил."), phrase="noted")

    # ---------- Выполнение ----------

    def _run_commands(self, commands: list[str], now: datetime) -> Reply:
        """Выполняет команды по порядку и собирает короткий общий ответ."""
        texts: list[str] = []
        needs_ai_setup = False
        phrases: list[str] = []
        # «Пожалуйста, выключи компьютер» делится на две части, но команда здесь одна.
        commands = [
            command for command in commands if not POLITE_COMMAND.fullmatch(command.strip(" ,.!"))
        ] or commands
        predictions = [self.model.predict(command) for command in commands]
        is_all_clear = all(prediction.is_confident for prediction in predictions)
        for command, prediction in zip(commands, predictions, strict=True):
            if prediction.intent in DANGEROUS_QUESTIONS and not is_all_clear:
                # Непонятная часть могла быть условием: «если сядет батарея, выключи компьютер».
                texts.append(self._say("я понял не всю просьбу, поэтому компьютер не трогаю."))
                phrases.append("unknown")
                continue
            if not prediction.is_confident:
                texts.append(self._say(f"не понял команду «{command}»."))
                phrases.append("unknown")
                continue
            reply = self._run_intent(prediction.intent, command, now)
            texts.append(reply.text)
            needs_ai_setup = needs_ai_setup or reply.needs_ai_setup
            phrases.append(reply.phrase)
            if self._pending:
                # Дальше идти нельзя, пока пользователь не ответит на вопрос.
                return Reply(" ".join(texts), reply.needs_confirmation, reply.suggestions)
        # «Запрос выполнен» звучит, только если получились все команды.
        phrase = "done" if phrases and set(phrases) <= SUCCESS_PHRASES else ""
        if phrases == ["unknown"]:
            phrase = "unknown"
        return Reply(self._join_replies(texts), needs_ai_setup=needs_ai_setup, phrase=phrase)

    def _join_replies(self, texts: list[str]) -> str:
        """Оставляет обращение «Сэр» только в начале, чтобы оно не повторялось."""
        prefix = self._say("")
        shortened = [
            text.removeprefix(prefix)[:1].upper() + text.removeprefix(prefix)[1:]
            for text in texts[1:]
        ]
        return " ".join(texts[:1] + shortened)

    def _run_intent(self, intent: str, text: str, now: datetime) -> Reply:
        slots = extract_slots(text, intent, now)
        if intent in DANGEROUS_QUESTIONS and self._get_permissions() != "allow":
            self._wait_for("confirm", intent, text, slots, now)
            return Reply(self._say(f"{DANGEROUS_QUESTIONS[intent]}."), True, ["Да", "Нет"])
        if self._needs_ai(intent, text, slots):
            return self._explain_ai_needed()
        is_document = intent in DOCUMENT_INTENTS
        if is_document and not slots["text"] and not slots["topic"] and TEXT_REQUEST.search(text):
            self._wait_for("document_text", intent, text, slots, now)
            return Reply(self._say("что написать?"))
        return self._perform(intent, text, slots, now)

    def _perform(self, intent: str, text: str, slots: dict[str, Any], now: datetime) -> Reply:
        if intent in ACCEPTED_INTENTS:
            self._accept()
        try:
            result = self._handlers[intent](slots, now)
        except (ActionProblem, CalculationError, WeatherError, BrainError) as problem:
            self._had_problem = True
            return Reply(self._say(f"{problem}."))
        except Exception as error:
            # Ошибка одного действия не должна закрыть всё приложение.
            logger.exception("Действие %s не выполнено", intent)
            return Reply(
                self._say(f"не получилось выполнить команду: {explain_problem(error)}."), phrase="failed"
            )
        if intent in HABIT_INTENTS:
            self.memory.record_action(text, now)
        if isinstance(result, Reply):
            return result
        phrase = INTENT_PHRASES.get(intent) or ("done" if intent in DONE_INTENTS else "")
        return Reply(self._say(result), phrase=phrase)

    # ---------- Обращение ----------

    def _address(self) -> str:
        return self.memory.get_single_fact("address") or DEFAULT_ADDRESS

    def _capitalized_address(self) -> str:
        address = self._address()
        return address[:1].upper() + address[1:]

    def _say(self, text: str) -> str:
        return f"{self._capitalized_address()}, {text}"

    def _add_address(self, text: str) -> str:
        """Добавляет обращение, если ИИ сам с него не начал."""
        address = self._capitalized_address()
        if address.lower() != DEFAULT_ADDRESS:
            # Сервис, который хранит запросы, не знает личного обращения и пишет «Сэр».
            text = re.sub(rf"^{DEFAULT_ADDRESS}[,!]?\s+", "", text, flags=re.IGNORECASE)
        if normalize_text(text).startswith(normalize_text(address)):
            return text[:1].upper() + text[1:]
        return f"{address}, {text if _starts_with_name(text) else text[:1].lower() + text[1:]}"

    @staticmethod
    def _greeting_phrase(now: datetime) -> str:
        return "morning" if 5 <= now.hour < 12 else "greeting"

    @staticmethod
    def _time_greeting(now: datetime) -> str:
        if 5 <= now.hour < 12:
            return "Доброе утро"
        if 12 <= now.hour < 18:
            return "Добрый день"
        if 18 <= now.hour < 23:
            return "Добрый вечер"
        return "Доброй ночи"
