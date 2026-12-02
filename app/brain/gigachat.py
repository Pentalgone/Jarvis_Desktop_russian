"""Подключение к GigaChat: вход, обмен сообщениями и вызов действий.

У GigaChat свой формат действий. Этот модуль переводит его в общий формат
Джарвиса и обратно, поэтому агенту не нужно знать, какой ИИ ему отвечает.
"""

import base64
import binascii
import http.client
import json
import queue
import random
import re
import ssl
import threading
import time
import uuid
from typing import Any, Callable
from urllib.parse import urlencode

from app.secure_connection import create_gigachat_context

Server = tuple[str, int]

TOKEN_SERVER: Server = ("ngw.devices.sberbank.ru", 9443)
CHAT_SERVER: Server = ("api.giga.chat", 443)
TOKEN_PATH = "/api/v2/oauth"
CHAT_PATH = "/v1/chat/completions"
FILES_PATH = "/v1/files"
PERSONAL_SCOPE = "GIGACHAT_API_PERS"

# Пропуск действует 30 минут. Меняем его раньше, чтобы он не закончился во время запроса.
TOKEN_LIFETIME_SECONDS = 25 * 60
# Через VPN связь иногда появляется не сразу. Каждую секунду начинаем ещё одну
# попытку и берём то соединение, которое открылось первым.
CONNECT_ATTEMPTS = 12
CONNECT_PAUSE_SECONDS = 1
DOWNLOAD_ATTEMPTS = 3
CONNECT_TIMEOUT_SECONDS = 6
ANSWER_TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 2_000_000
MAX_PICTURE_BYTES = 15 * 1024 * 1024
# Рисование дольше обычного ответа.
DRAWING_TIMEOUT_SECONDS = 120
# С картинками в документации работают эти модели.
PICTURE_MODELS = ("GigaChat-2-Max", "GigaChat-2-Pro")
MAX_ANSWER_TOKENS = 4000

STATUS_OK, STATUS_UNAUTHORIZED, STATUS_BUSY = 200, 401, 429
# С одним ключом GigaChat отвечает только на один запрос сразу. Если его занял
# другой компьютер, ждём с такими паузами и пробуем снова.
BUSY_PAUSES_SECONDS = (1, 2, 4, 6, 8, 10)
# Бесплатные токены этой модели закончились, или модель недоступна.
STATUSES_FOR_NEXT_MODEL = {402, 404}

# Почему GigaChat закончил ответ без текста и что с этим делать.
STOP_REASONS = {
    "blacklist": "эта тема под ограничениями GigaChat, поэтому он не ответил. "
                 "Спросите о другом или сформулируйте просьбу иначе",
    "length": "ответ не поместился в отведённую длину. Попросите ответить короче "
              "или разделите просьбу на части",
    "error": "внутри GigaChat произошёл сбой. Повторите просьбу через минуту",
}
NO_TEXT = ("сервер прислал ответ без текста и не назвал причину. "
           "Повторите просьбу или сформулируйте её иначе")
UNKNOWN_FORMAT = ("сервер прислал ответ в неизвестном формате. Обычно это временный сбой, "
                  "повторите через минуту")
CONNECTION_LOST = "связь с сервером прервалась. Проверьте интернет и VPN, затем повторите"
# На просьбу нарисовать что-нибудь по картинке GigaChat присылает пустой ответ. Тогда
# узнаём только, что на ней видно, а саму просьбу выполнит следующий шаг.
NEUTRAL_QUESTION = ("Подробно опиши, что видно на картинке: предметы, людей, цвета, "
                    "расположение и весь текст.")

# Ключ GigaChat — это пара «Client ID:Client Secret» в кодировке Base64.
UUID_PATTERN = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
KEY_CONTENT = re.compile(rf"{UUID_PATTERN}:{UUID_PATTERN}", re.IGNORECASE)
# Так в ответе обозначена нарисованная картинка.
DRAWN_PICTURE = re.compile(rf"<img[^>]*\bsrc=\"({UUID_PATTERN})\"", re.IGNORECASE)
FILE_ID = re.compile(UUID_PATTERN, re.IGNORECASE)
# Так в номере действия хранится состояние, которое нужно вернуть GigaChat.
STATE_PREFIX = "giga:"


