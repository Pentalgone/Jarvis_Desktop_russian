"""Проверки общих правил: не угадывать, не скрывать сбои и беречь личные данные."""

import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import numpy as np
import pytest

from app.assistant import Assistant
from app.brain.agent import Agent, Tool
from app.brain.cloud_brain import PROVIDERS, BrainError, CloudBrain, Provider
from app.brain.toolbox import create_tools
from app.memory.memory_store import MemoryStore
from app.settings import SettingsStore
from app.understanding.intent_model import IntentModel
from app.understanding.training_phrases import TRAINING_PHRASES
from app.voice.voices import VOICES, lower_pitch, shape_voice

NOW = datetime(2026, 11, 29, 15, 0)


class FakeComputer:
    def __init__(self):
        self.calls = []

    def list_recent_files(self):
        return []

    def list_other_recent_files(self):
        return []

    def __getattr__(self, name):
        def record(*args, **arguments):
            self.calls.append((name, *args, *arguments.values()))
            return SimpleNamespace(program="PowerPoint", path=SimpleNamespace(name="a.pptx"))
        return record


class FakeBrain:
    def __init__(self, *answers, is_private=True):
        self.answers, self.is_private, self.requests = list(answers), is_private, []

    def chat(self, messages, tools):
        self.requests.append((json.dumps(messages, ensure_ascii=False), tools))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return {"role": "assistant", "content": answer} if isinstance(answer, str) else answer


@pytest.fixture(scope="module")
def base_model():
    model = IntentModel()
    model.train(TRAINING_PHRASES)
    return model


@pytest.fixture
def make_assistant(tmp_path, base_model):
    memory = MemoryStore(tmp_path / "memory.db")
    brains = {}

    def make(brain=None):
        brains["now"] = brain
        assistant = Assistant(
            memory, base_model, FakeComputer(), get_brain=lambda: brains["now"],
            get_time=lambda: NOW,
        )
        assistant.test_set_brain = lambda new: brains.update(now=new)
        return assistant

    yield make
    memory.close()


# ---------- Без ИИ Джарвис ничего не придумывает ----------

CREATIVE_REQUESTS = [
    "напиши мне в презентации на слайде алфавит",
    "напиши в презентации таблицу умножения",
    "сделай презентацию и напиши туда стих про зиму",
    "создай презентацию про вулканы на 5 слайдов",
    "напиши в ворде сочинение про осень",
    "создай документ и напиши там список планет",
    "подготовь документ на тему экология",
]


@pytest.mark.parametrize("phrase", CREATIVE_REQUESTS)
@pytest.mark.parametrize("brain", [None, FakeBrain(BrainError("DeepSeek: не принял ключ"))])
def test_creative_request_is_never_guessed_without_ai(make_assistant, phrase, brain):
    jarvis = make_assistant(brain)
    reply = jarvis.handle(phrase)
    assert jarvis.computer.calls == []
    assert "ИИ" in reply.text
    if brain:
        assert "не принял ключ" in reply.text


@pytest.mark.parametrize("phrase, text", [
    ("создай презентацию с одним слайдом где написано привет", "привет"),
    ("сделай презентацию с текстом Доброе утро", "Доброе утро"),
    ("создай презентацию с надписью С праздником", "С праздником"),
])
def test_exact_text_still_works_without_ai(make_assistant, phrase, text):
    jarvis = make_assistant()
    jarvis.handle(phrase)
    assert jarvis.computer.calls[0][1][0].title == text


@pytest.mark.parametrize("phrase", [
    "открой блокнот и придумай мне подробный план тренировок на неделю",
    "закрой браузер если там нет ничего важного для моей учёбы",
])
def test_long_complex_request_is_not_cut_to_simple_command(make_assistant, phrase):
    jarvis = make_assistant()
    assert "ИИ" in jarvis.handle(phrase).text
    assert jarvis.computer.calls == []


