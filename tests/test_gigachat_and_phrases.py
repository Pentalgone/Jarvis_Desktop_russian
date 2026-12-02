"""Проверки GigaChat, выбора файла с ключом и голоса из готовых записей."""

import base64
import hashlib
import http.client
import json
import ssl
import threading
import wave
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs
from uuid import UUID

import numpy as np
import pytest

from app.assistant import Assistant
from app.brain import gigachat
from app.brain.agent import Agent, Tool, ToolFailure
from app.brain.cloud_brain import PROVIDERS, BrainError, CloudBrain
from app.memory.memory_store import MemoryStore
from app.paths import app_folder
from app.secure_connection import GIGACHAT_CERTIFICATE, create_gigachat_context
from app.settings import SettingsStore, extract_api_key
from app.understanding.intent_model import IntentModel
from app.understanding.training_phrases import TRAINING_PHRASES
from app.voice.phrases import PhraseLibrary, make_chime
from app.voice.speaker import Speaker, loudness_levels
from app.voice.voices import RECORDINGS_VOICE

NOW = datetime(2026, 11, 30, 15, 0)
# Придуманный ключ: он только похож на настоящий.
KEY = base64.b64encode(
    b"00000000-0000-4000-8000-000000000001:00000000-0000-4000-8000-000000000002"
).decode()
OTHER_KEY = base64.b64encode(
    b"00000000-0000-4000-8000-000000000003:00000000-0000-4000-8000-000000000004"
).decode()
TOOLS = [{"type": "function", "function": {
    "name": "open_program", "description": "Открыть", "parameters": {"type": "object"},
}}]


# ---------- GigaChat ----------

class FakeGigaChat:
    def __init__(self):
        fake = self
        self.tokens, self.chats, self.answers, self.connections = [], [], [], 0

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                headers = {name.lower(): value for name, value in self.headers.items()}
                if self.path == "/api/v2/oauth":
                    fake.tokens.append((headers, parse_qs(body)))
                    status, data = 200, {"access_token": f"token-{len(fake.tokens)}", "expires_at": 1}
                else:
                    fake.chats.append((headers, json.loads(body)))
                    status, data = fake.answers.pop(0) if len(fake.answers) > 1 else fake.answers[0]
                content = json.dumps(data).encode()
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "http://127.0.0.1:9/steal")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def connect(self, server):
        self.connections += 1
        return http.client.HTTPConnection("127.0.0.1", self.http.server_port, timeout=5)


def text_answer(text="Привет"):
    return 200, {"choices": [{"message": {"role": "assistant", "content": text}}]}


@pytest.fixture
def giga(monkeypatch):
    server = FakeGigaChat()
    monkeypatch.setattr(gigachat, "open_connection", server.connect)
    yield server
    server.http.shutdown()
    server.http.server_close()


def make_brain():
    return CloudBrain([(PROVIDERS["gigachat"], KEY)])


def test_login_and_chat_follow_documentation(giga):
    giga.answers = [text_answer()]
    assert make_brain().chat([{"role": "user", "content": "привет"}], [])["content"] == "Привет"
    headers, form = giga.tokens[0]
    assert headers["authorization"] == f"Basic {KEY}"
    assert UUID(headers["rquid"]).version == 4
    assert form == {"scope": ["GIGACHAT_API_PERS"]}
    chat_headers, body = giga.chats[0]
    assert chat_headers["authorization"] == "Bearer token-1"
    assert chat_headers["user-agent"]
    assert body["model"] == "GigaChat-3-Ultra" and "functions" not in body