class GigaChatError(Exception):
    """Запрос не выполнен. Если сервер ответил ошибкой, здесь есть её номер."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class EmptyAnswerError(GigaChatError):
    """GigaChat ответил, но без текста. В сообщении есть причина."""


def is_gigachat_key(api_key: str) -> bool:
    """Проверяет строение ключа, никуда его не отправляя."""
    try:
        content = base64.b64decode(api_key, validate=True).decode("ascii")
    except (binascii.Error, ValueError):
        return False
    return KEY_CONTENT.fullmatch(content) is not None


class _ConnectionRace:
    """Открывает несколько соединений и отдаёт первое готовое, а остальные закрывает."""

    def __init__(self, server: Server) -> None:
        self._server = server
        self._results: queue.Queue[http.client.HTTPSConnection | Exception] = queue.Queue()
        self._lock = threading.Lock()
        self._is_finished = False

    def run(self) -> http.client.HTTPSConnection:
        """Возвращает первое готовое соединение или сообщает, почему его нет."""
        started = failed = 0
        try:
            while failed < CONNECT_ATTEMPTS:
                if started < CONNECT_ATTEMPTS:
                    threading.Thread(target=self._connect, name="connect", daemon=True).start()
                    started += 1
                try:
                    has_more = started < CONNECT_ATTEMPTS
                    result = self._results.get(timeout=CONNECT_PAUSE_SECONDS if has_more else None)
                except queue.Empty:
                    continue
                if isinstance(result, ssl.SSLCertVerificationError):
                    # Другой сертификат может означать подмену сервера. Повторять опасно.
                    raise GigaChatError("сертификат сервера не прошёл проверку") from result
                if not isinstance(result, Exception):
                    return result
                failed += 1
        finally:
            self._finish()
        raise GigaChatError("нет связи с сервером. Если включён VPN, попробуйте его выключить")

    def _connect(self) -> None:
        host, port = self._server
        connection = http.client.HTTPSConnection(
            host, port, timeout=CONNECT_TIMEOUT_SECONDS, context=create_gigachat_context()
        )
        result: http.client.HTTPSConnection | Exception = connection
        try:
            connection.connect()
        except OSError as error:
            connection.close()
            result = error
        with self._lock:
            if not self._is_finished:
                self._results.put(result)
                return
        # Другое соединение уже выбрано, это больше не нужно.
        connection.close()

    def _finish(self) -> None:
        """Закрывает соединения, которые открылись одновременно с выбранным."""
        with self._lock:
            self._is_finished = True
        while not self._results.empty():
            result = self._results.get()
            if not isinstance(result, Exception):
                result.close()


def open_connection(server: Server) -> http.client.HTTPSConnection:
    """Открывает проверенное соединение, а при сбое пробует ещё.

    Повторяется только само подключение, пока запрос ещё не отправлен.
    Поэтому одно и то же действие не может выполниться дважды.
    """
    connection = _ConnectionRace(server).run()
    connection.sock.settimeout(ANSWER_TIMEOUT_SECONDS)
    return connection


def _request(
    method: str, server: Server, path: str, body: bytes | None, headers: dict[str, str],
    timeout: int = ANSWER_TIMEOUT_SECONDS, max_bytes: int = MAX_RESPONSE_BYTES,
) -> tuple[int, bytes]:
    """Отправляет запрос один раз. http.client не переходит на другие адреса с ключом."""
    connection = open_connection(server)
    try:
        socket = getattr(connection, "sock", None)
        if socket is not None:
            socket.settimeout(timeout)
        connection.request(method, path, body=body, headers={
            "Accept": "application/json", "User-Agent": "desktop-assistant", **headers,
        })
        response = connection.getresponse()
        return response.status, response.read(max_bytes)
    except (OSError, http.client.HTTPException) as error:
        raise GigaChatError(CONNECTION_LOST) from error
    finally:
        connection.close()


def _post(
    server: Server, path: str, body: bytes, headers: dict[str, str],
    timeout: int = ANSWER_TIMEOUT_SECONDS,
) -> tuple[int, Any]:
    """Отправляет данные и читает ответ в формате JSON."""
    status, content = _request("POST", server, path, body, headers, timeout)
    try:
        return status, json.loads(content)
    except ValueError:
        return status, None


def _parse_arguments(arguments: Any) -> dict[str, Any]:
    """GigaChat может прислать параметры объектом или строкой JSON."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            return {}
    return arguments if isinstance(arguments, dict) else {}


