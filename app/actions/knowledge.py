"""Поиск фактов в Википедии и чтение открытых веб-страниц."""

import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from app.memory.word_roots import meaningful_roots
from app.secure_connection import SECURE_CONTEXT
from app.understanding.text_tools import normalize_text

TIMEOUT_SECONDS = 8
DOWNLOAD_ATTEMPTS = 2
MAX_PAGE_BYTES = 1_500_000
MAX_PAGE_TEXT = 7000
WIKIPEDIA_URL = "https://ru.wikipedia.org/w/api.php"
USER_AGENT = "desktop-assistant/1.0"

QUESTION_WORDS = set("""
а и ну же ли кто что такое такой такая такие где когда почему зачем как какой какая какое какие
сколько чем это расскажи объясни мне про о об скажи пожалуйста знаешь ты значит
""".split())
# Начало статьи отвечает только на вопросы «кто это» и «что это». Для вопросов
# «почему» или «когда» поиск часто находит похожее, но неправильное.
DEFINITION_QUESTION = re.compile(
    r"^(?:а\s+)?(?:кто\s+так(?:ой|ая|ие)|что\s+тако(?:е|й)|"
    r"(?:расскажи|объясни)(?:\s+мне)?\s+(?:про|о|об|что\s+такое|кто\s+такой))\s+\S"
)
STRESS_MARK = "\u0301"
HIDDEN_TAGS = {"script", "style", "noscript", "svg", "template"}
LINE_TAGS = {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "title", "article", "section"}


class KnowledgeProblem(Exception):
    """Информацию найти или прочитать не удалось."""


def check_public_address(url: str) -> None:
    """Пропускает только обычные сайты, а не файлы и устройства домашней сети."""
    try:
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as error:
        raise KnowledgeProblem("неправильный адрес страницы") from error
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise KnowledgeProblem("можно читать только обычные веб-страницы")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parts.hostname, port)}
    except OSError as error:
        raise KnowledgeProblem("такой сайт не найден") from error
    # За обычным названием сайта может скрываться адрес роутера или этого компьютера.
    if not all(ipaddress.ip_address(address.split("%")[0]).is_global for address in addresses):
        raise KnowledgeProblem("страницы домашней сети читать нельзя")


