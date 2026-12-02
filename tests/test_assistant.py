"""Проверки поведения Джарвиса целиком: от фразы до ответа."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.actions.office_documents import DocumentResult
from app.assistant import Assistant
from app.memory.memory_store import MemoryStore
from app.understanding.intent_model import IntentModel
from app.understanding.training_phrases import TRAINING_PHRASES

NOW = datetime(2026, 11, 29, 15, 0)


class FakeComputer:
    """Записывает действия, чтобы тесты ничего не меняли на компьютере."""

    def __init__(self):
        self.calls = []
        self.has_powerpoint = True
        self.known_programs = {"блокнот": "Блокнот", "стим": "Steam"}

    def open_program(self, name):
        self.calls.append(("open_program", name))
        return self.known_programs.get(name)

    def create_presentation(self, slides):
        self.calls.append(("create_presentation", slides))
        program = "PowerPoint" if self.has_powerpoint else None
        return DocumentResult(Path("C:/Документы/Привет.pptx"), program)

    def list_recent_files(self):
        return []

    def list_other_recent_files(self):
        return []

    def __getattr__(self, name):
        def record(*args):
            self.calls.append((name, *args))
            return None
        return record


@pytest.fixture(scope="session")
def base_model():
    model = IntentModel()
    model.train(TRAINING_PHRASES)
    return model


@pytest.fixture
def make_assistant(tmp_path, base_model):
    stores = []

    def make(brain=None):
        memory = MemoryStore(tmp_path / f"memory{len(stores)}.db")
        stores.append(memory)
        clock = {"now": NOW}
        assistant = Assistant(
            memory, base_model, FakeComputer(), get_brain=lambda: brain,
            get_time=lambda: clock["now"], on_example_learned=lambda: None,
        )
        assistant.test_clock = clock
        return assistant

    yield make
    for memory in stores:
        memory.close()


def test_main_request_creates_presentation(make_assistant):
    jarvis = make_assistant()
    reply = jarvis.handle("Джарвис, создай презентацию с одним слайдом, где написано привет")
    name, slides = jarvis.computer.calls[0]
    assert name == "create_presentation"
    assert [slide.title for slide in slides] == ["привет"]
    assert reply.text.startswith("Сэр,") and "PowerPoint" in reply.text


def test_missing_presentation_program_is_reported(make_assistant):
    jarvis = make_assistant()
    jarvis.computer.has_powerpoint = False
    reply = jarvis.handle("создай презентацию где написано привет")
    assert "не нашёл" in reply.text and "Привет.pptx" in reply.text


def test_missing_program_is_reported(make_assistant):
    jarvis = make_assistant()
    assert "не нашёл" in jarvis.handle("открой фотошоп").text


def test_only_name_gets_short_answer(make_assistant):
    assert make_assistant().handle("Джарвис").text == "Да, сэр?"


def test_several_commands_run_in_order(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("открой блокнот и сделай звук потише")
    assert [call[0] for call in jarvis.computer.calls] == ["open_program", "change_volume"]


@pytest.mark.parametrize("phrase", [
    "создать презентацию с одним слайдов где написано",
    "создай презентацию с текстом",
])
def test_missing_slide_text_is_asked(make_assistant, phrase):
    jarvis = make_assistant()
    reply = jarvis.handle(phrase)
    assert "что написать" in reply.text and reply.expects_answer
    assert jarvis.computer.calls == []
    jarvis.handle("привет")
    assert [slide.title for slide in jarvis.computer.calls[0][1]] == ["привет"]


def test_short_answer_can_be_slide_text(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("создай презентацию где написано")
    jarvis.handle("да")
    assert jarvis.computer.calls[0][1][0].title == "да"


def test_missing_slide_text_can_be_cancelled(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("создай презентацию где написано")
    jarvis.handle("отмена")
    assert jarvis.computer.calls == []


def test_empty_presentation_can_still_be_created(make_assistant):
    jarvis = make_assistant()
    assert not jarvis.handle("создай презентацию").expects_answer
    assert jarvis.computer.calls[0][0] == "create_presentation"


# ---------- Опасные действия ----------

def test_shutdown_needs_confirmation(make_assistant):
    jarvis = make_assistant()
    reply = jarvis.handle("выключи компьютер")
    assert reply.needs_confirmation and jarvis.computer.calls == []
    jarvis.handle("да")
    assert jarvis.computer.calls == [("shutdown",)]


def test_shutdown_can_be_refused(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("выключи компьютер")
    jarvis.handle("нет")
    jarvis.handle("да")
    assert jarvis.computer.calls == []


def test_old_confirmation_expires(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("выключи компьютер")
    jarvis.test_clock["now"] = NOW + timedelta(minutes=2)
    jarvis.handle("да")
    assert jarvis.computer.calls == []


def test_dangerous_action_in_custom_command_needs_confirmation(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("когда я говорю спокойной ночи, выключи компьютер")
    assert jarvis.handle("спокойной ночи").needs_confirmation
    assert jarvis.computer.calls == []


# ---------- Обучение и память ----------

def test_name_is_remembered(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("меня зовут Саша")
    assert "Саша" in jarvis.handle("что ты обо мне знаешь").text


def test_form_of_address_can_be_changed(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("называй меня капитан")
    assert jarvis.handle("сколько будет 2 плюс 2").text.startswith("Капитан,")


def test_saved_fact_answers_later_question(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("запомни что контрольная по физике будет в пятницу")
    assert "пятницу" in jarvis.handle("когда у меня контрольная по физике").text


def test_forgotten_fact_is_not_mentioned(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("я люблю астрономию")
    jarvis.handle("забудь про астрономию")
    assert "астроном" not in jarvis.handle("что ты обо мне знаешь").text


def test_talking_about_topic_is_remembered(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("почему черные дыры такие огромные")
    jarvis.handle("расскажи про черные дыры")
    titles = [interest.title for interest in jarvis.memory.list_interests()]
    assert "дыры" in titles


def test_custom_command_runs_all_steps(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("когда я говорю рабочий режим, открой блокнот и сделай звук потише")
    assert jarvis.computer.calls == []
    jarvis.handle("рабочий режим")
    assert [call[0] for call in jarvis.computer.calls] == ["open_program", "change_volume"]


def test_custom_command_works_without_comma_after_voice_input(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("когда я говорю игровой режим запусти стим")
    jarvis.handle("игровой режим")
    assert jarvis.computer.calls == [("open_program", "стим")]


def test_correction_teaches_new_meaning(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("погнали кодить")
    jarvis.handle("нет, я имел в виду открой блокнот")
    jarvis.computer.calls.clear()
    jarvis.handle("погнали кодить")
    assert jarvis.computer.calls == [("open_program", "блокнот")]


def test_custom_command_cannot_call_itself_forever(make_assistant):
    jarvis = make_assistant()
    jarvis.handle("когда я говорю открой стим, открой стим")
    jarvis.handle("открой стим")
    assert jarvis.computer.calls == [("open_program", "стим")]


# ---------- Напоминания и ошибки ----------

def test_reminder_is_saved_with_time(make_assistant):
    jarvis = make_assistant()
    reply = jarvis.handle("напомни через десять минут про чайник")
    reminder = jarvis.memory.list_reminders()[0]
    assert (reminder.text, reminder.due_at) == ("чайник", NOW + timedelta(minutes=10))
    assert "15:10" in reply.text


def test_very_soon_reminder_is_described_naturally(make_assistant):
    reply = make_assistant().handle("напомни через пять секунд про чайник")
    assert "меньше чем через минуту" in reply.text


def test_reminder_without_time_asks_for_it_and_continues(make_assistant):
    jarvis = make_assistant()
    reply = jarvis.handle("напомни позвонить маме")
    assert "когда" in reply.text.lower() and jarvis.memory.list_reminders() == []
    jarvis.handle("через час")
    reminder = jarvis.memory.list_reminders()[0]
    assert (reminder.text, reminder.due_at) == ("позвонить маме", NOW + timedelta(hours=1))


def test_failed_action_does_not_break_assistant(make_assistant):
    jarvis = make_assistant()

    def fail(name):
        raise OSError("нет доступа")

    jarvis.computer.open_program = fail
    assert "не получилось" in jarvis.handle("открой блокнот").text
    assert "4" in jarvis.handle("сколько будет 2 плюс 2").text


@pytest.mark.parametrize("phrase", ["Открой таймер для учёбы", "запусти таймер учебы", "помодоро"])
def test_study_timer_opens_inside_jarvis(make_assistant, phrase):
    # Раньше эта просьба искала программу Windows «таймер для учёбы» и падала.
    jarvis = make_assistant()
    reply = jarvis.handle(phrase)
    assert [call[0] for call in jarvis.computer.calls] == ["open_pomodoro"]
    assert "таймер для учёбы" in reply.text


@pytest.mark.parametrize("text, keeps_capital", [
    ("Юрий Алексеевич Гагарин — первый космонавт.", True),
    ("МКС летает на высоте 400 км.", True),
    ("Байкал — самое глубокое озеро. Воды Байкал хранит много.", True),
    ("Фотосинтез — это питание растений светом.", False),
    ("Получается 360.", False),
])
def test_names_at_the_start_keep_capital_letter(text, keeps_capital):
    from app.assistant import _starts_with_name
    assert _starts_with_name(text) is keeps_capital


@pytest.mark.parametrize(("phrase", "site"), [
    ("открой телеграм", "https://web.telegram.org/a/"),
    ("запусти ватсап", "https://web.whatsapp.com"),
    ("открой дискорд", "https://discord.com/app"),
])
def test_missing_messenger_opens_its_web_version(make_assistant, phrase, site):
    # На чужом компьютере мессенджера может не быть: тогда открывается его сайт.
    jarvis = make_assistant()
    opened = []
    jarvis.computer.open_website = lambda address: opened.append(address) or True
    reply = jarvis.handle(phrase)
    assert opened == [site]
    assert "веб-версию" in reply.text


def test_installed_program_does_not_open_web_version(make_assistant):
    jarvis = make_assistant()
    jarvis.computer.known_programs["телеграм"] = "Telegram"
    opened = []
    jarvis.computer.open_website = lambda address: opened.append(address) or True
    assert "Telegram" in jarvis.handle("открой телеграм").text
    assert opened == []