def test_token_is_reused_and_replaced_after_expiry(giga, monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(gigachat.time, "monotonic", lambda: clock["now"])
    giga.answers = [text_answer()]
    brain = make_brain()
    brain.chat([], [])
    brain.chat([], [])
    assert len(giga.tokens) == 1
    clock["now"] += 29 * 60
    brain.chat([], [])
    assert len(giga.tokens) == 2


def test_rejected_token_is_replaced_only_once(giga):
    giga.answers = [(401, {}), text_answer()]
    assert make_brain().chat([], [])["content"] == "Привет"
    assert len(giga.tokens) == 2
    giga.answers = [(401, {})]
    with pytest.raises(BrainError, match="ключ"):
        make_brain().chat([], [])
    assert len(giga.tokens) == 4


def test_next_model_is_used_when_free_tokens_end(giga):
    giga.answers = [(402, {}), text_answer()]
    brain = make_brain()
    brain.chat([], [])
    brain.chat([], [])
    models = [body["model"] for _, body in giga.chats]
    assert models[0] == "GigaChat-3-Ultra" and models[1] == models[2] != models[0]


def test_function_call_survives_whole_round_trip(giga):
    giga.answers = [
        (200, {"choices": [{"message": {
            "role": "assistant", "content": "", "functions_state_id": "state-1",
            "function_call": {"name": "open_program", "arguments": {"name": "блокнот"}},
        }}]}),
        text_answer("Готово"),
    ]
    calls = []
    agent = Agent([Tool(
        "open_program", "Открыть", {"name": {"type": "string"}},
        lambda name: calls.append(name) or "Открыто", changes=True,
    )])
    result = agent.start(make_brain(), "система", [], "открой блокнот")
    assert calls == ["блокнот"] and result.text == "Готово"
    body = giga.chats[1][1]
    assistant, function = body["messages"][-2:]
    assert assistant["functions_state_id"] == "state-1"
    assert assistant["function_call"] == {"name": "open_program", "arguments": {"name": "блокнот"}}
    assert function["role"] == "function" and function["name"] == "open_program"
    assert json.loads(function["content"]) == {"result": "Открыто"}
    assert body["functions"][0]["name"] == "open_program"


def test_text_arguments_are_also_understood(giga):
    giga.answers = [(200, {"choices": [{"message": {
        "content": "", "function_call": {"name": "open_program", "arguments": '{"name": "a"}'},
    }}]})]
    call = make_brain().chat([], TOOLS)["tool_calls"][0]
    assert json.loads(call["function"]["arguments"]) == {"name": "a"}


def test_several_calls_from_other_service_are_converted_in_pairs():
    def call(number):
        return {"id": str(number), "type": "function", "function": {
            "name": f"tool{number}", "arguments": "{}",
        }}

    messages = gigachat.convert_messages([
        {"role": "assistant", "content": "", "tool_calls": [call(1), call(2)]},
        {"role": "tool", "tool_call_id": "1", "content": "a"},
        {"role": "tool", "tool_call_id": "2", "content": "b"},
    ])
    assert [message["role"] for message in messages] == ["assistant", "function"] * 2
    assert [messages[0]["function_call"]["name"], messages[2]["function_call"]["name"]] == [
        "tool1", "tool2",
    ]


@pytest.mark.parametrize("answer, part", [
    ((429, {}), "лимит"), ((403, {}), "доступ"), ((302, {}), "302"),
    ((200, []), "ответ"), ((200, {"choices": []}), "ответ"),
])
def test_gigachat_errors_are_explained_without_key(giga, answer, part):
    giga.answers = [answer]
    with pytest.raises(BrainError, match=part) as error:
        make_brain().chat([], [])
    assert KEY not in str(error.value) and "token-" not in str(error.value)


class FakeConnection:
    failures, attempts = [], 0

    def __init__(self, host, port, timeout, context):
        self.sock = SimpleNamespace(settimeout=lambda seconds: None)

    def connect(self):
        FakeConnection.attempts += 1
        if FakeConnection.failures:
            raise FakeConnection.failures.pop(0)

    def close(self):
        pass


def test_only_connection_is_retried(monkeypatch):
    monkeypatch.setattr(gigachat.http.client, "HTTPSConnection", FakeConnection)
    FakeConnection.failures, FakeConnection.attempts = [TimeoutError(), TimeoutError()], 0
    gigachat.open_connection(("example.com", 443))
    assert FakeConnection.attempts == 3


def test_bad_certificate_is_never_retried(monkeypatch):
    monkeypatch.setattr(gigachat.http.client, "HTTPSConnection", FakeConnection)
    FakeConnection.failures = [ssl.SSLCertVerificationError("bad")]
    FakeConnection.attempts = 0
    with pytest.raises(gigachat.GigaChatError, match="сертификат"):
        gigachat.open_connection(("example.com", 443))
    assert FakeConnection.attempts == 1


def test_first_ready_connection_wins_and_others_are_closed(monkeypatch):
    opened, slow_can_finish, slow_closed = [], threading.Event(), threading.Event()

    class Connection:
        def __init__(self, *arguments, **options):
            self.number = len(opened)
            self.sock = type("Socket", (), {"settimeout": lambda self, seconds: None})()
            opened.append(self)

        def connect(self):
            if self.number == 0:
                slow_can_finish.wait(5)

        def close(self):
            if self.number == 0:
                slow_closed.set()

    monkeypatch.setattr(gigachat.http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(gigachat, "CONNECT_PAUSE_SECONDS", 0.05)
    assert gigachat.open_connection(("example.com", 443)).number > 0
    slow_can_finish.set()
    assert slow_closed.wait(5)


def test_lost_connection_is_reported_after_all_attempts(monkeypatch):
    monkeypatch.setattr(gigachat.http.client, "HTTPSConnection", FakeConnection)
    FakeConnection.failures = [TimeoutError() for _ in range(gigachat.CONNECT_ATTEMPTS)]
    FakeConnection.attempts = 0
    with pytest.raises(gigachat.GigaChatError, match="нет связи"):
        gigachat.open_connection(("example.com", 443))
    assert FakeConnection.attempts == gigachat.CONNECT_ATTEMPTS


def test_sent_request_is_never_repeated(monkeypatch):
    sent = []

    class BrokenConnection:
        def request(self, *args, **kwargs):
            sent.append(args)

        def getresponse(self):
            raise TimeoutError

        def close(self):
            pass

    monkeypatch.setattr(gigachat, "open_connection", lambda server: BrokenConnection())
    with pytest.raises(BrainError, match="связ"):
        make_brain().chat([], [])
    assert len(sent) == 1


def test_gigachat_trusts_only_approved_certificate():
    pem = GIGACHAT_CERTIFICATE.read_text(encoding="ascii")
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem.strip() + "\n")).hexdigest()
    assert fingerprint == "d26d2d0231b7c39f92cc738512ba54103519e4405d68b5bd703e9788ca8ecf31"
    context = create_gigachat_context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert len(context.get_ca_certs()) == 1


