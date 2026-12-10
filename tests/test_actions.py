"""Проверки действий. Настоящие программы во время тестов не запускаются."""

from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation

from app.actions.calculator import CalculationError, calculate
from app.actions.office_documents import OfficeDocuments, Slide, plan_slides
from app.actions.program_launcher import InstalledProgram, ProgramLauncher, find_program, matches_window
from app.actions.weather import WeatherError, city_name_variants, find_place
from app.actions.web_links import resolve_address


# ---------- Калькулятор ----------

@pytest.mark.parametrize("expression, expected", [
    ("2 плюс 2", "4"),
    ("12 умножить на 8", "96"),
    ("100 разделить на 8", "12,5"),
    ("20 процентов от 500", "100"),
    ("2 в степени 10", "1024"),
    ("корень из 16", "4"),
    ("(2 + 3) * 4", "20"),
    ("0,1 плюс 0,2", "0,3"),
    ("10 на 10", "100"),
])
def test_calculator_gives_correct_answer(expression, expected):
    assert calculate(expression) == expected


@pytest.mark.parametrize("expression", [
    "", "привет", "5 разделить на 0", "9 ** 9 ** 9", "__import__('os')", "1" * 500,
])
def test_calculator_rejects_bad_or_dangerous_input(expression):
    with pytest.raises(CalculationError):
        calculate(expression)


# ---------- Презентации и документы ----------

def test_single_slide_contains_requested_text():
    assert plan_slides(1, "Привет", "", []) == [Slide("Привет", "")]


def test_topic_presentation_has_requested_slide_count():
    slides = plan_slides(3, "", "космос", ["люблю космос"])
    assert len(slides) == 3
    assert slides[0].title == "Космос"
    assert "люблю космос" in slides[1].text


def broken_office(*args):
    raise OSError("программа не установлена")


def test_presentation_opens_in_other_program_without_powerpoint(tmp_path):
    opened = []
    documents = OfficeDocuments(
        tmp_path,
        type_in_powerpoint=broken_office,
        find_viewer=lambda extension: ("LibreOffice", "soffice.exe"),
        open_file=lambda path, program: opened.append((path, program)),
    )
    result = documents.create_presentation([Slide("Привет", "")])
    assert result.program == "LibreOffice"
    assert opened == [(result.path, "soffice.exe")]
    assert Presentation(result.path).slides[0].shapes.title.text == "Привет"


def test_presentation_is_saved_when_no_program_is_found(tmp_path):
    documents = OfficeDocuments(
        tmp_path, type_in_powerpoint=broken_office, find_viewer=lambda extension: None,
    )
    result = documents.create_presentation([Slide("Привет", "")])
    assert result.program is None
    assert result.path.exists()


def test_powerpoint_is_used_first_when_available(tmp_path):
    def typed(slides, path, theme):
        path.write_bytes(b"saved by powerpoint")

    opened = []
    documents = OfficeDocuments(
        tmp_path, type_in_powerpoint=typed, find_viewer=lambda extension: ("PowerPoint", None),
        open_file=lambda path, program: opened.append(path),
    )
    result = documents.create_presentation([Slide("Привет", "")])
    assert result.program == "PowerPoint"
    # Файл сохранила сама программа, поэтому запасной способ не понадобился.
    assert result.path.read_bytes() == b"saved by powerpoint" and opened == []


def test_new_document_never_overwrites_old_one(tmp_path):
    documents = OfficeDocuments(
        tmp_path, type_in_word=broken_office, find_viewer=lambda extension: None,
    )
    first = documents.create_document("План", "первый")
    second = documents.create_document("План", "второй")
    assert first.path != second.path
    assert "первый" in [paragraph.text for paragraph in Document(first.path).paragraphs]


def test_document_name_is_safe_for_windows(tmp_path):
    documents = OfficeDocuments(
        tmp_path, type_in_word=broken_office, find_viewer=lambda extension: None,
    )
    result = documents.create_document('..\\план: "что?" / CON', "текст")
    assert result.path.parent == Path(tmp_path)
    assert result.path.exists()


# ---------- Программы ----------