def convert_messages(messages: list[dict]) -> list[dict]:
    """Переводит разговор в формат GigaChat.

    За один шаг GigaChat вызывает только одно действие. Если другой сервис
    вызвал сразу несколько, каждое превращается в отдельную пару «вызов — результат».
    """
    converted: list[dict] = []
    calls: dict[str, dict] = {}
    for message in messages:
        if message.get("tool_calls"):
            # Вызов добавим вместе с результатом, чтобы они шли друг за другом.
            calls.update({call["id"]: call for call in message["tool_calls"]})
        elif message["role"] == "tool":
            call = calls.get(message["tool_call_id"])
            if call is None:
                continue
            name = call["function"]["name"]
            request: dict[str, Any] = {
                "role": "assistant", "content": "",
                "function_call": {
                    "name": name, "arguments": _parse_arguments(call["function"]["arguments"]),
                },
            }
            if call["id"].startswith(STATE_PREFIX):
                # После состояния стоит случайная часть, из-за которой номер не повторяется.
                request["functions_state_id"] = call["id"][len(STATE_PREFIX):].split("|")[0]
            result = json.dumps({"result": message["content"]}, ensure_ascii=False)
            converted += [request, {"role": "function", "name": name, "content": result}]
        else:
            converted.append({"role": message["role"], "content": message["content"]})
    return converted


def convert_answer(data: Any) -> dict[str, Any]:
    """Переводит ответ GigaChat в общий формат."""
    try:
        choice = data["choices"][0]
        message = choice["message"]
        reason = choice.get("finish_reason")
        content = message.get("content") or ""
        call = message.get("function_call")
        name = call["name"] if call else ""
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise GigaChatError(UNKNOWN_FORMAT) from error
    if not isinstance(content, str) or not isinstance(name, str):
        raise GigaChatError(UNKNOWN_FORMAT)

    result: dict[str, Any] = {"role": "assistant", "content": content}
    if name:
        unique_part = uuid.uuid4().hex[:8]
        state = message.get("functions_state_id")
        call_id = f"{STATE_PREFIX}{state}|{unique_part}" if isinstance(state, str) else unique_part
        result["tool_calls"] = [{
            "id": call_id, "type": "function",
            "function": {
                "name": name,
                "arguments": json.dumps(
                    _parse_arguments(call.get("arguments")), ensure_ascii=False
                ),
            },
        }]
    elif not content.strip():
        explanation = STOP_REASONS.get(reason) if isinstance(reason, str) else None
        raise EmptyAnswerError(explanation or NO_TEXT)
    return result


