"""Проверки демо-версии окна для браузера."""

import json
from pathlib import Path

import pytest

from tools.build_demo import APP_SCRIPT, DEMO_PAGE, SOURCE_PAGE, build_demo_page

DEMO_FOLDER = Path(__file__).resolve().parent.parent / "demo"


def test_demo_page_loads_demo_answers_before_the_window_code():
    page = build_demo_page(SOURCE_PAGE.read_text(encoding="utf-8"))
    assert page.index('<base href="../user_interface/">') < page.index("<link")
    assert page.index("demo_api.js") < page.index(APP_SCRIPT)


def test_demo_page_matches_the_current_window():
    # Если окно изменилось, демо нужно пересобрать: python tools/build_demo.py
    expected = build_demo_page(SOURCE_PAGE.read_text(encoding="utf-8"))
    assert DEMO_PAGE.read_text(encoding="utf-8") == expected


def test_page_without_window_code_is_refused():
    with pytest.raises(ValueError):
        build_demo_page("<html><head></head><body></body></html>")


def test_recorded_answers_have_everything_the_window_needs():
    data = json.loads((DEMO_FOLDER / "replies.json").read_text(encoding="utf-8"))
    assert data["replies"] and data["starters"] and data["games"]
    for item in data["replies"]:
        assert item["request"] and item["reply"]["text"]
        if item.get("page"):
            assert (DEMO_FOLDER / "pages" / item["page"]).is_file()
