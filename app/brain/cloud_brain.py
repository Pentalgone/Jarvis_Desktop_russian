"""Связь с облачным ИИ. Если один сервис не ответил, запрос уходит в следующий."""

import json
import re
import sys
from dataclasses import dataclass, field, replace
from typing import Any, Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.brain.gigachat import GigaChatClient, GigaChatError, is_gigachat_key
from app.secure_connection import SECURE_CONTEXT

TIMEOUT_SECONDS = 40
# Презентация или документ целиком приходят в одном ответе.
MAX_ANSWER_TOKENS = 4000
MAX_ERROR_BYTES = 20_000

ERROR_MESSAGES = {
    400: "сервис не понял запрос (ошибка 400). Сформулируйте просьбу иначе и проверьте "
         "настройки сервиса",
    401: "сервис не принял ключ (ошибка 401). Проверьте ключ в настройках",
    402: "на счёте сервиса закончились деньги или токены (ошибка 402). Пополните счёт "
         "или выберите в настройках другой сервис",
    403: "сервис отказал в доступе (ошибка 403). Проверьте права ключа, оплату "
         "и доступность в вашей стране",
    404: "сервис не нашёл выбранную модель (ошибка 404). Выберите в настройках другой сервис",
    413: "просьба слишком длинная (ошибка 413). Сократите её или разделите на части",
    422: "сервис не смог обработать запрос (ошибка 422). Возможно, текст или файл "
         "слишком большой",
    429: "сработал лимит запросов (ошибка 429). Подождите минуту или выберите "
         "в настройках другой сервис",
    500: "внутри сервиса произошёл сбой (ошибка 500). Повторите через минуту",
    502: "сервер сервиса временно недоступен (ошибка 502). Повторите через минуту",
    503: "сервис перегружен (ошибка 503). Повторите через минуту",
    504: "сервис не успел ответить (ошибка 504). Повторите или сократите просьбу",
}

# По коду внутри ответа причину видно точнее, чем по номеру ошибки.
ERROR_CODE_MESSAGES = {
    "payment_required": "эта модель платная, а подходящей бесплатной не нашлось",
    "insufficient_quota": "закончился бесплатный лимит на сегодня",
    "model_api_terms_required": "сначала примите условия API на сайте сервиса",
    "region_not_supported": "сервис не работает в вашей стране",
}


class BrainError(Exception):
    """ИИ не смог ответить. Текст ошибки можно показать пользователю."""


@dataclass(frozen=True)
class Provider:
    """Сервис ИИ: адрес, модель и особенности запросов."""

    id: str
    title: str
    url: str
    model: str
    # Дополнительные поля запроса, которые есть только у этого сервиса.
    extra: dict[str, Any] = field(default_factory=dict)
    # Сервис хранит запросы и может передавать их другим.
    stores_data: bool = False
    # С чего начинаются ключи этого сервиса, если это известно.
    key_prefix: str = ""
    # Модели на замену, лучшие первыми. Берём только те, что сервис назвал бесплатными.
    alternatives: tuple[str, ...] = ()
    auth_type: str = "Bearer"
    # Дополнительные заголовки, которые есть только у этого сервиса.
    headers: dict[str, str] = field(default_factory=dict)
    # В адрес модели нужно подставить каталог пользователя.
    needs_folder: bool = False

    def with_folder(self, folder: str) -> "Provider":
        """Возвращает копию настроек сервиса для каталога пользователя."""
        return replace(
            self, model=self.model.format(folder=folder),
            headers={**self.headers, "OpenAI-Project": folder},
        )


