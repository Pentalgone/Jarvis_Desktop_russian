"""Проверки работы с файлами, окнами, таблицами и информацией из интернета."""

import pytest
from docx import Document
from openpyxl import load_workbook

from app.actions.files import FileManager, FileProblem
from app.actions.knowledge import (
    KnowledgeProblem, check_public_address, choose_article, find_short_answer,
    html_to_text, search_words,
)
from app.actions.spreadsheets import build_spreadsheet
from app.actions.window_control import can_type_into, find_window_title


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "Документы"
    (root / "Школа").mkdir(parents=True)
    (root / "Школа" / "Реферат космос.txt").write_text("Планет восемь", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "реферат.txt").write_text("лишнее", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("чужое", encoding="utf-8")
    return root


@pytest.fixture
def files(folder):
    opened, recycled = [], []
    manager = FileManager([folder], folder / "Jarvis", opened.append, recycled.append)
    manager.test_opened, manager.test_recycled = opened, recycled
    return manager


# ---------- Файлы ----------

def test_file_is_found_by_part_of_name(files, folder):
    assert files.find("реферат") == [folder / "Школа" / "Реферат космос.txt"]


def test_text_and_word_files_are_read(files, folder):
    document = Document()
    document.add_paragraph("Текст из Word")
    document.save(folder / "работа.docx")
    assert files.read(str(folder / "Школа" / "Реферат космос.txt")) == "Планет восемь"
    assert "Текст из Word" in files.read(str(folder / "работа.docx"))


@pytest.mark.parametrize("path", ["../secret.txt", "Школа/../../secret.txt", "C:/Windows/win.ini"])
def test_files_outside_user_folders_are_protected(files, folder, path):
    with pytest.raises(FileProblem):
        files.read(str(folder / path) if not path.startswith("C:") else path)


@pytest.mark.parametrize("name", [
    ".env", "мои пароли.txt", "id_rsa", "api_key.txt", "server.pem", "Passwords.docx",
])
def test_secret_files_cannot_be_read(files, folder, name):
    (folder / name).write_text("секрет", encoding="utf-8")
    with pytest.raises(FileProblem, match="секрет"):
        files.read(str(folder / name))


@pytest.mark.parametrize("name", ["virus.exe", "script.ps1", "run.bat", "link.lnk", "macro.docm"])
def test_programs_and_scripts_are_not_opened(files, folder, name):
    (folder / name).write_text("", encoding="utf-8")
    with pytest.raises(FileProblem):
        files.open(str(folder / name))
    assert files.test_opened == []


def test_new_file_does_not_replace_old_one(files):
    first = files.create_text("список.txt", "один")
    second = files.create_text("список.txt", "два")
    assert first != second and first.read_text(encoding="utf-8") == "один"


@pytest.mark.parametrize("name", ["run.bat", "../../evil.txt", "a.exe", ""])
def test_unsafe_new_file_is_rejected_or_renamed(files, folder, name):
    try:
        path = files.create_text(name, "текст")
    except FileProblem:
        return
    assert path.parent == folder / "Jarvis" and path.suffix == ".txt"


def test_move_does_not_replace_existing_file(files, folder):
    source = folder / "a.txt"
    source.write_text("новый", encoding="utf-8")
    (folder / "Школа" / "a.txt").write_text("старый", encoding="utf-8")
    with pytest.raises(FileProblem, match="уже есть"):
        files.move(str(source), str(folder / "Школа"))
    assert (folder / "Школа" / "a.txt").read_text(encoding="utf-8") == "старый"


def test_rename_cannot_change_folder_or_type(files, folder):
    source = folder / "a.txt"
    source.write_text("", encoding="utf-8")
    for new_name in ("../b.txt", "a.exe", "Школа/b.txt"):
        with pytest.raises(FileProblem):
            files.rename(str(source), new_name)
    assert files.rename(str(source), "b") == folder / "b.txt"


def test_delete_uses_recycle_bin_and_protects_main_folder(files, folder):
    source = folder / "a.txt"
    source.write_text("", encoding="utf-8")
    files.recycle(str(source))
    assert files.test_recycled == [source]
    with pytest.raises(FileProblem):
        files.recycle(str(folder))


# ---------- Таблицы ----------

def test_spreadsheet_keeps_numbers_and_simple_formulas(tmp_path):
    path = tmp_path / "таблица.xlsx"
    build_spreadsheet([["Товар", "Цена"], ["Хлеб", 50], ["Итого", "=SUM(B2:B2)"]], path)
    sheet = load_workbook(path).active
    assert sheet["B2"].value == 50
    assert sheet["B3"].data_type == "f"


@pytest.mark.parametrize("value", [
    '=HYPERLINK("http://bad")', "=WEBSERVICE(A1)", "=cmd|'/c calc'!A1", "@SUM(1)", "+cmd",
])
def test_dangerous_formula_is_saved_as_text(tmp_path, value):
    path = tmp_path / "таблица.xlsx"
    build_spreadsheet([[value]], path)
    cell = load_workbook(path).active["A1"]
    assert cell.data_type == "s" and cell.value == value


# ---------- Окна ----------

def test_window_is_found_by_spoken_name():
    windows = [("chrome.exe", "Новости - Google Chrome"), ("notepad.exe", "Текст – Блокнот")]
    assert find_window_title("блокнот", windows) == "Текст – Блокнот"
    assert find_window_title("новости", windows) == "Новости - Google Chrome"
    assert find_window_title("фотошоп", windows) is None


@pytest.mark.parametrize("process, allowed", [
    ("notepad.exe", True), ("WINWORD.EXE", True), ("cmd.exe", False), ("powershell.exe", False),
    ("WindowsTerminal.exe", False), ("explorer.exe", False), ("regedit.exe", False),
    ("python.exe", False), ("Code.exe", False),
])
def test_text_is_not_typed_into_command_windows(process, allowed):
    assert can_type_into(process) is allowed


# ---------- Информация из интернета ----------

def test_question_words_are_removed_from_search():
    assert search_words("Почему небо голубое?") == "небо голубое"
    assert search_words("кто такой Юрий Гагарин") == "юрий гагарин"


def test_article_must_be_about_the_question():
    articles = [
        {"title": "Интерстеллар", "extract": "Фильм, в котором есть чёрная дыра."},
        {"title": "Чёрная дыра", "extract": "Область пространства-времени."},
    ]
    assert choose_article("черная дыра", articles)["title"] == "Чёрная дыра"
    # Слова есть только в тексте статьи, значит, она о другом.
    assert choose_article("черная дыра", articles[:1]) is None


@pytest.mark.parametrize("question", [
    "почему небо голубое", "когда основана Москва", "сколько планет в солнечной системе",
    "как приготовить борщ", "кто победил вчера в матче",
])
def test_wikipedia_does_not_guess_answers_to_complex_questions(question, monkeypatch):
    monkeypatch.setattr("app.actions.knowledge.search_wikipedia", lambda query: pytest.fail(query))
    assert find_short_answer(question) is None


@pytest.mark.parametrize("question", [
    "кто такой Юрий Гагарин", "что такое чёрная дыра?", "расскажи про Пушкина",
])
def test_definition_questions_use_wikipedia(question, monkeypatch):
    queries = []
    monkeypatch.setattr(
        "app.actions.knowledge.search_wikipedia", lambda query: queries.append(query) or [],
    )
    find_short_answer(question)
    assert len(queries) == 1


def test_answer_is_short_and_easy_to_say(monkeypatch):
    article = {"title": "Гагарин, Юрий Алексеевич", "extract": (
        "Ю\u0301рий Гага\u0301рин (9 марта 1934, Клушино (ныне другое) — 1968) — советский "
        "космонавт. Герой Советского Союза."
    )}
    monkeypatch.setattr("app.actions.knowledge.search_wikipedia", lambda query: [article])
    assert find_short_answer("кто такой Юрий Гагарин").startswith(
        "Юрий Гагарин — советский космонавт. (Википедия"
    )


def test_page_text_has_no_scripts():
    page = "<title>Тема</title><style>a{}</style><p>Первый &amp; второй</p><script>alert(1)</script>"
    text = html_to_text(page)
    assert "Первый & второй" in text and "alert" not in text and "a{}" not in text


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost:8080/", "http://192.168.0.1/", "http://10.0.0.1/",
    "http://169.254.169.254/latest", "http://[::1]/", "file:///C:/Windows/win.ini", "ftp://a.ru",
    "http://user:pass@8.8.8.8/",
])
def test_local_network_and_files_cannot_be_read_as_pages(url):
    with pytest.raises(KnowledgeProblem):
        check_public_address(url)


def test_public_address_is_allowed():
    check_public_address("https://8.8.8.8/page")
