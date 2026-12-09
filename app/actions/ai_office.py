"""Подключение к локальному AI Office.

Чтение доступно через GET. Создание задачи и запуск рабочего цикла выполняются
отдельными подтверждаемыми действиями. Автоматических повторов POST нет.
"""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import parse_qs, urlencode, urlsplit

BASE_URL = "http://127.0.0.1:8000"
READ_TIMEOUT_SECONDS = 3
CREATE_TIMEOUT_SECONDS = 120
ACTION_TIMEOUT_SECONDS = 10
MAX_AGENTS = 50
MAX_TASKS = 20
MAX_ASSIGNMENTS = 200
MAX_CAPABILITIES = 200
MAX_TASK_REQUEST_LENGTH = 8000


def _decode_json(response):
    try:
        return json.loads(response.read().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("AI Office вернул ответ в неизвестном формате.") from None


def _get_json(path: str):
    """Получает JSON только с фиксированного локального адреса и разрешённых GET-путей."""
    parsed = urlsplit(path)
    allowed_paths = {
        "/health", "/agents", "/tasks", "/assignments", "/capabilities"
    }
    allowed = (
        not parsed.scheme and not parsed.netloc and not parsed.fragment
        and parsed.path in allowed_paths and not parsed.query
    )
    is_candidates = parsed.path == "/dispatcher/candidates"
    is_relative = not parsed.scheme and not parsed.netloc and not parsed.fragment
    if is_candidates and is_relative:
        try:
            params = parse_qs(parsed.query, strict_parsing=True)
            allowed = (
                set(params) == {"skill_code", "min_level"}
                and len(params["skill_code"]) == 1
                and len(params["min_level"]) == 1
                and 1 <= int(params["min_level"][0]) <= 5
                and 0 < len(params["skill_code"][0]) <= 100
            )
        except (ValueError, KeyError):
            allowed = False
    if (not allowed and not parsed.scheme and not parsed.netloc and not parsed.fragment
            and re.fullmatch(r"/tasks/[1-9][0-9]*/(messages|events)", parsed.path)
            and not parsed.query):
        allowed = True
    if (not allowed and not parsed.scheme and not parsed.netloc and not parsed.fragment
            and parsed.path.startswith("/ai/runs/") and not parsed.query):
        run_id = parsed.path.removeprefix("/ai/runs/")
        allowed = run_id.isdigit() and int(run_id) > 0
    if not allowed:
        raise ValueError("Недопустимый адрес AI Office.")
    request = Request(f"{BASE_URL}{path}", method="GET")
    try:
        with urlopen(request, timeout=READ_TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise RuntimeError(f"AI Office вернул HTTP {response.status}.")
            return _decode_json(response)
    except HTTPError as error:
        raise RuntimeError(f"AI Office вернул HTTP {error.code}.") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError(
            "Не удалось связаться с AI Office. Проверь, запущен ли сервер "
            "по адресу http://127.0.0.1:8000."
        ) from None


def _post_json(path: str, payload: dict):
    """Выполняет только явно разрешённое создание задачи; повторять POST автоматически нельзя."""
    if path != "/ai/tasks/execute":
        raise ValueError("Недопустимый адрес AI Office для записи.")
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"{BASE_URL}{path}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=CREATE_TIMEOUT_SECONDS) as response:
            if response.status not in {200, 201}:
                raise RuntimeError(f"AI Office вернул HTTP {response.status}.")
            return _decode_json(response)
    except HTTPError as error:
        try:
            detail = json.loads(error.read().decode("utf-8")).get("detail")
        except (AttributeError, UnicodeDecodeError, json.JSONDecodeError):
            detail = None
        message = str(detail)[:500] if detail else f"HTTP {error.code}"
        raise RuntimeError(f"AI Office не создал задачу: {message}") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError(
            "Не удалось получить ответ AI Office. Не отправляй эту задачу повторно, "
            "пока не проверишь список задач: сервер мог успеть её создать."
        ) from None


def _post_empty(path: str):
    """Ставит в очередь только рабочий цикл конкретной основной задачи."""
    prefix = "/ai/tasks/"
    suffix = "/run"
    has_task_path = path.startswith(prefix) and path.endswith(suffix)
    task_id_text = path[len(prefix):-len(suffix)] if has_task_path else ""
    if not task_id_text.isdigit() or int(task_id_text) <= 0:
        raise ValueError("Недопустимый адрес запуска AI Office.")
    request = Request(f"{BASE_URL}{path}", method="POST")
    try:
        with urlopen(request, timeout=ACTION_TIMEOUT_SECONDS) as response:
            if response.status not in {200, 202}:
                raise RuntimeError(f"AI Office вернул HTTP {response.status}.")
            return _decode_json(response)
    except HTTPError as error:
        try:
            detail = json.loads(error.read().decode("utf-8")).get("detail")
        except (AttributeError, UnicodeDecodeError, json.JSONDecodeError):
            detail = None
        message = str(detail)[:500] if detail else f"HTTP {error.code}"
        raise RuntimeError(f"AI Office не поставил задачу в очередь: {message}") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError(
            "Не удалось получить подтверждение запуска. Рабочий цикл мог попасть "
            "в очередь. Не запускай повторно, сначала проверь состояние задачи."
        ) from None


def check_ai_office() -> str:
    """Проверяет доступность локального сервера AI Office без изменений."""
    data = _get_json("/health")
    if not isinstance(data, dict) or data.get("status") != "healthy":
        return "AI Office ответил, но не подтвердил готовность сервера."
    return "AI Office доступен: сервер работает."


def list_ai_office_agents() -> str:
    """Возвращает только ID, имя, роль и статус сотрудников AI Office."""
    data = _get_json("/agents")
    if not isinstance(data, list):
        raise RuntimeError("AI Office вернул некорректный список сотрудников.")

    agents = []
    for item in data[:MAX_AGENTS]:
        if not isinstance(item, dict):
            continue
        agents.append({
            "id": item.get("id"),
            "name": item.get("name", "Без имени"),
            "role": item.get("role", "Роль не указана"),
            "status": item.get("status", "неизвестен"),
        })

    if not agents:
        return "В AI Office пока не найдено сотрудников."
    return json.dumps(agents, ensure_ascii=False, indent=2)


def list_ai_office_assignments() -> str:
    """Возвращает безопасную сводку последних назначений без инструкций и результатов."""
    data = _get_json("/assignments")
    if not isinstance(data, list):
        raise RuntimeError("AI Office вернул некорректный список назначений.")

    assignments = []
    for item in data[:MAX_ASSIGNMENTS]:
        if not isinstance(item, dict):
            continue
        assignments.append({
            "id": item.get("id"),
            "task_id": item.get("task_id"),
            "agent_id": item.get("agent_id"),
            "assigned_by_agent_id": item.get("assigned_by_agent_id"),
            "status": item.get("status", "неизвестен"),
            "created_at": item.get("created_at"),
            "has_result": bool(item.get("result")),
        })

    if not assignments:
        return "В AI Office пока нет назначений."
    return json.dumps(assignments, ensure_ascii=False, indent=2)


def list_ai_office_capabilities() -> str:
    """Возвращает компетенции сотрудников: код, название и уровень."""
    data = _get_json("/capabilities")
    if not isinstance(data, list):
        raise RuntimeError("AI Office вернул некорректный список компетенций.")

    capabilities = []
    for item in data[:MAX_CAPABILITIES]:
        if not isinstance(item, dict):
            continue
        capabilities.append({
            "id": item.get("id"),
            "agent_id": item.get("agent_id"),
            "skill_code": item.get("skill_code"),
            "skill_name": item.get("skill_name"),
            "description": item.get("description"),
            "level": item.get("level"),
        })

    if not capabilities:
        return "В AI Office пока не указаны компетенции сотрудников."
    return json.dumps(capabilities, ensure_ascii=False, indent=2)


def get_ai_office_dispatcher_candidates(skill_code: str, min_level: int = 1) -> str:
    """Проверяет доступных исполнителей по компетенции, не создавая назначений."""
    if not isinstance(skill_code, str):
        raise ValueError("Код компетенции должен быть строкой.")
    skill_code = skill_code.strip()
    if not skill_code or len(skill_code) > 100 or not all(
        char.isalnum() or char in "_-" for char in skill_code
    ):
        raise ValueError("Укажи корректный код компетенции.")
    if isinstance(min_level, bool) or not isinstance(min_level, int) or not 1 <= min_level <= 5:
        raise ValueError("Минимальный уровень компетенции должен быть от 1 до 5.")

    query = urlencode({"skill_code": skill_code, "min_level": min_level})
    result = _get_json(f"/dispatcher/candidates?{query}")
    if not isinstance(result, dict) or not isinstance(result.get("candidates"), list):
        raise RuntimeError("AI Office вернул некорректный список кандидатов.")

    candidates = []
    for item in result["candidates"][:MAX_AGENTS]:
        if not isinstance(item, dict):
            continue
        candidates.append({
            "agent_id": item.get("agent_id"),
            "name": item.get("name"),
            "role": item.get("role"),
            "status": item.get("status"),
            "skill_code": item.get("skill_code"),
            "skill_name": item.get("skill_name"),
            "level": item.get("level"),
            "active_assignments": item.get("active_assignments"),
        })

    return json.dumps({
        "skill_code": result.get("skill_code", skill_code),
        "min_level": result.get("min_level", min_level),
        "total": result.get("total", len(candidates)),
        "candidates": candidates,
    }, ensure_ascii=False, indent=2)


def create_ai_office_task(request: str) -> str:
    """Передаёт поручение Director: создаёт план, задачи и назначения, но не запускает их."""
    if not isinstance(request, str):
        raise ValueError("Текст задачи должен быть строкой.")
    request = request.strip()
    if not request:
        raise ValueError("Опиши задачу для AI Office.")
    if len(request) > MAX_TASK_REQUEST_LENGTH:
        raise ValueError(
            f"Слишком длинная задача: максимум {MAX_TASK_REQUEST_LENGTH} символов."
        )

    result = _post_json("/ai/tasks/execute", {"request": request})
    if not isinstance(result, dict) or not isinstance(result.get("main_task"), dict):
        raise RuntimeError("AI Office вернул неожиданный ответ при создании задачи.")
    if not isinstance(result["main_task"].get("id"), int):
        raise RuntimeError("AI Office создал ответ без корректного номера основной задачи.")
    return json.dumps(result, ensure_ascii=False, indent=2)


def start_ai_office_task(task_id: int) -> str:
    """Ставит рабочий цикл основной задачи в очередь; запуск требует подтверждения."""
    if isinstance(task_id, bool) or not isinstance(task_id, int) or task_id <= 0:
        raise ValueError("Нужен положительный номер основной задачи.")
    result = _post_empty(f"/ai/tasks/{task_id}/run")
    if not isinstance(result, dict) or not isinstance(result.get("id"), int):
        raise RuntimeError("AI Office вернул неожиданный ответ при постановке запуска в очередь.")
    if result.get("task_id") != task_id:
        raise RuntimeError("AI Office вернул запуск для другой задачи. Проверь состояние вручную.")
    return json.dumps(result, ensure_ascii=False, indent=2)


def get_ai_office_run_status(run_id: int) -> str:
    """Читает состояние запуска AI Office без изменения данных."""
    if isinstance(run_id, bool) or not isinstance(run_id, int) or run_id <= 0:
        raise ValueError("Нужен положительный номер запуска.")
    result = _get_json(f"/ai/runs/{run_id}")
    if not isinstance(result, dict) or result.get("id") != run_id:
        raise RuntimeError("AI Office вернул неожиданный ответ о запуске.")
    return json.dumps(result, ensure_ascii=False, indent=2)



def get_ai_office_assignment(assignment_id: int) -> str:
    """Читает полную запись назначения, включая сформированный результат и ошибку."""
    if isinstance(assignment_id, bool) or not isinstance(assignment_id, int) or assignment_id <= 0:
        raise ValueError("Нужен положительный номер назначения.")
    data = _get_json("/assignments")
    if not isinstance(data, list):
        raise RuntimeError("AI Office вернул некорректный список назначений.")
    assignment = next(
        (item for item in data if isinstance(item, dict) and item.get("id") == assignment_id),
        None,
    )
    if assignment is None:
        raise RuntimeError(f"Назначение №{assignment_id} не найдено в списке AI Office.")
    diagnostic_fields = (
        "id", "task_id", "agent_id", "assigned_by_agent_id", "status",
        "result", "error", "created_at", "updated_at", "started_at",
        "completed_at", "attempts", "revision",
    )
    result = {key: assignment[key] for key in diagnostic_fields if key in assignment}
    # Не передаём в облачную модель исходные инструкции и контекст назначения.
    body = result.get("result")
    if isinstance(body, str) and len(body) > 16000:
        result["result"] = body[:16000]
        result["result_truncated"] = True
    return json.dumps(result, ensure_ascii=False, indent=2)


def get_ai_office_task_messages(task_id: int) -> str:
    """Читает сообщения сотрудников и системы по задаче без изменения данных."""
    if isinstance(task_id, bool) or not isinstance(task_id, int) or task_id <= 0:
        raise ValueError("Нужен положительный номер задачи.")
    data = _get_json(f"/tasks/{task_id}/messages")
    if not isinstance(data, (list, dict)):
        raise RuntimeError("AI Office вернул некорректный список сообщений.")
    return json.dumps(data, ensure_ascii=False, indent=2)


def get_ai_office_task_events(task_id: int) -> str:
    """Читает историю событий задачи без изменения данных."""
    if isinstance(task_id, bool) or not isinstance(task_id, int) or task_id <= 0:
        raise ValueError("Нужен положительный номер задачи.")
    data = _get_json(f"/tasks/{task_id}/events")
    if not isinstance(data, (list, dict)):
        raise RuntimeError("AI Office вернул некорректную историю событий.")
    return json.dumps(data, ensure_ascii=False, indent=2)


def list_ai_office_tasks() -> str:
    """Возвращает до 20 последних задач для поиска ID и проверки статуса."""
    data = _get_json("/tasks")
    if not isinstance(data, list):
        raise RuntimeError("AI Office вернул некорректный список задач.")
    tasks = []
    for item in data[:MAX_TASKS]:
        if not isinstance(item, dict):
            continue
        tasks.append({
            "id": item.get("id"),
            "title": item.get("title"),
            "status": item.get("status"),
            "parent_task_id": item.get("parent_task_id"),
            "created_at": item.get("created_at"),
        })
    if not tasks:
        return "В AI Office пока нет задач."
    return json.dumps(tasks, ensure_ascii=False, indent=2)


def get_ai_office_task(task_id: int) -> str:
    """Читает состояние основной задачи и её итоговый отчёт без изменений."""
    if isinstance(task_id, bool) or not isinstance(task_id, int) or task_id <= 0:
        raise ValueError("Нужен положительный номер задачи.")
    path = f"/tasks/{task_id}"
    request = Request(f"{BASE_URL}{path}", method="GET")
    try:
        with urlopen(request, timeout=READ_TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise RuntimeError(f"AI Office вернул HTTP {response.status}.")
            result = _decode_json(response)
    except HTTPError as error:
        raise RuntimeError(f"AI Office вернул HTTP {error.code} при чтении задачи.") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError(
            "Не удалось получить задачу из AI Office. Проверь, запущен ли сервер."
        ) from None
    if not isinstance(result, dict) or result.get("id") != task_id:
        raise RuntimeError("AI Office вернул неожиданный ответ о задаче.")
    return json.dumps({
        "id": result.get("id"),
        "title": result.get("title"),
        "description": result.get("description"),
        "status": result.get("status"),
        "parent_task_id": result.get("parent_task_id"),
        "final_report": result.get("final_report"),
    }, ensure_ascii=False, indent=2)
