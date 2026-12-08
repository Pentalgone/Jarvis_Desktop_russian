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



def test_list_assignments_returns_only_safe_summary_fields(monkeypatch):
    def fake_urlopen(request, timeout):
        assert request.full_url == "http://127.0.0.1:8000/assignments"
        assert request.method == "GET"
        return FakeResponse([{
            "id": 31,
            "task_id": 37,
            "agent_id": 3,
            "assigned_by_agent_id": 1,
            "status": "revision_requested",
            "created_at": "2026-12-08T10:00:00",
            "result": "private report",
            "instructions": "private instructions",
        }])

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    result = json.loads(ai_office.list_ai_office_assignments())
    assert result == [{
        "id": 31,
        "task_id": 37,
        "agent_id": 3,
        "assigned_by_agent_id": 1,
        "status": "revision_requested",
        "created_at": "2026-12-08T10:00:00",
        "has_result": True,
    }]


def test_list_capabilities_returns_skill_fields(monkeypatch):
    def fake_urlopen(request, timeout):
        assert request.full_url == "http://127.0.0.1:8000/capabilities"
        return FakeResponse([{
            "id": 5,
            "agent_id": 3,
            "skill_code": "data_analysis",
            "skill_name": "Анализ данных",
            "description": "Анализирует наборы данных",
            "level": 5,
            "unexpected": "not returned",
        }])

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    result = json.loads(ai_office.list_ai_office_capabilities())
    assert result == [{
        "id": 5,
        "agent_id": 3,
        "skill_code": "data_analysis",
        "skill_name": "Анализ данных",
        "description": "Анализирует наборы данных",
        "level": 5,
    }]


def test_dispatcher_candidates_uses_read_only_get(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method, timeout))
        return FakeResponse({
            "skill_code": "data_analysis",
            "min_level": 4,
            "total": 1,
            "candidates": [{
                "agent_id": 3,
                "name": "Analyst",
                "role": "Analyst",
                "status": "idle",
                "skill_code": "data_analysis",
                "skill_name": "Анализ данных",
                "level": 5,
                "active_assignments": 0,
            }],
        })

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    result = json.loads(ai_office.get_ai_office_dispatcher_candidates("data_analysis", 4))
    assert result["total"] == 1
    assert result["candidates"][0]["name"] == "Analyst"
    assert calls == [(
        "http://127.0.0.1:8000/dispatcher/candidates?skill_code=data_analysis&min_level=4",
        "GET",
        ai_office.READ_TIMEOUT_SECONDS,
    )]


def test_dispatcher_candidates_rejects_invalid_input_without_network(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Network must not be called for invalid input")

    monkeypatch.setattr(ai_office, "urlopen", fail_if_called)
    for skill_code, min_level in [("", 1), ("bad skill", 1), ("data_analysis", 0),
                                  ("data_analysis", 6), ("data_analysis", True)]:
        with pytest.raises(ValueError):
            ai_office.get_ai_office_dispatcher_candidates(skill_code, min_level)


def test_read_allowlist_rejects_mutation_and_unknown_paths():
    for path in ["/assignments/31", "/capabilities/1/level", "/dispatcher/candidates",
                 "/dispatcher/candidates?skill_code=data_analysis&min_level=6",
                 "/dispatcher/candidates?skill_code=data_analysis&min_level=1&extra=x",
                 "http://example.com/agents"]:
        with pytest.raises(ValueError):
            ai_office._get_json(path)



def test_read_allowlist_accepts_only_task_messages_and_events(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method, timeout))
        return FakeResponse([])

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    assert ai_office._get_json("/tasks/101/messages") == []
    assert ai_office._get_json("/tasks/101/events") == []
    assert len(calls) == 2
    for path in ["/tasks/0/messages", "/tasks/101/messages?x=1",
                 "/tasks/101/unknown", "/tasks/101/events/1",
                 "http://example.com/tasks/101/messages"]:
        with pytest.raises(ValueError):
            ai_office._get_json(path)


def test_get_assignment_returns_result_and_error_without_mutation(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method))
        return FakeResponse([
            {"id": 1, "task_id": 2, "agent_id": 3, "status": "failed",
             "result": "Сформированный отчёт", "error": "Ошибка обработки",
             "instructions": "Не передавать в JARVIS"},
            {"id": 2, "task_id": 3, "agent_id": 4, "status": "completed", "result": "ok"},
        ])

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    result = json.loads(ai_office.get_ai_office_assignment(1))
    assert result["result"] == "Сформированный отчёт"
    assert result["error"] == "Ошибка обработки"
    assert result["status"] == "failed"
    assert "instructions" not in result
    assert calls == [("http://127.0.0.1:8000/assignments", "GET")]


def test_get_assignment_rejects_invalid_or_missing_ids(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Invalid ID must not call network")

    monkeypatch.setattr(ai_office, "urlopen", fail_if_called)
    for assignment_id in (0, -1, "1", True, None):
        with pytest.raises(ValueError):
            ai_office.get_ai_office_assignment(assignment_id)

    monkeypatch.setattr(ai_office, "urlopen", lambda request, timeout: FakeResponse([]))
    with pytest.raises(RuntimeError, match="не найдено"):
        ai_office.get_ai_office_assignment(1)


def test_get_assignment_truncates_oversized_text_result(monkeypatch):
    monkeypatch.setattr(
        ai_office, "urlopen",
        lambda request, timeout: FakeResponse([{"id": 1, "result": "x" * 17000}]),
    )
    result = json.loads(ai_office.get_ai_office_assignment(1))
    assert len(result["result"]) == 16000
    assert result["result_truncated"] is True


@pytest.mark.parametrize(
    ("function", "path", "payload"),
    [
        (ai_office.get_ai_office_task_messages, "/tasks/22/messages", [{"content": "Привет"}]),
        (ai_office.get_ai_office_task_events, "/tasks/22/events", [{"event_type": "failed"}]),
    ],
)
def test_task_diagnostics_are_read_only(function, path, payload, monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.method, timeout))
        return FakeResponse(payload)

    monkeypatch.setattr(ai_office, "urlopen", fake_urlopen)
    result = json.loads(function(22))
    assert result == payload
    assert calls == [(f"http://127.0.0.1:8000{path}", "GET", ai_office.READ_TIMEOUT_SECONDS)]


@pytest.mark.parametrize(
    "function",
    [ai_office.get_ai_office_task_messages, ai_office.get_ai_office_task_events],
)
def test_task_diagnostics_reject_invalid_ids(function, monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Invalid ID must not call network")

    monkeypatch.setattr(ai_office, "urlopen", fail_if_called)
    for task_id in (0, -1, "22", True, None):
        with pytest.raises(ValueError):
            function(task_id)