class GigaChatClient:
    """Получает временный пропуск и отправляет запросы по одному."""

    def __init__(self, api_key: str, models: tuple[str, ...]) -> None:
        self._api_key = api_key
        self._models = models
        self._model_index = 0
        self._token = ""
        self._token_expires_at = 0.0
        # Физлицам GigaChat разрешает только один запрос одновременно.
        self._lock = threading.Lock()

    def chat(self, messages: list[dict], tools: list[dict]) -> dict[str, Any]:
        """Возвращает ответ или действие, которое выбрал GigaChat."""
        body: dict[str, Any] = {
            "messages": convert_messages(messages), "max_tokens": MAX_ANSWER_TOKENS,
        }
        if tools:
            body["functions"] = [tool["function"] for tool in tools]
            body["function_call"] = "auto"

        with self._lock:
            while True:
                body["model"] = self._models[self._model_index]
                status, data = self._send(body)
                has_next_model = self._model_index + 1 < len(self._models)
                if status in STATUSES_FOR_NEXT_MODEL and has_next_model:
                    # Следующую модель запоминаем, чтобы не пробовать прежнюю каждый раз.
                    self._model_index += 1
                    continue
                if status != STATUS_OK:
                    raise GigaChatError("сервер ответил ошибкой", status)
                return convert_answer(data)

    def describe_picture(self, picture: bytes, question: str) -> str:
        """Отправляет картинку в формате JPEG и отвечает на вопрос о ней."""
        with self._lock:
            file_id = self._upload(picture)
            try:
                try:
                    return self._ask_about_file(file_id, question)
                except EmptyAnswerError:
                    return self._ask_about_file(file_id, NEUTRAL_QUESTION)
            finally:
                self._delete_file(file_id)

    def _ask_about_file(self, file_id: str, question: str) -> str:
        data = self._ask_picture_model({
            "messages": [{"role": "user", "content": question, "attachments": [file_id]}],
            "max_tokens": MAX_ANSWER_TOKENS,
        }, ANSWER_TIMEOUT_SECONDS)
        return convert_answer(data)["content"]

    def draw_picture(self, description: str) -> bytes:
        """Рисует картинку по описанию и возвращает содержимое файла."""
        with self._lock:
            data = self._ask_picture_model({
                "messages": [{"role": "user", "content": f"Нарисуй: {description}"}],
                # Встроенное рисование работает только в автоматическом режиме.
                "function_call": "auto",
            }, DRAWING_TIMEOUT_SECONDS)
            found = DRAWN_PICTURE.search(convert_answer(data)["content"])
            if not found:
                # Обычно так бывает, если сервис отказался рисовать на эту тему.
                raise GigaChatError(
                    "не получилось нарисовать: вместо рисунка пришёл текст. Обычно так бывает, "
                    "когда тема под ограничениями. Опишите рисунок другими словами")
            status, content = self._download(found[1])
            self._delete_file(found[1])
        if status != STATUS_OK:
            raise GigaChatError("не отдал нарисованную картинку", status)
        return content

    def _ask_picture_model(self, body: dict[str, Any], timeout: int) -> Any:
        for model in PICTURE_MODELS:
            status, data = self._send({**body, "model": model}, timeout)
            if status not in STATUSES_FOR_NEXT_MODEL:
                break
        if status != STATUS_OK:
            raise GigaChatError("сервер ответил ошибкой", status)
        return data

    def _upload(self, picture: bytes) -> str:
        boundary = uuid.uuid4().hex
        body = b"".join([
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="file"; filename="picture.jpg"\r\n',
            b"Content-Type: image/jpeg\r\n\r\n", picture,
            f"\r\n--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="purpose"\r\n\r\ngeneral',
            f"\r\n--{boundary}--\r\n".encode(),
        ])
        status, data = self._with_token(lambda token: _post(CHAT_SERVER, FILES_PATH, body, {
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        }))
        if status != STATUS_OK:
            raise GigaChatError("не принял картинку", status)
        file_id = data.get("id") if isinstance(data, dict) else None
        # Номер попадает в адрес запроса, поэтому проверяем его строение.
        if not isinstance(file_id, str) or not FILE_ID.fullmatch(file_id):
            raise GigaChatError(UNKNOWN_FORMAT)
        return file_id

    def _download(self, file_id: str) -> tuple[int, bytes]:
        """Скачивает рисунок. Это ничего не меняет, поэтому после обрыва можно повторить."""
        for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
            try:
                return self._with_token(lambda token: _request(
                    "GET", CHAT_SERVER, f"{FILES_PATH}/{file_id}/content", None,
                    {"Authorization": f"Bearer {token}", "Accept": "application/jpg"},
                    max_bytes=MAX_PICTURE_BYTES,
                ))
            except GigaChatError:
                if attempt == DOWNLOAD_ATTEMPTS:
                    raise
        raise GigaChatError(CONNECTION_LOST)

    def _delete_file(self, file_id: str) -> None:
        """Удаляет картинку с сервера. Если не получилось, ответ всё равно нужен."""
        try:
            self._with_token(lambda token: _post(
                CHAT_SERVER, f"{FILES_PATH}/{file_id}/delete", b"",
                {"Authorization": f"Bearer {token}"},
            ))
        except GigaChatError:
            pass

    def _send(
        self, body: dict[str, Any], timeout: int = ANSWER_TIMEOUT_SECONDS
    ) -> tuple[int, Any]:
        content = json.dumps(body, ensure_ascii=False).encode("utf-8")
        return self._with_token(lambda token: _post(CHAT_SERVER, CHAT_PATH, content, {
            "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        }, timeout))

    def _with_token(self, send: Callable[[str], tuple[int, Any]]) -> tuple[int, Any]:
        status, data = self._send_when_free(send)
        if status == STATUS_UNAUTHORIZED:
            # Сервер не принял пропуск и не выполнил запрос, поэтому его можно повторить.
            self._token = ""
            status, data = self._send_when_free(send)
        return status, data

    def _send_when_free(self, send: Callable[[str], tuple[int, Any]]) -> tuple[int, Any]:
        """Отправляет запрос, а если GigaChat занят, ждёт своей очереди."""
        status, data = send(self._get_token())
        for pause in BUSY_PAUSES_SECONDS:
            if status != STATUS_BUSY:
                break
            # Из-за случайной добавки компьютеры повторяют запрос не одновременно.
            time.sleep(pause + random.random())
            status, data = send(self._get_token())
        return status, data

    def _get_token(self) -> str:
        if self._token and time.monotonic() < self._token_expires_at:
            return self._token
        body = urlencode({"scope": PERSONAL_SCOPE}).encode("ascii")
        status, data = _post(TOKEN_SERVER, TOKEN_PATH, body, {
            "Authorization": f"Basic {self._api_key}",
            "Content-Type": "application/x-www-form-urlencoded",
            "RqUID": str(uuid.uuid4()),
        })
        if status != STATUS_OK:
            raise GigaChatError("сервер входа ответил ошибкой", status)
        token = data.get("access_token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise GigaChatError("сервер входа не прислал пропуск. Повторите через минуту")
        self._token = token
        self._token_expires_at = time.monotonic() + TOKEN_LIFETIME_SECONDS
        return token
