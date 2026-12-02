"""Информация из интернета: статьи, новости и курсы валют.

Запросы идут только на сайты из этого файла. Поэтому чужой текст не может
заставить Джарвиса отправить данные на другой адрес.
"""

import json
import re
from typing import Callable
from urllib.parse import quote, urlencode
from xml.etree import ElementTree

from app.actions.knowledge import KnowledgeProblem, download, html_to_text
from app.memory.word_roots import meaningful_roots

WIKIPEDIA_SITES = {"ru": "https://ru.wikipedia.org", "en": "https://en.wikipedia.org"}
ARTICLES_PER_SITE = 2
MAX_ARTICLE_LENGTH = 3600

NEWS_FEEDS = {
    "ТАСС": "https://tass.ru/rss/v2.xml",
    "Хабр": "https://habr.com/ru/rss/news/",
    "N + 1": "https://nplus1.ru/rss",
}
# Читается только для новостей о космосе: в общих лентах их бывает ноль за день.
SPACE_FEED = ("Хабр · Астрономия", "https://habr.com/ru/rss/hubs/astronomy/articles/")
MAX_NEWS = 10
MAX_NEWS_TEXT = 250

CURRENCY_URL = "https://www.cbr.ru/scripts/XML_daily.asp"
MAIN_CURRENCIES = ("USD", "EUR", "CNY")

Get = Callable[[str], tuple[bytes, str, str]]


def _parse_xml(content: bytes) -> ElementTree.Element:
    # Описания внутри XML могут раздуть маленький файл до гигабайтов, а в лентах они не нужны.
    if b"<!ENTITY" in content.upper():
        raise KnowledgeProblem("сайт прислал подозрительный ответ")
    try:
        return ElementTree.fromstring(content)
    except (ElementTree.ParseError, LookupError, ValueError) as error:
        raise KnowledgeProblem("сайт прислал непонятный ответ") from error


def _find_articles(site: str, query: str, get: Get) -> list[dict]:
    def ask(**parameters) -> dict:
        address = urlencode({"action": "query", "format": "json", "formatversion": 2, **parameters})
        content, _, _ = get(f"{site}/w/api.php?{address}")
        try:
            return json.loads(content).get("query", {})
        except (ValueError, AttributeError) as error:
            raise KnowledgeProblem("Википедия прислала непонятный ответ") from error

    articles = []
    for found in ask(list="search", srsearch=query, srlimit=ARTICLES_PER_SITE).get("search", []):
        # Полный текст Википедия отдаёт только по одной статье за запрос.
        pages = ask(prop="extracts", explaintext=1, pageids=found["pageid"]).get("pages", [])
        text = pages[0].get("extract", "") if pages else ""
        if text:
            title = pages[0].get("title", "")
            articles.append({
                "title": title, "text": re.sub(r"\n{2,}", "\n", text)[:MAX_ARTICLE_LENGTH],
                "source": f"{site}/wiki/{quote(title.replace(' ', '_'))}",
            })
    return articles


def research(query: str, language: str = "ru", get: Get = download) -> list[dict]:
    """Возвращает подробные статьи. Если на русском ничего нет, ищет на английском."""
    languages = [language] if language == "en" else ["ru", "en"]
    for name in languages:
        articles = _find_articles(WIKIPEDIA_SITES[name], query, get)
        if articles:
            return articles
    raise KnowledgeProblem("по этому запросу ничего не нашлось")


# Слова темы часто нет в самой новости, зато эти ленты целиком посвящены таким темам.
TOPIC_FEEDS = (
    (re.compile(r"технолог|\bit\b|\bит\b|айти|программ|компьютер|гаджет", re.IGNORECASE), ("Хабр",)),
    (re.compile(r"наук|научн|открыти", re.IGNORECASE), ("N + 1",)),
)
# В новостях о космосе само слово «космос» встречается редко: пишут про МКС, ракеты и Марс.
# Поэтому такие новости ищем по словам темы во всех лентах.
TOPIC_WORDS = (
    (re.compile(r"космо|космич|астроном", re.IGNORECASE), re.compile(
        # Только начало слова: иначе «оскорбит» нашлось бы по «орбит».
        r"(?<![а-яёa-z])(?:космо|космич|мкс|ракета-носит|спутник|орбит|луна|луны|луну|лунн|марс|"
        r"юпитер|сатурн|венер|nasa|наса|роскосмос|spacex|астроном|телескоп|планет|звёзд|звезд|"
        r"галакти|астероид|комет|солнечн|космонавт|астронавт)", re.IGNORECASE)),
)


def _find_topic_feeds(topic: str) -> set[str]:
    return {name for words, names in TOPIC_FEEDS if words.search(topic) for name in names}


def get_news(topic: str = "", get: Get = download) -> list[dict]:
    """Читает свежие новости. Одна неработающая лента не мешает остальным."""
    roots = meaningful_roots(topic)
    topic_feeds = _find_topic_feeds(topic)
    topic_words = next((words for asked, words in TOPIC_WORDS if asked.search(topic)), None)
    sources = dict(NEWS_FEEDS)
    if topic_words:
        sources[SPACE_FEED[0]] = SPACE_FEED[1]
        topic_feeds.add(SPACE_FEED[0])
    feeds = []
    for source, url in sources.items():
        try:
            items = _parse_xml(get(url)[0]).iter("item")
        except KnowledgeProblem:
            continue
        news = []
        for item in items:
            title = html_to_text(item.findtext("title") or "")
            text = html_to_text(item.findtext("description") or "")[:MAX_NEWS_TEXT]
            if topic_words and source not in topic_feeds:
                is_suitable = bool(topic_words.search(f"{title} {text}"))
            else:
                is_suitable = (
                    not roots or source in topic_feeds or roots <= meaningful_roots(f"{title} {text}")
                )
            if title and is_suitable:
                news.append({
                    "title": title, "text": text, "source": source,
                    "link": (item.findtext("link") or "").strip(),
                    "date": (item.findtext("pubDate") or "").strip(),
                })
        feeds.append(news)
    if not feeds:
        raise KnowledgeProblem("новостные сайты не отвечают")
    # Берём новости по очереди, чтобы одна лента не вытеснила остальные.
    longest = max(len(news) for news in feeds)
    mixed = [news[index] for index in range(longest) for news in feeds if index < len(news)]
    if not mixed:
        raise KnowledgeProblem("свежих новостей на эту тему нет")
    return mixed[:MAX_NEWS]


def get_currency(code: str = "", get: Get = download) -> str:
    """Возвращает официальный курс Банка России."""
    root = _parse_xml(get(CURRENCY_URL)[0])
    rates = {}
    for item in root.iter("Valute"):
        try:
            rates[item.findtext("CharCode")] = (
                item.findtext("Name"), int(item.findtext("Nominal")),
                float(item.findtext("Value").replace(",", ".")),
            )
        except (AttributeError, TypeError, ValueError):
            continue
    codes = [code.strip().upper()] if code.strip() else MAIN_CURRENCIES
    lines = [
        f"{name} ({nominal} {currency}) — {value:.2f} ₽"
        for currency in codes if currency in rates
        for name, nominal, value in [rates[currency]]
    ]
    if not lines:
        raise KnowledgeProblem("такой валюты в списке Банка России нет")
    return f"Курс Банка России на {root.get('Date', 'сегодня')}: {'; '.join(lines)}"
