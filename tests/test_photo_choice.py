"""Проверки подбора фото, новостей, недавних файлов и записи на время."""

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

from app.actions import media, research
from app.actions.document_editor import OTHER_RECENT_TYPES, list_recent_files
from app.actions.knowledge import KnowledgeProblem, encode_address
from app.actions.files import FileManager, FileProblem
from app.actions.office_documents import parse_blocks
from app.actions.pictures import search_photos
from app.assistant import Assistant
from app.assistant_rules import RECORD_REQUEST
from app.memory.fact_finder import simplify_fact


def make_page(number: int, title: str, categories: str = "", description: str = "") -> dict:
    details = {
        "LicenseShortName": "CC BY 4.0", "Artist": "Автор",
        "Categories": categories, "ImageDescription": description,
    }
    return {
        "pageid": number, "index": number, "title": f"File:{title}.jpg",
        "imageinfo": [{
            "url": "https://upload.wikimedia.org/photo.jpg", "mime": "image/jpeg",
            "width": 1200, "height": 800,
            "extmetadata": {name: {"value": value} for name, value in details.items()},
        }],
    }


def find_titles(query: str, pages: list[dict]) -> list[str]:
    answer = json.dumps({"query": {"pages": pages}}).encode()
    photos = search_photos(query, lambda url: (answer, "application/json", "utf-8"))
    return [photo.title for photo in photos]


def test_military_photos_and_paintings_are_skipped():
    pages = [
        make_page(1, "Digital security training", "Soldiers of the United States Army"),
        make_page(2, "Security", "Oil paintings of people"),
        make_page(3, "Digital security lock", "Padlocks"),
    ]
    assert find_titles("digital security", pages) == ["Digital security lock"]
    # Для доклада по истории такие фото нужны, и о них просят прямо.
    assert "Digital security training" in find_titles("army digital security", pages)


@pytest.mark.parametrize("categories", ["Tattoos of people", "Nude women", "Nazi symbols"])
def test_unsuitable_photos_are_never_shown(categories):
    assert find_titles("war tattoo", [make_page(1, "Yuri Gagarin", categories)]) == []


def test_cannabis_named_like_aurora_is_skipped():
    # Сорт конопли называется так же, как северное сияние. Такое фото уже попало в коллаж.
    pages = [
        make_page(1, "Northern-lights-flowering", "Northern Lights (cannabis)|Flowering cannabis plants",
                  "Northern Lights Cannabis"),
        make_page(2, "Northern lights in Tromsoe", "Aurora borealis in Norway"),
    ]
    assert find_titles("northern lights", pages) == ["Northern lights in Tromsoe"]


@pytest.mark.parametrize("categories", ["Cigarettes", "Beer bottles", "Marijuana plants"])
def test_drugs_tobacco_and_alcohol_are_skipped(categories):
    assert find_titles("still life", [make_page(1, "Still life", categories)]) == []


def test_closest_photo_goes_first_and_monument_last():
    pages = [
        make_page(1, "Monument to Yuri Gagarin", "Monuments"),
        make_page(2, "Rocket", description="Yuri Gagarin flew on it"),
        make_page(3, "Yuri Gagarin portrait", "Yuri Gagarin"),
    ]
    titles = find_titles("Yuri Gagarin", pages)
    assert titles == ["Yuri Gagarin portrait", "Rocket", "Monument to Yuri Gagarin"]


def test_photo_with_only_one_common_word_is_skipped():
    pages = [make_page(1, "Holon security road"), make_page(2, "Digital security key")]
    assert find_titles("digital security concept", pages) == ["Digital security key"]


def test_technology_news_need_not_contain_topic_word():
    def get(url: str):
        content = f"<rss><channel><item><title>{url}</title></item></channel></rss>"
        return content.encode(), "text/xml", "utf-8"

    assert {item["source"] for item in research.get_news("технологии", get)} == {"Хабр"}
    assert {item["source"] for item in research.get_news("наука", get)} == {"N + 1"}


