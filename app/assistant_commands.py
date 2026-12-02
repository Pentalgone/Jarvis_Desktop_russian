"""Команды помощника: документы, программы, дела, заметки и память."""

import random
from datetime import datetime, timedelta
from typing import Any, Callable

from app.actions.calculator import calculate
from app.actions import web_links
from app.actions.office_documents import DocumentResult, plan_slides
from app.assistant_reply import ActionProblem, Reply
from app.about import AUTHOR, AUTHOR_LINK
from app.assistant_rules import FACT_TITLES, JOKES, MAX_SPOKEN_ITEMS, MONTHS, WEEKDAYS
from app.memory.city_names import to_nominative
from app.memory.fact_finder import find_facts


class AssistantCommands:
    """Команды, которые помощник выполняет сам, без ИИ.

    Это часть класса Assistant: он создаёт память, управление компьютером и остальное,
    чем пользуются эти методы.
    """

    def _create_handlers(self) -> dict[str, Callable[[dict, datetime], str | Reply]]:
        computer = self.computer

        def simple(action: Callable[[], Any], answer: str) -> Callable[[dict, datetime], str]:
            def run(slots: dict, now: datetime) -> str:
                action()
                return answer
            return run

        def answer(text: str) -> Callable[[dict, datetime], str]:
            return lambda slots, now: text

        return {
            "create_presentation": self._create_presentation,
            "create_document": self._create_document,
            "open_program": self._open_program,
            "close_program": self._close_program,
            "open_website": self._open_website,
            "search_web": self._search_web,
            "set_reminder": self._set_reminder,
            "list_reminders": self._list_reminders,
            "add_note": self._add_note,
            "list_notes": self._list_notes,
            "get_weather": self._get_weather,
            "set_volume": self._set_volume,
            "remember_fact": self._remember_fact,
            "recall_facts": self._recall_facts,
            "forget_fact": self._forget_fact,
            "cancel": self._cancel,
            "tell_time": lambda slots, now: f"сейчас {now:%H:%M}.",
            "tell_date": lambda slots, now: (
                f"сегодня {now.day} {MONTHS[now.month - 1]}, {WEEKDAYS[now.weekday()]}."
            ),
            "calculate": lambda slots, now: f"получается {calculate(slots['expression'])}.",
            "system_status": lambda slots, now: f"{computer.get_status()}.",
            "take_screenshot": lambda slots, now: (
                f"снимок экрана сохранён: {computer.take_screenshot()}."
            ),
            "volume_up": simple(lambda: computer.change_volume(1), "сделал громче."),
            "volume_down": simple(lambda: computer.change_volume(-1), "сделал тише."),
            "mute": simple(lambda: computer.toggle_mute(), "звук переключён."),
            "play_pause": simple(lambda: computer.play_pause(), "готово."),
            "next_track": simple(lambda: computer.next_track(), "включаю следующий."),
            "previous_track": simple(lambda: computer.previous_track(), "включаю предыдущий."),
            "lock_computer": simple(lambda: computer.lock(), "компьютер заблокирован."),
            "shutdown": simple(
                lambda: computer.shutdown(),
                "выключаю через 15 секунд. Чтобы остановить, скажите «отмена».",
            ),
            "restart": simple(
                lambda: computer.restart(),
                "перезагружаю через 15 секунд. Чтобы остановить, скажите «отмена».",
            ),
            "greeting": lambda slots, now: Reply(
                f"{self._time_greeting(now)}, {self._address()}.", phrase=self._greeting_phrase(now)
            ),
            "how_are_you": answer("всё отлично, системы в норме. А как ваши дела?"),
            "thanks": answer("всегда к вашим услугам."),
            "who_are_you": answer(
                f"я Джарвис, ваш личный помощник. Меня разработал {AUTHOR}, "
                f"его страница на GitHub: {AUTHOR_LINK}."),
            "help": lambda slots, now: Reply(
                self._say("я собираю презентации и рефераты с картинками, рассматриваю, рисую и меняю "
                          "изображения, создаю ролики, ищу информацию, строю графики, делаю тесты и "
                          "сайты, играю с вами, подсказываю в играх, навожу порядок в файлах, "
                          "веду список дел и управляю компьютером."),
                suggestions=["Создай презентацию, где написано привет", "Проверь систему",
                             "Что ты обо мне знаешь?"],
            ),
            "joke": lambda slots, now: random.choice(JOKES),
            "flip_coin": lambda slots, now: random.choice(("орёл.", "решка.")),
            "roll_dice": lambda slots, now: f"выпало {random.randint(1, 6)}.",
        }

    # ---------- Документы и программы ----------

    def _describe_document(self, result: DocumentResult, title: str, kind: str) -> str:
        if result.program:
            return f"{title} в {result.program}. Файл сохранён: {result.path.name}."
        return (
            f"файл {result.path.name} готов, но программу для {kind} я не нашёл. "
            f"Он сохранён в папке {result.path.parent}."
        )

    def _create_presentation(self, slots: dict, now: datetime) -> str | Reply:
        topic, text, count = slots["topic"], slots["text"], slots["slide_count"]
        if topic:
            self.memory.record_topics(topic, now)
        facts = [fact.text for fact in self.memory.search_facts(topic)] if topic else []
        slides = plan_slides(count, text, topic, facts)
        result = self.computer.create_presentation(slides)
        text = self._describe_document(result, "презентация открыта", "презентаций")
        # Без подходящей программы просьба выполнена не полностью.
        return text if result.program else Reply(self._say(text))

    def _create_document(self, slots: dict, now: datetime) -> str | Reply:
        topic, text = slots["topic"], slots["text"]
        if topic:
            self.memory.record_topics(topic, now)
        title = topic[:1].upper() + topic[1:]
        result = self.computer.create_document(title, text)
        text = self._describe_document(result, "документ открыт", "документов")
        # Без подходящей программы просьба выполнена не полностью.
        return text if result.program else Reply(self._say(text))

    def _open_program(self, slots: dict, now: datetime) -> str | Reply:
        name = slots["name"]
        if not name:
            raise ActionProblem("скажите, какую программу открыть")
        title = self.computer.open_program(name)
        if title:
            return f"открываю {title}."
        site = web_links.web_version(name)
        if site and self.computer.open_website(site):
            return f"программы «{name}» на этом компьютере нет, открываю веб-версию."
        if self.computer.open_website(name):
            return f"открываю {name}."
        self._had_problem = True
        return Reply(
            self._say(f"я не нашёл программу «{name}» на этом компьютере."),
            suggestions=[f"Загугли {name}"], phrase="nothing",
        )

    def _close_program(self, slots: dict, now: datetime) -> str:
        if not slots["name"]:
            raise ActionProblem("скажите, какую программу закрыть")
        if not self.computer.close_program(slots["name"]):
            raise ActionProblem(f"я не нашёл открытых окон программы «{slots['name']}»")
        return f"закрываю {slots['name']}."

    def _open_website(self, slots: dict, now: datetime) -> str | Reply:
        address = slots["address"]
        if not address:
            raise ActionProblem("скажите, какой сайт открыть")
        if self.computer.open_website(address):
            return f"открываю {address}."
        return self._open_program({"name": address}, now)

    def _search_web(self, slots: dict, now: datetime) -> str:
        if not slots["query"]:
            raise ActionProblem("скажите, что найти")
        self.memory.record_topics(slots["query"], now)
        self.computer.search_web(slots["query"])
        return f"ищу «{slots['query']}»."

    def _get_weather(self, slots: dict, now: datetime) -> str:
        city = slots["city"] or self.memory.get_single_fact("city")
        if not city:
            raise ActionProblem("скажите, в каком вы городе, например «я живу в Минске»")
        return f"{self.computer.get_weather(city)}."

    def _set_volume(self, slots: dict, now: datetime) -> str:
        if slots["level"] is None:
            raise ActionProblem("назовите громкость от 0 до 100")
        self.computer.set_volume(slots["level"])
        return f"громкость {slots['level']}%."

    def _cancel(self, slots: dict, now: datetime) -> str:
        return "выключение отменено." if self.computer.cancel_shutdown() else "хорошо."

    # ---------- Дела и заметки ----------

    @staticmethod
    def describe_time(moment: datetime, now: datetime) -> str:
        """Называет время обычными словами: «сегодня в 18:30»."""
        if timedelta(0) <= moment - now < timedelta(minutes=1):
            return "меньше чем через минуту"
        days = (moment.date() - now.date()).days
        if days == 0:
            return f"сегодня в {moment:%H:%M}"
        if days == 1:
            return f"завтра в {moment:%H:%M}"
        return f"{moment.day} {MONTHS[moment.month - 1]} в {moment:%H:%M}"

    def _set_reminder(self, slots: dict, now: datetime) -> str | Reply:
        text = slots["text"] or "время вышло"
        if slots["when"] is None:
            self._wait_for("reminder_time", "set_reminder", text, {"text": text}, now)
            return Reply(
                self._say("когда напомнить?"),
                suggestions=["Через 10 минут", "Через час", "Завтра в 9 утра"],
            )
        return self._save_reminder(text, slots["when"], now)

    def _save_reminder(self, text: str, when: datetime, now: datetime) -> Reply:
        self.memory.add_reminder(text, when)
        return Reply(
            self._say(f"напомню {self.describe_time(when, now)}: {text}."), phrase="done"
        )

    def _list_reminders(self, slots: dict, now: datetime) -> str:
        reminders = self.memory.list_reminders()
        if not reminders:
            return "напоминаний нет."
        items = [
            f"{self.describe_time(item.due_at, now)}: {item.text}"
            for item in reminders[:MAX_SPOKEN_ITEMS]
        ]
        return "; ".join(items) + self._describe_rest(len(reminders))

    def _add_note(self, slots: dict, now: datetime) -> str:
        if not slots["text"]:
            raise ActionProblem("скажите, что записать")
        self.memory.add_note(slots["text"], now)
        return f"записал: {slots['text']}."

    def _list_notes(self, slots: dict, now: datetime) -> str:
        notes = self.memory.list_notes()
        if not notes:
            return "заметок пока нет."
        texts = "; ".join(note.text for note in notes[:MAX_SPOKEN_ITEMS])
        return texts + self._describe_rest(len(notes))

    @staticmethod
    def _describe_rest(total: int) -> str:
        hidden = total - MAX_SPOKEN_ITEMS
        return f". И ещё {hidden}, они на вкладке «Дела»." if hidden > 0 else "."

    # ---------- Память ----------

    def _remember_fact(self, slots: dict, now: datetime) -> str | Reply:
        text = slots["fact"]
        if not text:
            raise ActionProblem("скажите, что запомнить")
        facts = find_facts(text) or [("other", text)]
        return self._save_facts(text, facts, now)

    @staticmethod
    def describe_fact(kind: str, text: str) -> str:
        """Превращает сохранённый факт в понятную фразу."""
        # Старые записи могли сохранить город как сказан: «Липецке».
        return FACT_TITLES.get(kind, "{}").format(to_nominative(text) if kind == "city" else text)

    def _recall_facts(self, slots: dict, now: datetime) -> str:
        facts = [self.describe_fact(fact.kind, fact.text) for fact in self.memory.list_facts()]
        interests = [interest.title for interest in self.memory.list_interests(MAX_SPOKEN_ITEMS)]
        if not facts and not interests:
            return "пока ничего. Расскажите о себе, и я запомню."
        parts = []
        if facts:
            # Новые факты важнее старых, а полный список есть на вкладке «Память».
            parts.append("я помню: " + "; ".join(facts[-MAX_SPOKEN_ITEMS:]) + ".")
        if interests:
            start = "Вы" if parts else "вы"
            parts.append(f"{start} часто говорите на темы: {', '.join(interests)}.")
        return " ".join(parts)

    def _forget_fact(self, slots: dict, now: datetime) -> str:
        if not slots["query"]:
            raise ActionProblem("скажите, что забыть, или удалите это на вкладке «Память»")
        facts = self.memory.search_facts(slots["query"])
        removed_topics = self.memory.delete_topics(slots["query"])
        for fact in facts:
            self.memory.delete_fact(fact.id)
        if not facts and not removed_topics:
            raise ActionProblem("в памяти ничего об этом нет")
        return "забыл."