PROVIDERS = {
    provider.id: provider
    for provider in (
        # Модели стоят от самой новой к самой простой. Следующая нужна, когда
        # у текущей закончились бесплатные токены.
        Provider("gigachat", "GigaChat", "https://api.giga.chat/v1/chat/completions",
                 "GigaChat-3-Ultra",
                 alternatives=("GigaChat-2-Max", "GigaChat-2-Pro", "GigaChat-2")),
        # Размышления у DeepSeek включены по умолчанию и замедляют короткие ответы.
        Provider("deepseek", "DeepSeek", "https://api.deepseek.com/chat/completions",
                 "deepseek-flash", {"thinking": {"type": "disabled"}}),
        # Эта модель размышляет всегда, поэтому просим делать это как можно меньше.
        Provider("groq", "Groq", "https://api.groq.com/openai/v1/chat/completions",
                 "openai/gpt-oss-120b", {"reasoning_effort": "low", "include_reasoning": False},
                 key_prefix="gsk_"),
        # По умолчанию Яндекс может сохранять запросы. Заголовок это отключает,
        # поэтому без него отправлять Алисе личные данные нельзя.
        Provider("yandex", "Алиса AI", "https://ai.api.cloud.yandex.net/v1/chat/completions",
                 "gpt://{folder}/aliceai-llm-flash", auth_type="Api-Key",
                 headers={"x-data-logging-enabled": "false"}, needs_folder=True),
        # Здесь только бесплатная модель. Замены нет нарочно: остальные модели платные.
        Provider("tokenrouter", "TokenRouter", "https://api.tokenrouter.com/v1/chat/completions",
                 "deepseek/deepseek-v4.1-flash-1017-free"),
        Provider("coarena", "CoArena", "https://coarena.ai/api/v1/chat/completions",
                 "deepseek-v4-1-flash-1017", stores_data=True, key_prefix="coa_",
                 alternatives=(
                     "gpt-6-2-sol", "gpt-6-1-sol", "gemini-4-argon", "gemini-4-carbon",
                     "kimi-k3-1-pro", "grok-4-7", "gpt-6-1-terra", "gemini-3-8-flash",
                     "kimi-k2-5", "hy4", "mimo-v2-6-pro", "mistral-large-3", "gpt-6-luna",
                     "nova-pro", "nova-2-lite", "ministral-3-14b", "ministral-3-8b",
                     "nova-lite", "ministral-3-3b",
                 )),
    )
}


if getattr(sys, "frozen", False):
    # Готовую программу получают и люди из России, а TokenRouter им недоступен.
    del PROVIDERS["tokenrouter"]


class _PaidModelError(BrainError):
    """Выбранная модель платная. Внутри список бесплатных, которые назвал сервис."""

    def __init__(self, free_models: list[str]) -> None:
        super().__init__(ERROR_CODE_MESSAGES["payment_required"])
        self.free_models = free_models


def find_key_owner(api_key: str) -> Provider | None:
    """Определяет по виду ключа, какому сервису он принадлежит."""
    if is_gigachat_key(api_key):
        return PROVIDERS["gigachat"]
    for provider in PROVIDERS.values():
        if provider.key_prefix and api_key.startswith(provider.key_prefix):
            return provider
    return None


def _explain_http_error(error: HTTPError, provider: Provider) -> BrainError:
    """Превращает ответ с ошибкой в понятное объяснение."""
    try:
        body = error.read(MAX_ERROR_BYTES).decode("utf-8", errors="replace")
    except OSError:
        body = ""
    try:
        details = json.loads(body).get("error")
        code = details.get("code") if isinstance(details, dict) else None
    except (ValueError, AttributeError):
        code = None

    if code == "payment_required":
        # Выбираем только из своего списка: ответ сервера не может подставить другую модель.
        named = [
            model for model in provider.alternatives
            if re.search(rf"(?<![\w-]){re.escape(model)}(?![\w-])", body)
        ]
        return _PaidModelError(named)
    message = ERROR_CODE_MESSAGES.get(code) if isinstance(code, str) else None
    return BrainError(message or ERROR_MESSAGES.get(error.code, f"сервис ответил ошибкой {error.code}"))


def _is_valid_message(message: Any) -> bool:
    if not isinstance(message, dict):
        return False
    content, calls = message.get("content"), message.get("tool_calls")
    has_text = isinstance(content, str) and bool(content.strip())
    return has_text or (isinstance(calls, list) and bool(calls))