def test_recent_videos_are_listed_newest_first(tmp_path):
    for number, name in enumerate(("старое.mp4", "новое.mp4", "доклад.docx")):
        path = tmp_path / name
        path.write_bytes(b"1")

        os.utime(path, (number, number))
    found = list_recent_files(tmp_path, types=OTHER_RECENT_TYPES)
    assert [path.name for path in found] == ["новое.mp4", "старое.mp4"]


def test_own_file_can_be_found_by_name(tmp_path):
    own, other = tmp_path / "own", tmp_path / "other"
    own.mkdir()
    other.mkdir()
    (own / "план.txt").write_text("1", encoding="utf-8")
    (other / "чужой.txt").write_text("1", encoding="utf-8")
    files = FileManager([own], own)
    assert files.check("план.txt") == (own / "план.txt").resolve()
    assert files.find("*") == [own / "план.txt"]
    # Выйти из разрешённой папки так нельзя.
    for path in ("..", "../other/чужой.txt", str(other / "чужой.txt")):
        with pytest.raises(FileProblem):
            files.check(path)


def make_recorder(tmp_path: Path) -> media.Recorder:
    recorder = media.Recorder(tmp_path)

    def record() -> Path:
        recorder._started.set()
        recorder._stop.wait(10)
        return tmp_path / "запись.mp4"

    recorder._record_voice = record
    return recorder


def test_recording_ends_after_requested_time(tmp_path):
    recorder = make_recorder(tmp_path)
    started = time.monotonic()
    recorder.start_voice(1)
    recorder._thread.join(5)
    assert not recorder.is_active and 0.8 < time.monotonic() - started < 4
    assert recorder.stop().name == "запись.mp4"


def test_old_timer_does_not_stop_next_recording(tmp_path):
    recorder = make_recorder(tmp_path)
    recorder.start_voice(1)
    recorder.stop()
    recorder.start_voice()
    time.sleep(1.4)
    assert recorder.is_active
    recorder.stop()


def test_video_is_written_outside_calling_thread(monkeypatch, tmp_path):
    threads = []

    def write_file(path, *arguments):
        threads.append(threading.get_ident())
        return path

    monkeypatch.setattr(media, "_write_file", write_file)
    assert media._write(tmp_path / "1.mp4", (640, 360), 25, False, lambda writer: None)
    assert threads and threads[0] != threading.get_ident()


@pytest.mark.parametrize(("title", "text", "headings"), [
    ("Юрий Гагарин", "# Юрий Алексеевич Гагарин\nТекст", []),
    ("Вулканы", "## Что такое вулканы\nТекст", ["Что такое вулканы"]),
    ("Вулканы", "# Горы\nТекст", ["Горы"]),
])
def test_document_title_is_not_repeated(title, text, headings):
    blocks = parse_blocks(title, text, {})
    assert [block.text for block in blocks if block.kind == "subheading"] == headings


def test_bold_marks_do_not_stay_in_document():
    blocks = parse_blocks("Доклад", "- **Рождение:** 1934 год", {})
    assert blocks[-1].text == "Рождение: 1934 год"


@pytest.mark.parametrize(("phrase", "arguments"), [
    ("запиши экран на 5 секунд", ("screen", 5)), ("запиши голос на 2 минуты", ("voice", 120)),
    ("запиши экран на минуту", ("screen", 60)), ("запиши экран", ("screen",)),
])
def test_recording_time_is_understood_without_ai(phrase, arguments):
    from unittest.mock import MagicMock

    jarvis = Assistant.__new__(Assistant)
    jarvis.computer = MagicMock()
    jarvis.computer.start_recording.return_value = "Запись началась"
    jarvis._say = str
    jarvis._control_recording(RECORD_REQUEST.fullmatch(phrase))
    jarvis.computer.start_recording.assert_called_once_with(*arguments)


@pytest.mark.parametrize(("mode", "is_asked"), [("allow", False), ("most", True)])
def test_shutdown_command_asks_unless_everything_is_allowed(mode, is_asked):
    jarvis = Assistant.__new__(Assistant)
    performed = []
    jarvis._get_permissions = lambda: mode
    jarvis._say = str
    jarvis._wait_for = lambda *arguments: None
    jarvis._needs_ai = lambda *arguments: False
    jarvis._perform = lambda intent, *arguments: performed.append(intent)
    reply = jarvis._run_intent("shutdown", "выключи компьютер", datetime(2026, 11, 30))
    assert (performed == []) is is_asked
    assert bool(reply and reply.needs_confirmation) is is_asked


