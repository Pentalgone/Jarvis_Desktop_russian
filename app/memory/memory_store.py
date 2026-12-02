"""Долговременная память Джарвиса. Все данные хранятся только на этом компьютере."""

import json
import re
import sqlite3
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.memory.word_roots import meaningful_roots, meaningful_words, word_root
from app.understanding.text_tools import normalize_text

# У человека одно имя, город и обращение, поэтому новое значение заменяет старое.
SINGLE_FACT_KINDS = {"name", "city", "address"}
OPPOSITE_KINDS = {"like": "dislike", "dislike": "like"}

MIN_INTEREST_COUNT = 2
# В командах вроде «добавь слайд про вулканы» о теме говорят только слова после предлога.
ACTION_START = re.compile(
    r"^(?:(?:джарвис|пожалуйста|давай|а|и|теперь|потом)[\s,]+)*"
    r"(?:открой|запусти|закрой|включи|выключи|сделай|создай|найди|загугли|поищи|поставь|покажи|"
    r"посчитай|напомни|запиши|добавь|удали|убери|собери|замени|смени|поменяй|измени|исправь|"
    r"вырежи|обрежь|извлеки|соедини|объедини|нарисуй|построй|переведи|подготовь|напиши|"
    r"посмотри|прочитай|отправь|сохрани|скопируй|перемести|переименуй|выбери|заблокируй)\b",
    re.IGNORECASE,
)
TOPIC_START = re.compile(r"\b(?:про|обо?|о|на\s+тему|по\s+теме)\s+(?P<topic>.+)", re.IGNORECASE)
MIN_HABIT_DAYS = 3
HABIT_PERIOD_DAYS = 30
MAX_STORED_MESSAGES = 1000
REPEAT_TITLES = {"daily": "каждый день", "weekdays": "по будням", "weekly": "каждую неделю"}
REPEAT_DAYS = {"daily": 1, "weekdays": 1, "weekly": 7}
SATURDAY = 5
# За сколько дней считать расходы. None — за всё время.
EXPENSE_PERIODS = {"today": 1, "week": 7, "month": 30, "all": None}

SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL,
    normalized TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(kind, normalized));
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, author TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS topics (
    root TEXT PRIMARY KEY, title TEXT NOT NULL, count INTEGER NOT NULL, last_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS examples (phrase TEXT PRIMARY KEY, intent TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS custom_commands (
    phrase TEXT PRIMARY KEY, title TEXT NOT NULL, actions TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY, command TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY, text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY, text TEXT NOT NULL, due_at TEXT NOT NULL,
    repeat TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY, text TEXT NOT NULL, is_done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, author TEXT NOT NULL, text TEXT NOT NULL,
    extra TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chat_messages_by_chat ON chat_messages (chat_id, id);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY, kopecks INTEGER NOT NULL, category TEXT NOT NULL,
    note TEXT NOT NULL, created_at TEXT NOT NULL);
"""
PERSONAL_TABLES = (
    "facts", "messages", "topics", "examples", "custom_commands", "actions", "notes", "reminders",
    "tasks", "expenses", "chats", "chat_messages",
)
MAX_CHAT_TITLE = 60
MAX_CHAT_MESSAGES = 2000


@dataclass(frozen=True)
class Fact:
    """Факт о пользователе."""

    id: int
    kind: str
    text: str


@dataclass(frozen=True)
class Interest:
    """Тема, о которой пользователь говорит часто."""

    title: str
    count: int


@dataclass(frozen=True)
class Note:
    """Заметка."""

    id: int
    text: str
    created_at: datetime


@dataclass(frozen=True)
class Reminder:
    """Напоминание. Оно может повторяться."""

    id: int
    text: str
    due_at: datetime
    # Как часто повторять. Пустая строка — напомнить один раз.
    repeat: str = ""


@dataclass(frozen=True)
class Task:
    """Пункт списка дел."""

    id: int
    text: str
    is_done: bool


def next_time(due_at: datetime, repeat: str, now: datetime) -> datetime:
    """Находит следующее время. Пропущенные повторы не накапливаются."""
    moment = due_at
    while moment <= now or (repeat == "weekdays" and moment.weekday() >= SATURDAY):
        moment += timedelta(days=REPEAT_DAYS[repeat])
    return moment


class MemoryStore:
    """Хранит всё, чему Джарвис научился у пользователя."""

    def __init__(self, path: Path) -> None:
        # К памяти обращаются окно, микрофон и напоминания из разных потоков,
        # поэтому каждую операцию защищает общая блокировка.
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(path, check_same_thread=False)
        with self._lock, self._connection:
            self._connection.executescript(SCHEMA)
            # В памяти, созданной старой версией, этого столбца ещё нет.
            columns = {row[1] for row in self._connection.execute("PRAGMA table_info(reminders)")}
            if "repeat" not in columns:
                self._connection.execute(
                    "ALTER TABLE reminders ADD COLUMN repeat TEXT NOT NULL DEFAULT ''"
                )

    def close(self) -> None:
        """Закрывает базу данных."""
        with self._lock:
            self._connection.close()

    def _write(self, query: str, values: tuple = ()) -> int:
        with self._lock, self._connection:
            return self._connection.execute(query, values).rowcount

    def _read(self, query: str, values: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._connection.execute(query, values).fetchall()

    # ---------- Факты ----------

    def add_fact(self, kind: str, text: str, now: datetime) -> bool:
        """Сохраняет факт. Вернёт False, если он уже известен."""
        normalized = normalize_text(text)
        if not normalized:
            return False
        with self._lock, self._connection:
            if kind in SINGLE_FACT_KINDS:
                self._connection.execute(
                    "DELETE FROM facts WHERE kind = ? AND normalized != ?", (kind, normalized)
                )
            if kind in OPPOSITE_KINDS:
                # Вкусы меняются: «не люблю кофе» отменяет прежнее «люблю кофе».
                self._connection.execute(
                    "DELETE FROM facts WHERE kind = ? AND normalized = ?",
                    (OPPOSITE_KINDS[kind], normalized),
                )
            cursor = self._connection.execute(
                "INSERT OR IGNORE INTO facts (kind, text, normalized, created_at) VALUES (?, ?, ?, ?)",
                (kind, text.strip(), normalized, now.isoformat()),
            )
            return cursor.rowcount > 0

    def list_facts(self) -> list[Fact]:
        """Возвращает все факты о пользователе."""
        return [Fact(*row) for row in self._read("SELECT id, kind, text FROM facts ORDER BY id")]

    def get_single_fact(self, kind: str) -> str | None:
        """Возвращает последний факт этого вида, например имя."""
        rows = self._read("SELECT text FROM facts WHERE kind = ? ORDER BY id DESC LIMIT 1", (kind,))
        return rows[0][0] if rows else None

    def search_facts(self, query: str, limit: int = 5) -> list[Fact]:
        """Находит факты с теми же основами слов, самые похожие идут первыми."""
        query_roots = meaningful_roots(query)
        scored = [(len(query_roots & meaningful_roots(fact.text)), fact) for fact in self.list_facts()]
        matches = [item for item in scored if item[0] > 0]
        matches.sort(key=lambda item: (item[0], item[1].id), reverse=True)
        return [fact for _, fact in matches[:limit]]

    def list_facts_with_dates(self) -> list[tuple[int, str, str, str]]:
        """Возвращает факты с датой, когда они появились: новые первыми."""
        return self._read("SELECT id, kind, text, created_at FROM facts ORDER BY id DESC")

    def edit_fact(self, fact_id: int, text: str) -> bool:
        """Меняет текст факта. Вернёт False, если такой факт уже есть."""
        normalized = normalize_text(text)
        if not normalized:
            return False
        with self._lock, self._connection:
            try:
                cursor = self._connection.execute(
                    "UPDATE facts SET text = ?, normalized = ? WHERE id = ?",
                    (text.strip(), normalized, fact_id),
                )
            except sqlite3.IntegrityError:
                return False
            return cursor.rowcount > 0

    def delete_fact(self, fact_id: int) -> None:
        """Удаляет факт."""
        self._write("DELETE FROM facts WHERE id = ?", (fact_id,))

    # ---------- Разговор и интересы ----------

    def add_message(self, author: str, text: str, now: datetime) -> None:
        """Сохраняет сообщение и удаляет самые старые."""
        self._write(
            "INSERT INTO messages (author, text, created_at) VALUES (?, ?, ?)",
            (author, text, now.isoformat()),
        )
        self._write(
            "DELETE FROM messages WHERE id <= (SELECT MAX(id) FROM messages) - ?",
            (MAX_STORED_MESSAGES,),
        )

    def recent_messages(self, limit: int) -> list[tuple[str, str]]:
        """Возвращает последние сообщения в порядке разговора."""
        rows = self._read("SELECT author, text FROM messages ORDER BY id DESC LIMIT ?", (limit,))
        return rows[::-1]

    def search_messages(self, query: str, limit: int = 8) -> list[tuple[str, str]]:
        """Находит прошлые сообщения, в которых есть все важные слова запроса."""
        roots = meaningful_roots(query)
        if not roots:
            return []
        rows = self._read("SELECT author, text FROM messages ORDER BY id DESC")
        found = [row for row in rows if roots <= meaningful_roots(row[1])]
        return found[:limit][::-1]

    def record_topics(self, text: str, now: datetime) -> None:
        """Запоминает темы фразы. Повторы внутри одной фразы считаются один раз."""
        if ACTION_START.match(text.strip()):
            topic = TOPIC_START.search(text)
            if topic is None:
                return
            text = topic["topic"]
        titles = {word_root(word): word for word in reversed(meaningful_words(text))}
        for root, title in titles.items():
            # Самая короткая форма слова обычно ближе всего к словарной: «космос».
            self._write(
                "INSERT INTO topics (root, title, count, last_at) VALUES (?, ?, 1, ?) "
                "ON CONFLICT(root) DO UPDATE SET count = count + 1, last_at = excluded.last_at, "
                "title = CASE WHEN length(excluded.title) < length(title) "
                "THEN excluded.title ELSE title END",
                (root, title, now.isoformat()),
            )

    def list_interests(self, limit: int = 12, min_count: int = MIN_INTEREST_COUNT) -> list[Interest]:
        """Возвращает частые темы, самые частые идут первыми."""
        rows = self._read(
            "SELECT title, count FROM topics WHERE count >= ? "
            "ORDER BY count DESC, last_at DESC LIMIT ?",
            (min_count, limit),
        )
        return [Interest(*row) for row in rows]

    def delete_topics(self, query: str) -> int:
        """Забывает темы из фразы и возвращает, сколько их было."""
        return sum(
            self._write("DELETE FROM topics WHERE root = ?", (root,))
            for root in meaningful_roots(query)
        )

    # ---------- Обучение на поправках и личные команды ----------

    def add_example(self, phrase: str, intent: str) -> None:
        """Запоминает, что означает фраза."""
        self._write(
            "INSERT OR REPLACE INTO examples (phrase, intent) VALUES (?, ?)",
            (normalize_text(phrase), intent),
        )

    def list_examples(self) -> list[tuple[str, str]]:
        """Возвращает фразы, которым научил пользователь."""
        return self._read("SELECT phrase, intent FROM examples ORDER BY phrase")

    def save_custom_command(self, title: str, actions: str) -> None:
        """Сохраняет команду пользователя или заменяет прежнюю."""
        self._write(
            "INSERT OR REPLACE INTO custom_commands (phrase, title, actions) VALUES (?, ?, ?)",
            (normalize_text(title), title.strip(), actions.strip()),
        )

    def find_custom_command(self, phrase: str) -> str | None:
        """Возвращает действия для фразы, если пользователь их задал."""
        rows = self._read(
            "SELECT actions FROM custom_commands WHERE phrase = ?", (normalize_text(phrase),)
        )
        return rows[0][0] if rows else None

    def list_custom_commands(self) -> list[tuple[str, str]]:
        """Возвращает все команды пользователя."""
        return self._read("SELECT title, actions FROM custom_commands ORDER BY title")

    def delete_custom_command(self, title: str) -> None:
        """Удаляет команду пользователя."""
        self._write("DELETE FROM custom_commands WHERE phrase = ?", (normalize_text(title),))

    # ---------- Привычки ----------

    def record_action(self, command: str, now: datetime) -> None:
        """Запоминает действие для поиска привычек и удаляет старые записи."""
        self._write(
            "INSERT INTO actions (command, created_at) VALUES (?, ?)",
            (normalize_text(command), now.isoformat()),
        )
        oldest = (now - timedelta(days=HABIT_PERIOD_DAYS)).isoformat()
        self._write("DELETE FROM actions WHERE created_at < ?", (oldest,))

    def suggest_habits(self, now: datetime, limit: int = 3) -> list[str]:
        """Возвращает команды, которые в это время дают хотя бы в три разных дня."""
        days_by_command: dict[str, set] = defaultdict(set)
        for command, created_at in self._read("SELECT command, created_at FROM actions"):
            moment = datetime.fromisoformat(created_at)
            hour_gap = abs(moment.hour - now.hour)
            # Часы идут по кругу: между 23:00 и 00:00 всего один час.
            if min(hour_gap, 24 - hour_gap) <= 1:
                days_by_command[command].add(moment.date())
        habits = [
            (len(days), command)
            for command, days in days_by_command.items() if len(days) >= MIN_HABIT_DAYS
        ]
        return [command for _, command in sorted(habits, reverse=True)[:limit]]

    # ---------- Заметки и напоминания ----------

    def add_note(self, text: str, now: datetime) -> None:
        """Сохраняет заметку."""
        self._write("INSERT INTO notes (text, created_at) VALUES (?, ?)", (text, now.isoformat()))

    def list_notes(self) -> list[Note]:
        """Возвращает заметки, новые идут первыми."""
        rows = self._read("SELECT id, text, created_at FROM notes ORDER BY id DESC")
        return [Note(row[0], row[1], datetime.fromisoformat(row[2])) for row in rows]

    def delete_note(self, note_id: int) -> None:
        """Удаляет заметку."""
        self._write("DELETE FROM notes WHERE id = ?", (note_id,))

    def add_reminder(self, text: str, due_at: datetime, repeat: str = "") -> None:
        """Сохраняет напоминание, при необходимости повторяющееся."""
        self._write(
            "INSERT INTO reminders (text, due_at, repeat) VALUES (?, ?, ?)",
            (text, due_at.isoformat(), repeat),
        )

    def list_reminders(self) -> list[Reminder]:
        """Возвращает напоминания, ближайшие идут первыми."""
        rows = self._read("SELECT id, text, due_at, repeat FROM reminders ORDER BY due_at")
        return [
            Reminder(row[0], row[1], datetime.fromisoformat(row[2]), row[3]) for row in rows
        ]

    def take_due_reminders(self, now: datetime) -> list[Reminder]:
        """Возвращает наступившие напоминания. Разовые удаляет, остальные переносит."""
        with self._lock:
            due = [item for item in self.list_reminders() if item.due_at <= now]
            for reminder in due:
                if reminder.repeat in REPEAT_DAYS:
                    moment = next_time(reminder.due_at, reminder.repeat, now)
                    self._write("UPDATE reminders SET due_at = ? WHERE id = ?",
                                (moment.isoformat(), reminder.id))
                else:
                    self.delete_reminder(reminder.id)
            return due

    def delete_reminder(self, reminder_id: int) -> None:
        """Удаляет напоминание."""
        self._write("DELETE FROM reminders WHERE id = ?", (reminder_id,))

    # ---------- Список дел и расходы ----------

    def add_task(self, text: str, now: datetime) -> None:
        """Добавляет дело в список."""
        self._write("INSERT INTO tasks (text, created_at) VALUES (?, ?)", (text, now.isoformat()))

    def list_tasks(self) -> list[Task]:
        """Сначала идут невыполненные дела."""
        rows = self._read("SELECT id, text, is_done FROM tasks ORDER BY is_done, id")
        return [Task(row[0], row[1], bool(row[2])) for row in rows]

    def set_task_done(self, task_id: int, is_done: bool) -> bool:
        """Возвращает False, если такого дела нет."""
        return self._write(
            "UPDATE tasks SET is_done = ? WHERE id = ?", (int(is_done), task_id)) > 0

    def delete_task(self, task_id: int) -> None:
        """Удаляет дело из списка."""
        self._write("DELETE FROM tasks WHERE id = ?", (task_id,))

    def add_expense(self, amount: float, category: str, note: str, now: datetime) -> None:
        """Сохраняет расход."""
        # Храним копейки целым числом: у дробных чисел накапливается ошибка.
        self._write(
            "INSERT INTO expenses (kopecks, category, note, created_at) VALUES (?, ?, ?, ?)",
            (round(amount * 100), category, note, now.isoformat()),
        )

    def sum_expenses(self, period: str, now: datetime) -> dict[str, float]:
        """Складывает расходы по категориям, самые большие идут первыми."""
        days = EXPENSE_PERIODS[period]
        start = ""
        if days:
            # Сегодняшний день тоже считается, поэтому вычитаем на один меньше.
            first_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
            start = (first_day - timedelta(days=days - 1)).isoformat()
        rows = self._read(
            "SELECT category, SUM(kopecks) AS total FROM expenses WHERE created_at >= ? "
            "GROUP BY category ORDER BY total DESC", (start,),
        )
        return {category: total / 100 for category, total in rows}

    # ---------- Чаты ----------

    def create_chat(self, now: datetime) -> int:
        """Создаёт пустой чат и возвращает его номер."""
        with self._lock, self._connection:
            cursor = self._connection.execute(
                "INSERT INTO chats (title, created_at, updated_at) VALUES ('', ?, ?)",
                (now.isoformat(), now.isoformat()),
            )
            return int(cursor.lastrowid)

    def add_chat_message(
        self, chat_id: int, author: str, text: str, extra: dict, now: datetime
    ) -> None:
        """Сохраняет сообщение. Первая фраза пользователя становится названием чата."""
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO chat_messages (chat_id, author, text, extra, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (chat_id, author, text, json.dumps(extra, ensure_ascii=False), now.isoformat()),
            )
            self._connection.execute(
                "UPDATE chats SET updated_at = ?, title = CASE WHEN title = '' AND ? = 'user' "
                "THEN ? ELSE title END WHERE id = ?",
                (now.isoformat(), author, " ".join(text.split())[:MAX_CHAT_TITLE], chat_id),
            )
            # Очень длинный чат обрезается с начала, чтобы база не росла без конца.
            self._connection.execute(
                "DELETE FROM chat_messages WHERE chat_id = ? AND id NOT IN (SELECT id FROM "
                "chat_messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?)",
                (chat_id, chat_id, MAX_CHAT_MESSAGES),
            )

    def list_chats(self, limit: int = 200) -> list[dict[str, Any]]:
        """Возвращает чаты: последний изменённый первым, с числом сообщений и началом последнего."""
        rows = self._read(
            "SELECT chats.id, chats.title, chats.updated_at, COUNT(chat_messages.id), "
            "(SELECT text FROM chat_messages WHERE chat_id = chats.id ORDER BY id DESC LIMIT 1) "
            "FROM chats LEFT JOIN chat_messages ON chat_messages.chat_id = chats.id "
            "GROUP BY chats.id HAVING COUNT(chat_messages.id) > 0 "
            "ORDER BY chats.updated_at DESC, chats.id DESC LIMIT ?", (limit,),
        )
        return [
            {"id": chat_id, "title": title or "Новый чат", "updated": updated, "count": count,
             "preview": " ".join((last or "").split())[:90]}
            for chat_id, title, updated, count, last in rows
        ]

    def get_chat_messages(self, chat_id: int, limit: int = MAX_CHAT_MESSAGES) -> list[dict]:
        """Возвращает сообщения чата по порядку."""
        rows = self._read(
            "SELECT author, text, extra, created_at FROM chat_messages WHERE chat_id = ? "
            "ORDER BY id DESC LIMIT ?", (chat_id, limit),
        )
        messages = []
        for author, text, extra, created_at in reversed(rows):
            try:
                details = json.loads(extra)
            except ValueError:
                details = {}
            messages.append({"author": author, "text": text, "extra": details, "time": created_at})
        return messages

    def has_chat(self, chat_id: int) -> bool:
        """Есть ли такой чат."""
        return bool(self._read("SELECT 1 FROM chats WHERE id = ?", (chat_id,)))

    def rename_chat(self, chat_id: int, title: str) -> None:
        """Меняет название чата."""
        self._write("UPDATE chats SET title = ? WHERE id = ?",
                    (" ".join(title.split())[:MAX_CHAT_TITLE], chat_id))

    def delete_chat(self, chat_id: int) -> None:
        """Удаляет чат вместе с сообщениями."""
        with self._lock, self._connection:
            self._connection.execute("DELETE FROM chat_messages WHERE chat_id = ?", (chat_id,))
            self._connection.execute("DELETE FROM chats WHERE id = ?", (chat_id,))

    def latest_chat_id(self) -> int | None:
        """Номер последнего чата, в котором есть сообщения."""
        chats = self.list_chats(1)
        return chats[0]["id"] if chats else None

    def count_chat_messages(self) -> int:
        """Сколько всего сообщений во всех чатах."""
        return self._read("SELECT COUNT(*) FROM chat_messages")[0][0]

    # ---------- Очистка ----------

    def erase_all(self) -> None:
        """Стирает все личные данные и освобождает место в файле."""
        with self._lock:
            with self._connection:
                for table in PERSONAL_TABLES:
                    self._connection.execute(f"DELETE FROM {table}")
            # После удаления строк текст ещё остаётся внутри файла. VACUUM
            # собирает файл заново, и удалённых данных в нём уже нет.
            self._connection.execute("VACUUM")
