"""Безопасное подключение к локальному AI Office (только чтение).

На первом этапе разрешены только GET-запросы к localhost. Никакие задачи,
назначения или сообщения этот модуль не создаёт и не изменяет.
"""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:8000"
TIMEOUT_SECONDS = 3
MAX_AGENTS = 50


def _get_json(path: str):
    """Получает JSON только с фиксированного локального адреса AI Office."""
    if path not in {"/health", "/agents"}:
        raise ValueError("Недопустимый адрес AI Office.")
    request = Request(f"{BASE_URL}{path}", method="GET")
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise RuntimeError(f"AI Office вернул HTTP {response.status}.")
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise RuntimeError(f"AI Office вернул HTTP {error.code}.") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError(
            "Не удалось связаться с AI Office. Проверь, запущен ли сервер "
            "по адресу http://127.0.0.1:8000."
        ) from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("AI Office вернул ответ в неизвестном формате.") from None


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