def test_ai_failure_is_shown_even_when_simple_command_works(make_assistant):
    jarvis = make_assistant(FakeBrain(BrainError("DeepSeek: не принял ключ")))
    # Такой поиск сначала достаётся ИИ, а без него открывается в браузере.
    reply = jarvis.handle("найди котиков")
    assert jarvis.computer.calls[0][0] == "search_web"
    assert "не принял ключ" in reply.text


def test_ai_failure_is_shown_for_remembered_fact(make_assistant):
    jarvis = make_assistant(FakeBrain(BrainError("DeepSeek: не принял ключ")))
    assert "не принял ключ" in jarvis.handle("я люблю космос").text


# ---------- Сервис, который хранит запросы ----------

def test_storing_service_gets_no_memory_or_private_history(make_assistant):
    brain = FakeBrain("Привет!", is_private=False)
    jarvis = make_assistant(brain)
    jarvis.memory.add_fact("name", "Саша", NOW)
    jarvis.memory.add_fact("address", "капитан", NOW)
    jarvis.handle("что ты обо мне знаешь")
    reply = jarvis.handle("расскажи что-нибудь интересное")
    sent = brain.requests[0][0]
    assert "Саша" not in sent and "капитан" not in sent.lower()
    assert reply.text == "Капитан, привет!"


def test_storing_service_never_sees_talk_with_other_service(make_assistant):
    jarvis = make_assistant(FakeBrain("Секретный ответ."))
    jarvis.handle("обсудим мою личную тайну")
    storing = FakeBrain("Ответ.", is_private=False)
    jarvis.test_set_brain(storing)
    jarvis.handle("расскажи анекдот про программистов")
    jarvis.handle("а теперь ещё один анекдот")
    assert "тайн" not in storing.requests[-1][0] and "Секретный" not in storing.requests[-1][0]
    # Разговор с этим же сервисом продолжается как обычно.
    assert "анекдот про программистов" in storing.requests[-1][0]


def test_ai_office_create_and_run_require_confirmation_even_in_allow_mode(make_assistant):
    jarvis = make_assistant()
    tools = {tool.name: tool for tool in create_tools(jarvis.computer, jarvis.memory, lambda: NOW)}
    assert tools["create_ai_office_task"].locked_confirmation
    assert tools["start_ai_office_task"].locked_confirmation
    assert tools["create_ai_office_task"].confirmation
    assert tools["start_ai_office_task"].confirmation


def test_storing_service_has_no_private_tools(make_assistant):
    brain = FakeBrain("Привет!", is_private=False)
    make_assistant(brain).handle("расскажи что-нибудь интересное")
    names = {tool["function"]["name"] for tool in brain.requests[0][1]}
    private = {
        "find_files", "open_file", "read_file", "copy_file", "move_file", "rename_file",
        "delete_file", "create_folder", "list_windows", "control_window", "type_text",
        "read_clipboard", "search_past_talks", "list_tasks", "remember_fact",
    }
    assert not names & private
    assert {"create_presentation", "open_program", "calculate"} <= names


def test_private_tool_cannot_be_called_by_name():
    calls = []
    agent = Agent([Tool("read", "Прочитать", {}, lambda: calls.append(1), is_private=True)])
    brain = FakeBrain({"role": "assistant", "content": "", "tool_calls": [{
        "id": "1", "type": "function", "function": {"name": "read", "arguments": "{}"},
    }]}, "Хорошо.", is_private=False)
    agent.start(brain, "система", [], "прочитай")
    assert calls == []


def test_error_details_are_hidden_from_storing_service():
    def fail():
        raise OSError("C:/Users/имя/секрет.txt")

    agent = Agent([Tool("make", "Создать", {}, fail)])
    brain = FakeBrain({"role": "assistant", "content": "", "tool_calls": [{
        "id": "1", "type": "function", "function": {"name": "make", "arguments": "{}"},
    }]}, "Не вышло.", is_private=False)
    agent.start(brain, "система", [], "создай")
    assert "секрет" not in brain.requests[-1][0]


