"""Подключение к локальному AI Office.

Чтение доступно через GET. Создание задачи выполняется отдельным POST
после явного подтверждения пользователя. Этот модуль НЕ запускает рабочий цикл.
"""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:8000"
READ_TIMEOUT_SECONDS = 3
CREATE_TIMEOUT_SECONDS = 120
MAX_AGENTS = 50
MAX_TASK_REQUEST_LENGTH = 8000


def _decode_json(response):
    try:
        return json.loads(response.read().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("AI Office вернул ответ в неизвестном формате.") from None


def _get_json(path: str):
    """Получает JSON только с фиксированного локального адреса и разрешённых GET-путей."""
    if path not in {"/health", "/agents"}:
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
        # HTTPError response body is useful for validation errors; it is not retried.
        try:
            detail = json.loads(error.read().decode("utf-8")).get("detail")
        except (AttributeError, UnicodeDecodeError, json.JSONDecodeError):
            detail = None
        message = str(detail)[:500] if detail else f"HTTP {error.code}"
        raise RuntimeError(f"AI Office не создал задачу: {message}") from None
    except (URLError, TimeoutError, OSError):
        # The server may have committed the task before the connection failed.
        raise RuntimeError(
            "Не удалось получить ответ AI Office. Не отправляй эту задачу повторно, "
            "пока не проверишь список задач: сервер мог успеть её создать."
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


def create_ai_office_task(request_text: str) -> str:
    """Передаёт поручение Director: создаёт план, задачи и назначения, но не запускает их."""
    if not isinstance(request_text, str):
        raise ValueError("Текст задачи должен быть строкой.")
    request_text = request_text.strip()
    if not request_text:
        raise ValueError("Опиши задачу для AI Office.")
    if len(request_text) > MAX_TASK_REQUEST_LENGTH:
        raise ValueError(
            f"Слишком длинная задача: максимум {MAX_TASK_REQUEST_LENGTH} символов."
        )

    result = _post_json("/ai/tasks/execute", {"request": request_text})
    if not isinstance(result, dict) or not isinstance(result.get("main_task"), dict):
        raise RuntimeError("AI Office вернул неожиданный ответ при создании задачи.")
    return json.dumps(result, ensure_ascii=False, indent=2)
