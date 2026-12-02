"""Проверки того, что обычные вопросы не превращаются в команды."""

from datetime import datetime
from unittest.mock import MagicMock

import pytest

from app.assistant import Assistant
from app.assistant_rules import SUM_REQUEST
from app.brain.cloud_brain import BrainError
from app.memory.memory_store import MemoryStore
from app.understanding.command_parser import split_commands
from app.understanding.intent_rules import fits_intent
from app.understanding.model_trainer import ModelTrainer
from app.understanding.text_tools import normalize_text
from app.understanding.training_phrases import TRAINING_PHRASES

NOW = datetime(2026, 11, 30, 12)

# Это вопросы для ИИ, хотя в них есть слова из команд.
QUESTIONS = """
Сколько планет в Солнечной системе?
Что такое операционная система?
Как устроена нервная система человека?
Что такое система уравнений?
Какая кровеносная система у рыб?
Расскажи про политическую систему Древнего Рима
Что такое память человека?
Как улучшить память?
Как работает процессор?
Что такое оперативная память?
Как работает аккумулятор?
Сколько заряда у электрона?
Какой заряд у протона?
Что такое погода и климат?
Почему меняется погода?
Какая погода бывает на Марсе?
Какая погода была в 1812 году?
Что такое напоминание?
Что такое заметка?
Какой сейчас век?
Сколько времени летит ракета до Луны?
Сколько времени нужно варить яйцо?
Какая дата рождения Пушкина?
Какого числа день космонавтики?
В каком году началась Великая Отечественная война?
Когда был основан Липецк?
Какое сегодня праздники в мире?
Какой сегодня праздник?
Сколько дней в году?
Сколько дней до Нового года?
Что такое громкость звука?
Что такое звук?
Почему звук не распространяется в вакууме?
Как выключить боль в голове?
Почему выключается компьютер?
Как перезагрузить роутер?
Как заблокировать человека в интернете?
Сколько весит слон?
Сколько стоит iPhone?
Сколько людей живёт на Земле?
Сколько ног у паука?
Сколько костей у человека?
Посчитай, сколько букв в слове молоко
Что можно сделать из бумаги?
Что умеют дельфины?
Кто ты по знаку зодиака?
Кто такой Гагарин?
Кто написал Войну и мир?
Почему небо голубое?
Что тяжелее: килограмм ваты или железа?
Расскажи анекдот про школу
Расскажи сказку
Придумай шутку про кота
Как дела у экономики России?
Как дела с космосом?
Спасибо за помощь, а теперь объясни дроби
Привет, объясни теорему Пифагора
Что значит слово привет?
Что такое музыка барокко?
Кто написал музыку к Лебединому озеру?
Что такое пауза в музыке?
Следующий президент США кто?
Какой следующий элемент после гелия?
Предыдущий царь до Петра Первого
Отмена крепостного права когда была?
Что такое отмена крепостного права?
Стоп-кадр это что?
Что такое блокировка генов?
Экран из чего сделан?
Снимок чёрной дыры когда сделали?
Открой тайну египетских пирамид
Найди ошибку в предложении: я пошол в школу
Найди корень уравнения x+5=10
Найди площадь круга с радиусом 5
Найди слово, которое рифмуется с котом
Создай рассказ про осень
Создай план сочинения
Напомни, кто такой Ломоносов
Напомни теорему Виета
Напомни мне правила деления дробей
Запиши формулу воды
Запиши уравнение реакции горения метана
Запомни стихотворение и расскажи его
Поставь ударение в слове звонит
Включи воображение и придумай героя
Покажи пример деления столбиком
Сделай вывод по теме фотосинтез
Сделай разбор предложения: кот спит
Убавь сложность объяснения
Скажи, что тише: шёпот или ветер
Забудь прошлый вопрос и объясни гравитацию
Что ты знаешь о космосе?
Что ты помнишь о Петре Первом?
Переведи слово погода на английский
Как будет время по-английски?
Что такое часы пик?
Какой час считается ранним?
Что такое список литературы?
Какие есть виды памяти компьютера?
Диск Земли или шар?
Что такое жёсткий диск?
Сверни горы это что значит?
Компьютерная программа это что?
Что такое презентация?
Как сделать хорошую презентацию?
Что такое документ?
Как написать документ правильно?
Сайт это что такое?
Как создать сайт?
Как открыть бизнес?
Как закрыть вклад?
""".strip().splitlines()

# Эти фразы не должны выключить или перезагрузить компьютер.
NOT_POWER_COMMANDS = """
Почему выключается компьютер?
Как выключить компьютер?
Как перезагрузить роутер?
Как перезагрузить компьютер через командную строку?
Почему компьютер перезагружается?
Что будет, если выключить компьютер?
Не выключай компьютер
Не надо перезагружать компьютер
Выключи компьютер через час
Выключи компьютер, когда докачается фильм
Если сядет батарея, выключи компьютер
Можно ли выключить компьютер?
Надо ли выключать компьютер на ночь?
Напиши рассказ о том, как я выключил компьютер
Переведи фразу выключи компьютер
Что значит перезагрузка системы?
Расскажи про перезагрузку
Кто придумал выключение компьютера?
Выключи свет
Перезагрузи роутер
Завершил работу над проектом
Выключи компьютерную игру
""".strip().splitlines()