PROGRAMS = [
    InstalledProgram("Google Chrome", "chrome"),
    InstalledProgram("Telegram Desktop", "telegram"),
    InstalledProgram("Блокнот", "notepad"),
    InstalledProgram("Uninstall Steam", "bad"),
    InstalledProgram("Steam", "steam"),
    InstalledProgram("PowerPoint", "ppt"),
    InstalledProgram("Visual Studio Code", "code"),
    InstalledProgram("Minecraft Launcher", "minecraft"),
]


@pytest.mark.parametrize("spoken, app_id", [
    ("хром", "chrome"), ("гугл хром", "chrome"), ("телеграм", "telegram"),
    ("телеграмм", "telegram"), ("блокнот", "notepad"), ("стим", "steam"),
    ("повер поинт", "ppt"), ("вс код", "code"), ("майнкрафт", "minecraft"),
    ("minecraft", "minecraft"),
])
def test_program_is_found_by_spoken_name(spoken, app_id):
    assert find_program(spoken, PROGRAMS).app_id == app_id


@pytest.mark.parametrize("spoken", ["фотошоп", "", "а", "несуществующая программа"])
def test_unknown_program_is_not_guessed(spoken):
    assert find_program(spoken, PROGRAMS) is None


def test_program_launcher_opens_explicit_executable_path(tmp_path, monkeypatch):
    executable = tmp_path / "Happ.exe"
    executable.write_bytes(b"test executable")
    calls = []
    monkeypatch.setattr("app.actions.program_launcher.subprocess.Popen", lambda *args, **kwargs: calls.append((args, kwargs)))

    assert ProgramLauncher().open(str(executable)) == "Happ"
    assert calls[0][0][0] == [str(executable)]
    assert calls[0][1]["cwd"] == str(tmp_path)


@pytest.mark.parametrize("filename", ["missing.exe", "installer.bat"])
def test_program_launcher_rejects_missing_or_non_executable_path(tmp_path, filename):
    candidate = tmp_path / filename
    if filename.endswith(".bat"):
        candidate.write_text("echo test", encoding="utf-8")
    assert ProgramLauncher().open(str(candidate)) is None


@pytest.mark.parametrize("spoken, process, title, expected", [
    ("блокнот", "notepad.exe", "Безымянный – Блокнот", True),
    ("хром", "chrome.exe", "Новости - Google Chrome", True),
    # Слово в названии вкладки ещё не значит, что это окно нужной программы.
    ("телеграм", "chrome.exe", "Телеграм скачать - Google Chrome", False),
    ("проводник", "explorer.exe", "Program Manager", False),
])
def test_only_matching_window_is_closed(spoken, process, title, expected):
    assert matches_window(spoken, process, title) is expected


# ---------- Сайты и погода ----------

@pytest.mark.parametrize("address, expected", [
    ("ютуб", "https://www.youtube.com"),
    ("github.com", "https://github.com"),
    ("https://example.com/a", "https://example.com/a"),
    ("file:///C:/Windows", None),
    ("javascript:alert(1)", None),
    ("неизвестный сайт", None),
])
def test_only_web_addresses_are_opened(address, expected):
    assert resolve_address(address) == expected


@pytest.mark.parametrize("spoken, expected", [
    ("Москве", "Москва"), ("Минске", "Минск"), ("Казани", "Казань"), ("Сочи", "Сочи"),
])
def test_city_name_is_restored(spoken, expected):
    assert expected in city_name_variants(spoken)


def test_big_city_is_chosen_over_village_with_similar_name(monkeypatch):
    places = {
        "Парижа": [{"name": "Парижа", "population": 40}],
        "Париж": [{"name": "Париж"}, {"name": "Париж", "population": 2_000_000}],
    }
    monkeypatch.setattr(
        "app.actions.weather._get_json",
        lambda url, parameters: {"results": places.get(parameters["name"], [])},
    )
    assert find_place("Париже") == {"name": "Париж", "population": 2_000_000}


def test_unknown_city_is_reported(monkeypatch):
    monkeypatch.setattr("app.actions.weather._get_json", lambda url, parameters: {})
    with pytest.raises(WeatherError, match="не нашёл город"):
        find_place("Абракадабре")
