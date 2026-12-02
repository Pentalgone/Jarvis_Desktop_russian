"""Проверки подключения Алисы AI через Yandex AI Studio."""

import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.brain.cloud_brain import PROVIDERS, CloudBrain
from app.settings import SettingsStore

FOLDER = "b1gexamplefolder1234"


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.received = ({k.lower(): v for k, v in self.headers.items()}, body)
            content = json.dumps({"choices": [{"message": {"content": "Привет"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args):
            pass

    http_server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http_server.serve_forever, daemon=True).start()
    yield http_server
    http_server.shutdown()
    http_server.server_close()


def test_request_uses_folder_and_never_allows_logging(tmp_path, server):
    settings = SettingsStore(tmp_path)
    settings.save_api_key("yandex", "example-key")
    settings.update({"brain_provider": "yandex", "yandex_folder": FOLDER})
    provider, api_key = settings.list_providers()[0]
    local = replace(provider, url=f"http://127.0.0.1:{server.server_port}/")
    assert CloudBrain([(local, api_key)]).chat([], [])["content"] == "Привет"

    headers, body = server.received
    assert headers["authorization"] == "Api-Key example-key"
    assert headers["x-data-logging-enabled"] == "false"
    assert headers["openai-project"] == FOLDER
    assert body["model"] == f"gpt://{FOLDER}/aliceai-llm-flash"


def test_alice_is_private_only_because_logging_is_off():
    alice = PROVIDERS["yandex"]
    assert alice.headers["x-data-logging-enabled"] == "false"
    assert not alice.stores_data
    assert alice.url == "https://ai.api.cloud.yandex.net/v1/chat/completions"


def test_alice_without_folder_is_not_used(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_api_key("yandex", "example-key")
    assert settings.list_providers() == []


def test_alice_can_replace_main_service(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_api_key("deepseek", "sk-example")
    settings.save_api_key("yandex", "example-key")
    settings.update({"yandex_folder": FOLDER})
    assert [provider.id for provider, _ in settings.list_providers()] == ["deepseek", "yandex"]


@pytest.mark.parametrize("folder", ["b1g/../other", "b1g folder", "b1g\r\nX-Evil: 1", "каталог", "a" * 80])
def test_unsafe_folder_is_rejected(tmp_path, folder):
    # Каталог попадает в заголовок и название модели, поэтому лишние знаки запрещены.
    with pytest.raises(ValueError):
        SettingsStore(tmp_path).update({"yandex_folder": folder})


def test_folder_can_be_cleared(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.update({"yandex_folder": FOLDER})
    settings.update({"yandex_folder": ""})
    assert settings.get("yandex_folder") == ""


def test_other_services_keep_bearer_header(server):
    local = replace(PROVIDERS["deepseek"], url=f"http://127.0.0.1:{server.server_port}/")
    CloudBrain([(local, "sk-example")]).chat([], [])
    headers, _ = server.received
    assert headers["authorization"] == "Bearer sk-example"
    assert "openai-project" not in headers
