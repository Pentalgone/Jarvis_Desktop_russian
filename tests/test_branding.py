"""Проверки брендинга персональной версии JARVIS."""

from pathlib import Path

from app.about import AUTHOR, AUTHOR_LINK, AUTHOR_URL
from app.assistant_rules import SYSTEM_PROMPT

PROJECT = Path(__file__).resolve().parent.parent


def test_personal_version_uses_pentalgone_branding():
    assert AUTHOR == "Pentalgone"
    assert AUTHOR_LINK == "github.com/Pentalgone"
    assert AUTHOR_URL == "https://github.com/Pentalgone"


def test_assistant_identifies_the_personal_version_correctly():
    assert "Pentalgone" in SYSTEM_PROMPT
    assert "github.com/Pentalgone" in SYSTEM_PROMPT
    assert "truealex2011" not in SYSTEM_PROMPT


def test_user_interface_displays_personal_branding_and_voice_not_agent_choice():
    page = (PROJECT / "user_interface" / "index.html").read_text(encoding="utf-8")
    assert "Персональная версия Pentalgone" in page
    assert "github.com/Pentalgone" in page
    assert "Выберите голос и прослушайте пример" in page
    assert "послушать других агентов и выбрать нового" not in page


def test_executable_company_name_is_pentalgone():
    version = (PROJECT / "version_info.txt").read_text(encoding="utf-8")
    assert 'StringStruct("CompanyName", "Pentalgone")' in version