def test_other_sites_do_not_trust_gigachat_certificate():
    from app.secure_connection import SECURE_CONTEXT

    subjects = str([cert["subject"] for cert in SECURE_CONTEXT.get_ca_certs()])
    assert "Russian Trusted Root CA" not in subjects


# ---------- Ключ из файла ----------

@pytest.mark.parametrize("text", [
    KEY, f"  {KEY}\n", f"Ключ: {KEY}", f"GigaChat\nAuthorization key:\n{KEY}\nscope GIGACHAT_API_PERS",
])
def test_gigachat_key_is_found_in_file(text):
    assert extract_api_key(text, "gigachat") == KEY


@pytest.mark.parametrize("text", ["", "здесь нет ключа", "A" * 100, f"{KEY} {OTHER_KEY}"])
def test_unclear_file_is_rejected(text):
    with pytest.raises(ValueError):
        extract_api_key(text, "gigachat")


def test_gigachat_key_is_not_saved_for_other_service(tmp_path):
    settings = SettingsStore(tmp_path)
    with pytest.raises(ValueError, match="GigaChat"):
        settings.save_api_key("deepseek", KEY)
    with pytest.raises(ValueError):
        settings.save_api_key("gigachat", "sk-other")
    settings.save_api_key("gigachat", KEY)
    assert settings.load_api_key("gigachat") == KEY


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_key_file_is_imported_and_stays_unchanged(tmp_path, encoding):
    from app.window_api import WindowApi

    key_file = tmp_path / "ключ.txt"
    key_file.write_text(f"Ключ: {KEY}", encoding=encoding)
    original = key_file.read_bytes()
    settings = SettingsStore(tmp_path)
    api = WindowApi(
        None, None, settings, None, None, None, None, None, choose_file=lambda: key_file,
    )
    result = api.import_api_key("gigachat")
    assert result["api_keys"]["gigachat"] and KEY not in json.dumps(result)
    assert settings.load_api_key("gigachat") == KEY
    assert key_file.read_bytes() == original