class _SafeRedirects(HTTPRedirectHandler):
    """Проверяет каждый новый адрес, если сайт перенаправляет на другую страницу."""

    def redirect_request(self, request, response, code, message, headers, new_url):
        """Не даёт сайту перенаправить запрос в домашнюю сеть."""
        check_public_address(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def encode_address(url: str) -> str:
    """Кодирует русские буквы в адресе. То, что уже закодировано, не меняет."""
    try:
        parts = urlsplit(url.strip())
        host = parts.netloc.encode("idna").decode("ascii")
    except ValueError as error:
        raise KnowledgeProblem("адрес записан неправильно") from error
    path = quote(parts.path, safe="/%:@!$&'()*+,;=~-._")
    query = quote(parts.query, safe="/%:@!$&'()*+,;=~-._?")
    return urlunsplit((parts.scheme, host, path, query, ""))


def download(url: str, max_bytes: int = MAX_PAGE_BYTES) -> tuple[bytes, str, str]:
    """Возвращает содержимое, тип и кодировку страницы или файла."""
    url = encode_address(url)
    check_public_address(url)
    request = Request(url, headers={"User-Agent": USER_AGENT})
    opener = build_opener(_SafeRedirects, HTTPSHandler(context=SECURE_CONTEXT))
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                content_type = response.headers.get_content_type()
                encoding = response.headers.get_content_charset() or "utf-8"
                return response.read(max_bytes), content_type, encoding
        except (OSError, ValueError) as error:
            # Чтение ничего не меняет, поэтому после обрыва связи его можно повторить.
            # Если сайт ответил ошибкой, повтор не поможет.
            can_retry = isinstance(error, OSError) and not isinstance(error, HTTPError)
            if not can_retry or attempt == DOWNLOAD_ATTEMPTS:
                raise KnowledgeProblem("сайт не отвечает или не разрешает чтение") from error
    raise KnowledgeProblem("сайт не отвечает")


class _TextCollector(HTMLParser):
    """Собирает видимый текст страницы без скриптов и стилей."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag, attrs):
        """Запоминает начало скрытой части и переносы строк."""
        if tag in HIDDEN_TAGS:
            self._hidden_depth += 1
        elif tag in LINE_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        """Отмечает конец скрытой части."""
        if tag in HIDDEN_TAGS and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data):
        """Сохраняет текст, если он виден на странице."""
        if not self._hidden_depth:
            self.parts.append(data)


def html_to_text(page: str) -> str:
    """Превращает HTML в обычный текст без пустых строк."""
    collector = _TextCollector()
    collector.feed(page)
    lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(collector.parts).split("\n"))
    return "\n".join(line for line in lines if line)


def read_page(url: str) -> str:
    """Возвращает текст открытой веб-страницы."""
    content, content_type, encoding = download(url)
    if content_type not in ("text/html", "text/plain", "application/xhtml+xml"):
        raise KnowledgeProblem("по этому адресу не текстовая страница")
    try:
        text = content.decode(encoding, errors="replace")
    except LookupError:
        # Сайт мог указать кодировку, которой не существует.
        text = content.decode("utf-8", errors="replace")
    return (text if content_type == "text/plain" else html_to_text(text))[:MAX_PAGE_TEXT]


def search_words(question: str) -> str:
    """Оставляет в вопросе только слова, нужные для поиска."""
    return " ".join(word for word in normalize_text(question).split() if word not in QUESTION_WORDS)


def choose_article(query: str, articles: list[dict]) -> dict | None:
    """Выбирает статью, в названии которой есть все важные слова вопроса."""
    roots = meaningful_roots(query)
    if not roots:
        return None
    for article in articles:
        if article.get("extract") and roots <= meaningful_roots(article.get("title", "")):
            return article
    return None


def search_wikipedia(query: str) -> list[dict]:
    """Возвращает статьи с кратким содержанием, самые подходящие идут первыми."""
    parameters = {
        "action": "query", "format": "json", "formatversion": 2, "generator": "search",
        "gsrsearch": query, "gsrlimit": 4, "prop": "extracts", "exintro": 1,
        "explaintext": 1, "exlimit": "max",
    }
    content, _, _ = download(f"{WIKIPEDIA_URL}?{urlencode(parameters)}")
    try:
        pages = json.loads(content).get("query", {}).get("pages", [])
    except (ValueError, AttributeError) as error:
        raise KnowledgeProblem("Википедия прислала непонятный ответ") from error
    return sorted(pages, key=lambda page: page.get("index", 0))


def _first_sentence(text: str) -> str:
    """Возвращает первое предложение без ударений и пояснений в скобках."""
    text = text.replace(STRESS_MARK, "")
    # Скобки бывают вложенными, поэтому убираем их слоями, начиная с внутренних.
    previous = ""
    while previous != text:
        previous, text = text, re.sub(r"\s*\([^()]*\)", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Три буквы перед точкой не дают разделить текст после сокращений вроде «г.» и «А.».
    return re.split(r"(?<=[а-яёa-z0-9]{3}[.!?])\s+(?=[А-ЯЁA-Z])", text)[0]


def find_short_answer(question: str) -> str | None:
    """Коротко отвечает на вопросы «кто такой» и «что такое» по Википедии."""
    if not DEFINITION_QUESTION.match(normalize_text(question)):
        return None
    query = search_words(question)
    article = choose_article(query, search_wikipedia(query)) if query else None
    if article is None:
        return None
    return f"{_first_sentence(article['extract'])} (Википедия, «{article['title']}»)"
