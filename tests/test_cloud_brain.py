"""Проверки связи с облачным ИИ на тестовых серверах внутри компьютера."""

import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.brain.cloud_brain import PROVIDERS, BrainError, CloudBrain, Provider
from app.secure_connection import SECURE_CONTEXT

MESSAGES = [{"role": "user", "content": "привет"}]


class FakeServer:
    """Отвечает как сервис ИИ и запоминает запросы."""

    def __init__(self):
        fake = self
        self.requests, self.status = [], 200
        self.message = {"role": "assistant", "content": "Привет!"}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers["Content-Length"])
                fake.requests.append((dict(self.headers), json.loads(self.rfile.read(length))))
                body = json.dumps({"choices": [{"message": fake.message}]}).encode()
                self.send_response(fake.status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}/chat/completions"

    def close(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def servers():
    pair = FakeServer(), FakeServer()
    yield pair
    for server in pair:
        server.close()


@pytest.fixture
def brain(servers):
    first, second = servers
    return CloudBrain([
        (Provider("first", "Первый", first.url, "model-1", {"thinking": {"type": "disabled"}}), "key-1"),
        (Provider("second", "Второй", second.url, "model-2", {}), "key-2"),
    ])


def test_first_provider_answers(servers, brain):
    assert brain.chat(MESSAGES, [])["content"] == "Привет!"
    headers, body = servers[0].requests[0]
    assert headers["Authorization"] == "Bearer key-1"
    assert body["model"] == "model-1" and body["thinking"] == {"type": "disabled"}
    assert "tools" not in body
    assert servers[1].requests == []


def test_tools_are_sent(servers, brain):
    tool = {"type": "function", "function": {"name": "test", "parameters": {}}}
    brain.chat(MESSAGES, [tool])
    assert servers[0].requests[0][1]["tools"] == [tool]


@pytest.mark.parametrize("status", [401, 402, 429, 500, 503])
def test_second_provider_replaces_failed_one(servers, brain, status):
    servers[0].status = status
    servers[1].message = {"role": "assistant", "content": "Я на замене"}
    assert brain.chat(MESSAGES, [])["content"] == "Я на замене"
    assert servers[1].requests[0][0]["Authorization"] == "Bearer key-2"


def test_key_is_never_sent_to_other_provider(servers, brain):
    servers[0].status = 429
    brain.chat(MESSAGES, [])
    assert "key-1" not in str(servers[1].requests)


def test_all_failures_are_explained(servers, brain):
    servers[0].status, servers[1].status = 429, 401
    with pytest.raises(BrainError) as error:
        brain.chat(MESSAGES, [])
    assert "Первый" in str(error.value) and "лимит" in str(error.value)
    assert "Второй" in str(error.value) and "ключ" in str(error.value)
    assert "key-" not in str(error.value)


@pytest.mark.parametrize("message", [None, "текст", {}, {"content": ""}, {"content": 5}])
def test_strange_answer_is_rejected(servers, brain, message):
    servers[0].message = servers[1].message = message
    with pytest.raises(BrainError):
        brain.chat(MESSAGES, [])


def test_no_connection_is_explained():
    provider = Provider("offline", "Сервис", "http://127.0.0.1:9/chat", "model", {})
    with pytest.raises(BrainError, match="интернет"):
        CloudBrain([(provider, "key")]).chat(MESSAGES, [])


def test_certificates_are_always_checked():
    assert SECURE_CONTEXT.verify_mode == ssl.CERT_REQUIRED
    assert SECURE_CONTEXT.check_hostname


def test_real_providers_use_https_and_fast_mode():
    assert all(provider.url.startswith("https://") for provider in PROVIDERS.values())
    assert PROVIDERS["deepseek"].extra["thinking"] == {"type": "disabled"}
    assert PROVIDERS["groq"].extra["reasoning_effort"] == "low"