def test_place_named_after_person_is_not_shown_first():
    pages = [
        make_page(1, "Yuri Gagarin Cosmonaut Training Center", "Yuri Gagarin cosmonaut"),
        make_page(2, "Yuri Gagarin", description="cosmonaut"),
    ]
    assert find_titles("Yuri Gagarin cosmonaut", pages)[0] == "Yuri Gagarin"


@pytest.mark.parametrize(("address", "expected"), [
    ("https://ru.wikipedia.org/wiki/Липецк",
     "https://ru.wikipedia.org/wiki/%D0%9B%D0%B8%D0%BF%D0%B5%D1%86%D0%BA"),
    ("https://ru.wikipedia.org/wiki/%D0%9B", "https://ru.wikipedia.org/wiki/%D0%9B"),
    ("https://example.com/a?b=1&c=2#part", "https://example.com/a?b=1&c=2"),
    ("https://пример.рф/", "https://xn--e1afmkfd.xn--p1ai/"),
])
def test_russian_address_is_encoded(address, expected):
    assert encode_address(address) == expected


def test_wrong_address_is_explained():
    with pytest.raises(KnowledgeProblem):
        encode_address("https://[неверно/")


@pytest.mark.parametrize(("fact", "expected"), [
    ("Пользователь любит шахматы.", ("like", "шахматы")),
    ("Пользователю не нравится дождь", ("dislike", "дождь")),
    ("Учится в 9 классе.", ("other", "Учится в 9 классе")),
    ("Имя пользователя — Алексей", ("name", "Алексей")),
    ("Имя пользователя: Алексей.", ("name", "Алексей")),
    ("Пользователя зовут Алексей", ("name", "Алексей")),
    ("Меня зовут Алексей", ("name", "Алексей")),
    ("Пользователь живёт в Липецке", ("city", "Липецк")),
])
def test_fact_from_ai_matches_fact_from_conversation(fact, expected):
    assert simplify_fact(fact) == expected


def test_space_news_are_found_without_the_word_space():
    titles = {
        "ТАСС": ["Ракета «Союз» вывела спутники на орбиту", "Курс рубля вырос"],
        "Хабр": ["Новый язык программирования"],
        "N + 1": ["Телескоп «Уэбб» снял далёкую галактику", "Биологи нашли новый вид жуков"],
    }

    def get(url: str):
        if url == research.SPACE_FEED[1]:
            return b"<rss><channel></channel></rss>", "text/xml", "utf-8"
        source = next(name for name, address in research.NEWS_FEEDS.items() if address == url)
        items = "".join(f"<item><title>{title}</title></item>" for title in titles[source])
        return f"<rss><channel>{items}</channel></rss>".encode(), "text/xml", "utf-8"

    found = {item["title"] for item in research.get_news("космос", get)}
    assert found == {"Ракета «Союз» вывела спутники на орбиту", "Телескоп «Уэбб» снял далёкую галактику"}


@pytest.mark.parametrize("title", ["Комиссия проверит оскорбительные высказывания", "Главы МИД обсудили ракеты ПВО"])
def test_space_words_inside_other_words_do_not_count(title):
    def get(url: str):
        if url == research.SPACE_FEED[1]:
            return b"<rss><channel></channel></rss>", "text/xml", "utf-8"
        return f"<rss><channel><item><title>{title}</title></item></channel></rss>".encode(), "text/xml", "utf-8"

    with pytest.raises(KnowledgeProblem):
        research.get_news("космос", get)


def test_space_feed_is_read_only_for_space_news():
    asked = []

    def get(url: str):
        asked.append(url)
        return "<rss><channel><item><title>Новость</title></item></channel></rss>".encode(), "text/xml", "utf-8"

    research.get_news("технологии", get)
    assert research.SPACE_FEED[1] not in asked
    assert any(item["source"] == research.SPACE_FEED[0] for item in research.get_news("космос", get))