class CloudBrain:
    """Отправляет разговор в сервисы по очереди, пока один не ответит."""

    def __init__(self, providers: list[tuple[Provider, str]]) -> None:
        # У каждого сервиса свой ключ, и другим сервисам он не передаётся.
        self._providers = providers
        # Найденную бесплатную модель запоминаем, чтобы не искать её каждый раз.
        self._models = {provider.id: provider.model for provider, _ in providers}
        # У GigaChat свой вход и формат действий, поэтому с ним работает отдельный класс.
        self._gigachat = {
            provider.id: GigaChatClient(api_key, (provider.model, *provider.alternatives))
            for provider, api_key in providers if provider.id == "gigachat"
        }

    @property
    def is_private(self) -> bool:
        """Можно ли передавать личные данные. Запасной сервис получает то же, что основной."""
        return not any(provider.stores_data for provider, _ in self._providers)

    def chat(self, messages: list[dict], tools: list[dict]) -> dict[str, Any]:
        """Возвращает сообщение ИИ: готовый ответ или список действий."""
        problems = []
        for provider, api_key in self._providers:
            try:
                return self._ask_provider(provider, api_key, messages, tools)
            except BrainError as error:
                problems.append(f"{provider.title}: {error}")
        raise BrainError("; ".join(problems) or "нет ключа ИИ")

    @property
    def can_use_pictures(self) -> bool:
        """С картинками работает только GigaChat, даже если основной сервис другой."""
        return "gigachat" in self._gigachat

    def describe_picture(self, picture: bytes, question: str) -> str:
        """Просит GigaChat ответить на вопрос о картинке."""
        return self._use_gigachat(lambda client: client.describe_picture(picture, question))

    def draw_picture(self, description: str) -> bytes:
        """Просит GigaChat нарисовать картинку."""
        return self._use_gigachat(lambda client: client.draw_picture(description))

    def _use_gigachat(self, action: Callable[[GigaChatClient], Any]) -> Any:
        if not self.can_use_pictures:
            raise BrainError("для картинок нужен ключ GigaChat, добавьте его в настройках")
        try:
            return action(self._gigachat["gigachat"])
        except GigaChatError as error:
            if error.status is None:
                raise BrainError(f"GigaChat: {error}") from error
            message = ERROR_MESSAGES.get(error.status, f"сервис ответил ошибкой {error.status}")
            raise BrainError(f"GigaChat: {message}") from error

    def _ask_provider(
        self, provider: Provider, api_key: str, messages: list[dict], tools: list[dict]
    ) -> dict[str, Any]:
        """Спрашивает сервис, а если модель платная, один раз пробует бесплатную."""
        if provider.id in self._gigachat:
            return self._ask_gigachat(provider.id, messages, tools)
        model = self._models[provider.id]
        try:
            return self._request(provider, api_key, model, messages, tools)
        except _PaidModelError as error:
            free_models = [name for name in error.free_models if name != model]
            if not free_models:
                raise
        answer = self._request(provider, api_key, free_models[0], messages, tools)
        self._models[provider.id] = free_models[0]
        return answer

    def _ask_gigachat(
        self, provider_id: str, messages: list[dict], tools: list[dict]
    ) -> dict[str, Any]:
        try:
            return self._gigachat[provider_id].chat(messages, tools)
        except GigaChatError as error:
            if error.status is None:
                raise BrainError(str(error)) from error
            message = ERROR_MESSAGES.get(error.status, f"сервис ответил ошибкой {error.status}")
            raise BrainError(message) from error

    @staticmethod
    def _request(
        provider: Provider, api_key: str, model: str, messages: list[dict], tools: list[dict]
    ) -> dict[str, Any]:
        body = {
            "model": model, "messages": messages, "max_tokens": MAX_ANSWER_TOKENS,
            **provider.extra,
        }
        if tools:
            body["tools"] = tools
        headers = {
            **provider.headers,
            "Content-Type": "application/json",
            # Некоторые сервисы отклоняют стандартное имя программы Python.
            "User-Agent": "desktop-assistant",
        }
        # Своему сервису ключ может быть не нужен: тогда заголовок не отправляем.
        if provider.auth_type and api_key:
            headers["Authorization"] = f"{provider.auth_type} {api_key}"
        request = Request(provider.url, data=json.dumps(body).encode("utf-8"), headers=headers)
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS, context=SECURE_CONTEXT) as response:
                message = json.load(response)["choices"][0]["message"]
        except HTTPError as error:
            raise _explain_http_error(error, provider) from error
        except OSError as error:
            raise BrainError("нет связи, проверьте интернет") from error
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise BrainError(
                "сервис прислал ответ в неизвестном формате. Повторите через минуту") from error
        if not _is_valid_message(message):
            raise BrainError("сервис прислал ответ без текста. Повторите или измените просьбу")

        # Лишние поля одного сервиса могут вызвать ошибку в другом, поэтому убираем их.
        result: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
        if message.get("tool_calls"):
            result["tool_calls"] = message["tool_calls"]
        return result