def test_cancelled_or_large_key_file_changes_nothing(tmp_path):
    from app.window_api import WindowApi

    large = tmp_path / "large.txt"
    large.write_text("A" * 50_000, encoding="utf-8")
    settings = SettingsStore(tmp_path)
    for choice, field in ((None, "cancelled"), (large, "error")):
        api = WindowApi(
            None, None, settings, None, None, None, None, None, choose_file=lambda c=choice: c,
        )
        assert field in api.import_api_key("gigachat")
    assert settings.load_api_key("gigachat") is None


# ---------- Когда звучат записи ----------

class FakeComputer:
    def __init__(self):
        self.result = "Блокнот"

    def list_recent_files(self):
        return []

    def list_other_recent_files(self):
        return []

    def __getattr__(self, name):
        def act(*args, **kwargs):
            if isinstance(self.result, Exception):
                raise self.result
            return self.result
        return act


class FakeBrain:
    is_private = True

    def __init__(self, *answers):
        self.answers = list(answers)

    def chat(self, messages, tools):
        answer = self.answers.pop(0)
        return {"role": "assistant", "content": answer} if isinstance(answer, str) else answer


def use(name, /, **arguments):
    return {"role": "assistant", "content": "", "tool_calls": [{
        "id": "1", "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}


@pytest.fixture(scope="module")
def base_model():
    model = IntentModel()
    model.train(TRAINING_PHRASES)
    return model


@pytest.fixture
def make_assistant(tmp_path, base_model):
    memory = MemoryStore(tmp_path / "memory.db")
    yield lambda brain=None: Assistant(
        memory, base_model, FakeComputer(), get_brain=lambda: brain, get_time=lambda: NOW,
    )
    memory.close()


@pytest.mark.parametrize("phrase, kind", [
    ("Джарвис", "called"), ("привет", "greeting"), ("спасибо", "thanks"),
    ("открой блокнот", "opening"), ("сделай звук потише", "done"), ("который час", ""),
    ("напиши стих про зиму", ""), ("выключи компьютер", ""), ("как дела", "ready"),
    ("сделай скриншот", "image"), ("запомни, что я люблю космос", "noted"),
    ("когда я говорю рабочий режим, открой блокнот", "noted"),
])
def test_recording_matches_meaning(make_assistant, phrase, kind):
    assert make_assistant().handle(phrase).phrase == kind


def test_power_off_sounds_only_after_confirmation(make_assistant):
    jarvis = make_assistant()
    assert jarvis.handle("выключи компьютер").phrase == ""
    assert jarvis.handle("да").phrase == "power_off"


@pytest.mark.parametrize("hour, kind", [(9, "morning"), (15, "ready")])
def test_startup_has_its_own_recording(make_assistant, hour, kind):
    jarvis = make_assistant()
    jarvis._get_time = lambda: NOW.replace(hour=hour)
    assert jarvis.greeting().phrase == kind


@pytest.mark.parametrize("result, kind", [(None, "nothing"), (OSError("нет доступа"), "failed")])
def test_done_is_never_said_after_failure(make_assistant, result, kind):
    jarvis = make_assistant()
    jarvis.computer.result = result
    jarvis.computer.open_website = lambda name: False
    assert jarvis.handle("открой блокнот").phrase == kind


def test_several_commands_are_done_only_when_all_work(make_assistant):
    jarvis = make_assistant()
    assert jarvis.handle("открой блокнот и сделай звук потише").phrase == "done"
    jarvis.computer.result = None
    jarvis.computer.open_website = lambda name: False
    assert jarvis.handle("открой блокнот и сделай звук потише").phrase == ""


def test_ai_says_done_only_after_successful_change(make_assistant):
    assert make_assistant(FakeBrain("Жили-были…")).handle("расскажи сказку на ночь").phrase == ""
    jarvis = make_assistant(FakeBrain(use("open_program", name="блокнот"), "Открыл."))
    assert jarvis.handle("помоги мне начать работу").phrase == "opening"
    failed = make_assistant(FakeBrain(use("open_program", name="x"), "Не нашёл."))
    failed.computer.result = None
    assert failed.handle("помоги мне начать работу").phrase == ""


def test_safe_failure_text_is_shown_to_any_ai():
    def fail():
        raise ToolFailure("Такой программы нет")

    seen = []

    class Brain:
        is_private = False

        def chat(self, messages, tools):
            seen.append(messages[-1]["content"])
            return use("fail") if len(seen) == 1 else {"role": "assistant", "content": "Нет."}

    result = Agent([Tool("fail", "Ошибка", {}, fail, changes=True)]).start(Brain(), "", [], "x")
    assert "Такой программы нет" in seen[1] and not result.is_successful


# ---------- Воспроизведение записей ----------

def write_wav(path, channels=2, rate=48000):
    samples = np.arange(100 * channels, dtype=np.int16)
    with wave.open(str(path), "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(samples.tobytes())
    return samples.reshape(-1, channels)


def test_recording_is_played_without_any_changes(tmp_path):
    samples = write_wav(tmp_path / "thanks_1.wav")
    audio, rate = PhraseLibrary(tmp_path).load("thanks")
    assert rate == 48000 and np.array_equal(audio, samples)


def test_same_recording_is_not_repeated_twice(tmp_path):
    for number in (1, 2, 3):
        write_wav(tmp_path / f"done_{number}.wav")
    library = PhraseLibrary(tmp_path)
    chosen = [library.choose("done").name for _ in range(20)]
    assert all(first != second for first, second in zip(chosen, chosen[1:]))


@pytest.mark.parametrize("kind, similar", [
    ("opening", "done"), ("image", "done"), ("ready", "greeting"),
])
def test_similar_recording_replaces_missing_one(tmp_path, kind, similar):
    write_wav(tmp_path / f"{similar}_1.wav")
    library = PhraseLibrary(tmp_path)
    assert library.choose(kind).name == f"{similar}_1.wav"
    write_wav(tmp_path / f"{kind}_1.wav")
    assert library.choose(kind).name == f"{kind}_1.wav"


@pytest.mark.parametrize("kind", ["", "unknown", "../secret", "done", "opening"])
def test_missing_recording_is_silent(tmp_path, kind):
    assert PhraseLibrary(tmp_path / "missing").load(kind) is None


def test_broken_recording_does_not_break_jarvis(tmp_path):
    (tmp_path / "done_1.wav").write_bytes(b"broken")
    assert PhraseLibrary(tmp_path).load("done") is None


def make_speaker(tmp_path, other_voice):
    speaker = Speaker.__new__(Speaker)
    speaker._get_voice = lambda: (RECORDINGS_VOICE, "normal")
    speaker._get_other_voice = lambda: other_voice
    speaker._recordings = PhraseLibrary(tmp_path)
    speaker._synthesize = lambda text, voice, speed: (np.ones(5, dtype=np.int16), voice.id)
    return speaker


def test_other_replies_are_silent_or_use_chosen_voice(tmp_path):
    assert len(make_speaker(tmp_path, "none")._prepare_sound("сказка", "")[0]) == 0
    assert make_speaker(tmp_path, "dmitri")._prepare_sound("сказка", "")[1] == "dmitri"


def test_recording_has_priority_over_other_voice(tmp_path):
    write_wav(tmp_path / "done_1.wav")
    assert make_speaker(tmp_path, "dmitri")._prepare_sound("Готово", "done")[1] == 48000


def test_reminder_is_always_heard(tmp_path):
    audio, rate = make_speaker(tmp_path, "none")._prepare_sound("напоминаю", "reminder")
    chime, chime_rate = make_chime()
    assert rate == chime_rate and np.array_equal(audio, chime)
    assert 0 < np.abs(chime.astype(int)).max() <= 32767


def test_loudness_works_for_stereo():
    stereo = np.full((1000, 2), 20000, dtype=np.int16)
    assert len(loudness_levels(stereo, 1000, levels_per_second=10)) == 10


def test_recordings_can_be_chosen_in_settings(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.update({"voice": RECORDINGS_VOICE, "other_voice": "dmitri"})
    assert settings.get("voice") == RECORDINGS_VOICE
    with pytest.raises(ValueError):
        settings.update({"other_voice": "unknown"})


def test_personal_recordings_are_not_inside_project():
    names = {path.name for path in Path(app_folder()).glob("voice_models/**/*.wav")}
    assert names == set()