def test_created_files_do_not_reveal_user_folder(make_assistant):
    jarvis = make_assistant()
    tools = {tool.name: tool for tool in create_tools(jarvis.computer, jarvis.memory, lambda: NOW)}
    result = tools["create_presentation"].run(slides=[{"title": "А", "text": ""}])
    assert "a.pptx" in result and "/" not in result and "\\" not in result


# ---------- Ключи и сервисы ----------

@pytest.mark.parametrize("provider, api_key", [
    ("deepseek", "coa_example"), ("groq", "coa_example"),
    ("deepseek", "gsk_example"), ("coarena", "gsk_example"),
])
def test_key_of_other_service_is_rejected(tmp_path, provider, api_key):
    with pytest.raises(ValueError, match="CoArena|Groq"):
        SettingsStore(tmp_path).save_api_key(provider, api_key)


def test_wrong_key_saved_by_old_version_is_never_sent(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_api_key("coarena", "coa_example")
    # Старая версия могла сохранить ключ CoArena как ключ DeepSeek.
    (tmp_path / "coarena_key.bin").rename(tmp_path / "deepseek_key.bin")
    assert settings.load_api_key("deepseek") is None
    assert settings.list_providers() == []
    assert settings.public_values()["api_keys"]["deepseek"] is False


def test_storing_service_is_used_only_when_chosen(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_api_key("deepseek", "sk-example")
    settings.save_api_key("coarena", "coa_example")
    assert [provider.id for provider, _ in settings.list_providers()] == ["deepseek"]
    settings.update({"brain_provider": "coarena"})
    chosen = settings.list_providers()
    assert [provider.id for provider, _ in chosen] == ["coarena", "deepseek"]
    # Запасной сервис получит те же сообщения, поэтому личного в них быть не должно.
    assert not CloudBrain(chosen).is_private


def test_coarena_is_marked_as_storing_data():
    assert PROVIDERS["coarena"].stores_data
    assert not PROVIDERS["deepseek"].stores_data and not PROVIDERS["groq"].stores_data
    assert PROVIDERS["coarena"].url == "https://coarena.ai/api/v1/chat/completions"


@pytest.fixture
def coarena_server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.models.append(body["model"])
            status, data = self.server.answer(body["model"])
            content = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.models = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def make_coarena(server):
    provider = Provider(
        "coarena", "CoArena", f"http://127.0.0.1:{server.server_port}/", "paid", {},
        alternatives=("free-best", "free-small"),
    )
    return CloudBrain([(provider, "coa_example")])


def test_free_model_named_by_service_is_used_and_remembered(coarena_server):
    def answer(model):
        if model == "paid":
            return 402, {"error": {"code": "payment_required", "message": "Free: free-small, free-best"}}
        return 200, {"choices": [{"message": {"content": "Привет"}}]}

    coarena_server.answer = answer
    brain = make_coarena(coarena_server)
    assert brain.chat([], [])["content"] == "Привет"
    brain.chat([], [])
    assert coarena_server.models == ["paid", "free-best", "free-best"]


def test_unknown_model_from_error_is_not_used(coarena_server):
    coarena_server.answer = lambda model: (
        402, {"error": {"code": "payment_required", "message": "Use evil-model"}},
    )
    with pytest.raises(BrainError, match="баланс|бесплатн"):
        make_coarena(coarena_server).chat([], [])
    assert coarena_server.models == ["paid"]


@pytest.mark.parametrize("status, code, part", [
    (403, "model_api_terms_required", "условия"), (403, "region_not_supported", "стране"),
    (401, "api_key_revoked", "ключ"), (429, "insufficient_quota", "бесплатный лимит"),
])
def test_service_error_code_gives_clear_explanation(coarena_server, status, code, part):
    coarena_server.answer = lambda model: (status, {"error": {"code": code, "message": "x"}})
    with pytest.raises(BrainError, match=part):
        make_coarena(coarena_server).chat([], [])


# ---------- Голос ----------

def test_pitch_becomes_lower():
    rate = 22050
    tone = (np.sin(2 * np.pi * 200 * np.arange(rate) / rate) * 10000).astype(np.int16)
    result = lower_pitch(tone, 0.9)
    frequencies = np.fft.rfftfreq(len(result), 1 / rate)
    peak = frequencies[np.abs(np.fft.rfft(result)).argmax()]
    assert 175 < peak < 185


def test_jarvis_styles_are_different_and_do_not_clip():
    styles = [voice for voice in VOICES.values() if voice.id.startswith("jarvis")]
    assert len(styles) == 2
    assert len({(style.model_path, style.pitch, style.sound) for style in styles}) == 2
    noise = (np.random.default_rng(1).uniform(-1, 1, 22050) * 32767).astype(np.int16)
    for style in styles:
        result = shape_voice(noise, 22050, style)
        assert result.dtype == np.int16 and 0 < np.abs(result.astype(int)).max() <= 32767
        assert len(shape_voice(np.array([], dtype=np.int16), 22050, style)) == 0


# ---------- Простое общение и состояние ИИ ----------

@pytest.mark.parametrize("phrase", ["дарова", "приветик", "как ты там", "кто ты вообще"])
def test_small_talk_works_without_ai(make_assistant, phrase):
    reply = make_assistant().handle(phrase)
    assert "нужен облачный ИИ" not in reply.text and not reply.needs_ai_setup


def test_small_talk_works_when_ai_fails(make_assistant):
    reply = make_assistant(FakeBrain(BrainError("Алиса AI: нет связи"))).handle("дарова")
    assert "Добрый день" in reply.text and "нет связи" in reply.text


def test_low_confidence_never_runs_computer_action(base_model, make_assistant, monkeypatch):
    from app.understanding.intent_model import Prediction

    jarvis = make_assistant()
    for intent in ("open_program", "close_program", "shutdown", "mute", "take_screenshot"):
        monkeypatch.setattr(
            jarvis, "model",
            SimpleNamespace(predict=lambda text, name=intent: Prediction(name, 0.4, False)),
        )
        jarvis.handle("непонятная просьба")
        assert jarvis.computer.calls == []


@pytest.mark.parametrize("brain", [None, FakeBrain(BrainError("Алиса AI: не принял ключ"))])
def test_reply_offers_to_set_up_ai(make_assistant, brain):
    assert make_assistant(brain).handle("напиши стих про зиму").needs_ai_setup


def test_status_names_everything_that_is_missing(tmp_path):
    settings = SettingsStore(tmp_path)
    services = {item["id"]: item["status"] for item in settings.public_values()["services"]}
    assert services["deepseek"] == "нужен ключ"
    assert services["yandex"] == "нужны ключ и каталог"
    settings.save_api_key("yandex", "example-key")
    assert settings.describe_service("yandex") == "нужен каталог"
    settings.update({"yandex_folder": "b1gexample"})
    assert settings.describe_service("yandex") == "ключ сохранён"


def test_status_does_not_claim_unchecked_key_works(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.update({"brain_provider": "deepseek"})
    settings.save_api_key("deepseek", "sk-example")
    text = settings.public_values()["brain_status"]
    assert "DeepSeek" in text and "работает" not in text and "Проверить связь" in text


def test_status_explains_main_service_and_replacement(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.update({"brain_provider": "yandex"})
    assert "Алиса AI" in settings.public_values()["brain_status"]
    assert "нужны ключ и каталог" in settings.public_values()["brain_status"]
    settings.save_api_key("groq", "gsk_example")
    assert "Groq" in settings.public_values()["brain_status"]
    settings.update({"brain_enabled": False})
    assert "выключен" in settings.public_values()["brain_status"]
