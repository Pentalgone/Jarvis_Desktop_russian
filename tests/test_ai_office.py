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
    # The collection endpoint is intentionally allowlisted for recent-task lookup.
    with pytest.raises(ValueError):
        ai_office._get_json("/tasks/101")
    with pytest.raises(ValueError):
        ai_office._get_json("/ai/runs/0")
    with pytest.raises(ValueError):
        ai_office._get_json("/unknown")
    with pytest.raises(ValueError):
        ai_office._post_json("/tasks", {"title": "not allowed"})


def test_connection_error_is_safe_and_actionable(monkeypatch):
    def fake_urlopen(request, timeout):
        raise URLError("connection refused")

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match="Проверь, запущен ли сервер"):
        ai_office.check_ai_office()


def test_create_task_posts_only_request_and_does_not_queue_run(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method, request.headers, timeout,
                      json.loads(request.data.decode("utf-8"))))
        return FakeResponse({
            "message": "AI-Директор создал задачи и распределил работу",
            "main_task": {"id": 101, "title": "Проверка", "status": "pending"},
            "subtasks": [],
        })

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)

    result = json.loads(ai_office.create_ai_office_task(request="Проверить интеграцию"))
    assert result["main_task"]["id"] == 101
    assert len(calls) == 1
    url, method, headers, timeout, payload = calls[0]
    assert url == "http://127.0.0.1:8000/ai/tasks/execute"
    assert method == "POST"
    assert headers["Content-type"] == "application/json"
    assert timeout == ai_office.CREATE_TIMEOUT_SECONDS
    assert payload == {"request": "Проверить интеграцию"}


def test_create_task_rejects_empty_and_too_long_requests(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Network must not be called for invalid input")

    monkeypatch.setattr(ai_office, "urlopen", fail_if_called)
    with pytest.raises(ValueError, match="Опиши задачу"):
        ai_office.create_ai_office_task("   ")
    with pytest.raises(ValueError, match="Слишком длинная"):
        ai_office.create_ai_office_task("x" * (ai_office.MAX_TASK_REQUEST_LENGTH + 1))


def test_create_task_warns_when_post_response_is_lost(monkeypatch):
    def fake_urlopen(request, timeout):
        raise URLError("connection reset")

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="Не отправляй эту задачу повторно"):
        ai_office.create_ai_office_task("Проверить интеграцию")


def test_start_task_posts_to_exact_run_endpoint(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method, request.data, timeout))
        return FakeResponse({
            "id": 9,
            "task_id": 101,
            "status": "pending",
            "error": None,
            "result_summary": None,
        })

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)

    result = json.loads(ai_office.start_ai_office_task(101))
    assert result["id"] == 9
    assert calls == [(
        "http://127.0.0.1:8000/ai/tasks/101/run",
        "POST",
        None,
        ai_office.ACTION_TIMEOUT_SECONDS,
    )]


def test_start_task_rejects_invalid_ids_without_network(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Network must not be called for invalid IDs")

    monkeypatch.setattr(ai_office, "urlopen", fail_if_called)
    for task_id in (0, -1, "101", True, None):
        with pytest.raises(ValueError):
            ai_office.start_ai_office_task(task_id)


def test_start_task_rejects_response_for_different_task(monkeypatch):
    def fake_urlopen(request, timeout):
        return FakeResponse({"id": 9, "task_id": 202, "status": "pending"})

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="другой задачи"):
        ai_office.start_ai_office_task(101)


def test_start_task_warns_when_queue_response_is_lost(monkeypatch):
    def fake_urlopen(request, timeout):
        raise URLError("connection reset")

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="Не запускай повторно"):
        ai_office.start_ai_office_task(101)


def test_get_run_status_uses_read_only_get(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method, timeout))
        return FakeResponse({
            "id": 9,
            "task_id": 101,
            "status": "running",
            "error": None,
            "result_summary": None,
        })

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)

    result = json.loads(ai_office.get_ai_office_run_status(9))
    assert result["status"] == "running"
    assert calls == [("http://127.0.0.1:8000/ai/runs/9", "GET", ai_office.READ_TIMEOUT_SECONDS)]


def test_get_run_status_rejects_invalid_ids_without_network(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Network must not be called for invalid IDs")

    monkeypatch.setattr(ai_office, "urlopen", fail_if_called)
    for run_id in (0, -1, "9", True, None):
        with pytest.raises(ValueError):
            ai_office.get_ai_office_run_status(run_id)


def test_get_task_returns_report_and_safe_fields(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method, timeout))
        return FakeResponse({
            "id": 101,
            "title": "Проверка системы",
            "description": "Проверить AI Office",
            "status": "completed",
            "parent_task_id": None,
            "final_report": "Проверка завершена успешно",
            "unexpected_private_field": "must not be returned",
        })

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)

    result = json.loads(ai_office.get_ai_office_task(101))
    assert result == {
        "id": 101,
        "title": "Проверка системы",
        "description": "Проверить AI Office",
        "status": "completed",
        "parent_task_id": None,
        "final_report": "Проверка завершена успешно",
    }
    assert calls == [("http://127.0.0.1:8000/tasks/101", "GET", ai_office.READ_TIMEOUT_SECONDS)]


def test_get_task_rejects_invalid_id_without_network(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Network must not be called for invalid IDs")

    monkeypatch.setattr(ai_office, "urlopen", fail_if_called)
    for task_id in (0, -1, "101", True, None):
        with pytest.raises(ValueError):
            ai_office.get_ai_office_task(task_id)


def test_list_tasks_returns_only_recent_safe_summary_fields(monkeypatch):
    def fake_urlopen(request, timeout):
        assert request.full_url == "http://127.0.0.1:8000/tasks"
        assert request.method == "GET"
        return FakeResponse([{
            "id": 101,
            "title": "Проверка системы",
            "status": "pending",
            "parent_task_id": None,
            "created_at": "2026-12-08T10:00:00",
            "description": "not included in summary",
            "final_report": "not included in summary",
        }])

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    result = json.loads(ai_office.list_ai_office_tasks())
    assert result == [{
        "id": 101,
        "title": "Проверка системы",
        "status": "pending",
        "parent_task_id": None,
        "created_at": "2026-12-08T10:00:00",
    }]