POWER_COMMANDS = [
    ("Выключи компьютер", "shutdown"), ("Джарвис, выключи, пожалуйста, компьютер", ""),
    ("Спасибо, выключи компьютер", "shutdown"),
    ("Пожалуйста, выключи мой ноутбук", "shutdown"), ("Выключай комп сейчас", "shutdown"),
    ("Перезагрузи компьютер", "restart"), ("Сделай перезагрузку", "restart"),
]

LOCAL_COMMANDS = [
    ("Какая погода в Липецке?", "get_weather"), ("Сколько времени?", "tell_time"),
    ("Который час?", "tell_time"), ("Какое сегодня число?", "tell_date"),
    ("Проверь компьютер", "system_status"), ("Сколько заряда осталось?", "system_status"),
    ("Сколько будет 15% от 2480?", "calculate"), ("Сделай громче", "volume_up"),
    ("Открой калькулятор", "open_program"), ("Следующий трек", "next_track"),
    ("Напомни через 10 минут позвонить маме", "set_reminder"),
    ("Сделай скриншот", "take_screenshot"),
]


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    folder = tmp_path_factory.mktemp("model")
    memory = MemoryStore(folder / "memory.db")
    yield ModelTrainer(memory, folder / "model.npz").load_or_train()
    memory.close()


@pytest.fixture
def memory(tmp_path):
    store = MemoryStore(tmp_path / "memory.db")
    yield store
    store.close()


class LostBrain:
    """ИИ без связи."""

    is_private = True

    def chat(self, messages, tools):
        raise BrainError("нет связи")


def is_handled_locally(assistant: Assistant, phrase: str) -> bool:
    prediction = assistant.model.predict(phrase)
    commands = split_commands(phrase)
    return assistant._is_instant(prediction, phrase) or all(
        assistant._is_local(command, NOW) for command in commands
    )


def test_rules_accept_every_training_phrase():
    rejected = [
        (intent, phrase) for intent, phrases in TRAINING_PHRASES.items()
        for phrase in phrases if not fits_intent(intent, normalize_text(phrase))
    ]
    assert rejected == []


@pytest.mark.parametrize("question", QUESTIONS)
def test_question_goes_to_ai(model, memory, question):
    assistant = Assistant(memory, model, MagicMock(), lambda: None)
    assert not is_handled_locally(assistant, question)


@pytest.mark.parametrize(("command", "intent"), LOCAL_COMMANDS)
def test_simple_command_still_needs_no_ai(model, memory, command, intent):
    assistant = Assistant(memory, model, MagicMock(), lambda: None)
    assert model.predict(command).intent == intent
    assert is_handled_locally(assistant, command)


@pytest.mark.parametrize("brain", [None, LostBrain()], ids=["no_ai", "lost_connection"])
@pytest.mark.parametrize("phrase", NOT_POWER_COMMANDS)
def test_question_never_turns_computer_off(model, memory, phrase, brain):
    # Самый опасный случай: Джарвису разрешено всё, а ИИ не может помочь.
    computer = MagicMock()
    assistant = Assistant(memory, model, computer, lambda: brain, lambda: NOW,
                          get_permissions=lambda: "allow")
    assistant.handle(phrase)
    computer.shutdown.assert_not_called()
    computer.restart.assert_not_called()


@pytest.mark.parametrize(("phrase", "intent"), POWER_COMMANDS)
def test_direct_power_command_works(model, memory, phrase, intent):
    computer = MagicMock()
    assistant = Assistant(memory, model, computer, lambda: None, lambda: NOW,
                          get_permissions=lambda: "allow")
    assistant.handle(phrase)
    called = computer.shutdown.called, computer.restart.called
    expected = {"shutdown": (True, False), "restart": (False, True)}
    # Слова в середине команды лучше уточнить, чем выключить компьютер по ошибке.
    assert called == expected.get(intent, (False, False))


@pytest.mark.parametrize("phrase", [
    "Открой мне секрет успеха", "Закрой тему дробей примером", "Запусти мысль о будущем",
])
def test_failed_local_command_is_passed_to_ai(model, memory, phrase):
    computer = MagicMock()
    computer.open_program.return_value = None
    computer.open_website.return_value = False
    computer.close_program.return_value = 0
    asked = []

    class Brain:
        is_private = True

        def chat(self, messages, tools):
            asked.append(messages[-1]["content"])
            return {"role": "assistant", "content": "Ответ ИИ."}

    brain = Brain()
    reply = Assistant(memory, model, computer, lambda: brain, lambda: NOW).handle(phrase)
    assert asked == [phrase] and "ответ ии" in reply.text.lower()


@pytest.mark.parametrize(("phrase", "answer"), [
    ("Сколько будет 2+2?", "4"), ("2+2", "4"), ("Посчитай 15 * 3", "45"),
    ("(5 + 3) * 2 =", "16"), ("10 - 4/2", "8"),
    ("Сколько будет корень из двух?", "1,414"),
])
def test_simple_sum_works_without_ai(model, memory, phrase, answer):
    reply = Assistant(memory, model, MagicMock(), lambda: None, lambda: NOW).handle(phrase)
    assert answer in reply.text


@pytest.mark.parametrize("text", ["5", "Привет 2+2 это что?", "2 яблока + 3 груши", "8-800", ""])
def test_only_sums_are_calculated_at_once(text):
    match = SUM_REQUEST.fullmatch(text)
    # Номер вроде «8-800» тоже похож на пример, и это не опасно.
    assert (match is None) == (text != "8-800")
