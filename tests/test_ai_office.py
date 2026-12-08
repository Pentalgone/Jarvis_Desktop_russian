import json
from urllib.error import URLError

import pytest

from app.actions import ai_office


class FakeResponse:
    status = 200

    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_check_ai_office_uses_health_get(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method, timeout))
        return FakeResponse({"status": "healthy", "server": "running"})

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)

    assert ai_office.check_ai_office() == "AI Office доступен: сервер работает."
    assert calls == [("http://127.0.0.1:8000/health", "GET", 3)]


def test_list_agents_returns_only_public_summary_fields(monkeypatch):
    def fake_urlopen(request, timeout):
        assert request.full_url == "http://127.0.0.1:8000/agents"
        assert request.method == "GET"
        return FakeResponse([{
            "id": 1,
            "name": "Director",
            "role": "Director",
            "status": "idle",
            "description": "Do not expose this field",
        }])

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)

    result = json.loads(ai_office.list_ai_office_agents())
    assert result == [{
        "id": 1,
        "name": "Director",
        "role": "Director",
        "status": "idle",
    }]


def test_only_allowlisted_paths(monkeypatch):
    with pytest.raises(ValueError):
        ai_office._get_json("/tasks")


def test_connection_error_is_safe_and_actionable(monkeypatch):
    def fake_urlopen(request, timeout):
        raise URLError("connection refused")

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match="Проверь, запущен ли сервер"):
        ai_office.check_ai_office()
