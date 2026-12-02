"""Проверки изменения готовых файлов и памяти о недавней работе."""

import io
import json
import os
import zipfile
from datetime import datetime
from pathlib import Path

import pytest
from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from app.actions import computer as computer_module
from app.actions import document_editor as editor
from app.actions.computer import Computer
from app.actions.files import FileProblem
from app.actions.office_documents import (
    build_document_file, build_presentation_file, parse_blocks, prepare_slides,
)
from app.actions.slides import SOURCES_TITLE, THEMES, Slide
from app.assistant import Assistant
from app.brain.toolbox import create_tools
from app.memory.memory_store import MemoryStore
from app.understanding.intent_model import IntentModel
from app.understanding.training_phrases import TRAINING_PHRASES

NOW = datetime(2026, 11, 30, 19, 0)


def make_picture(path: Path, color: str) -> Path:
    Image.new("RGB", (900, 700), color).save(path)
    return path


@pytest.fixture
def photos(tmp_path):
    folder = tmp_path / "photos"
    folder.mkdir()
    return {color: make_picture(folder / f"{color}.png", color) for color in ("red", "blue", "green")}


@pytest.fixture
def deck(tmp_path, photos):
    """Презентация из четырёх слайдов, у двух из них есть картинки с авторами."""
    work = tmp_path / "work"
    work.mkdir()
    slides = [
        Slide("Космос", "Доклад"),
        Slide("Планеты", "- Одна\n- Две", photos["red"], "Анна, CC BY 4.0", "Заметка"),
        Slide("Звёзды", "- Белые\n- Красные"),
        Slide("Галактики", "- Наша\n- Другие", photos["blue"], "Борис, CC0"),
    ]
    path = tmp_path / "Космос.pptx"
    build_presentation_file(prepare_slides(slides, work), path)
    return path


def edit(path, *changes, theme="", choose=lambda request: None):
    return editor.edit_presentation(path, list(changes), theme, choose)


def titles(path) -> list[str]:
    return [slide.shapes.title.text_frame.text for slide in Presentation(path).slides]


def sources(path) -> str:
    slide = list(Presentation(path).slides)[-1]
    assert slide.shapes.title.text_frame.text == SOURCES_TITLE
    return " ".join(shape.text_frame.text for shape in slide.shapes if shape.has_text_frame)


def slide_xml(path, number) -> bytes:
    return list(Presentation(path).slides)[number - 1].part.blob


# ---------- Презентации ----------

def test_presentation_is_read_without_sources_slide(deck):
    slides = editor.read_presentation(deck)
    assert [slide["title"] for slide in slides] == ["Космос", "Планеты", "Звёзды", "Галактики"]
    assert slides[1]["has_picture"] and not slides[2]["has_picture"]
    assert "Одна" in slides[1]["text"] and slides[1]["notes"] == "Заметка"


def test_only_requested_text_is_changed(deck):
    before = [slide_xml(deck, number) for number in (1, 2, 4)]
    old = list(Presentation(deck).slides)[2]
    old_color = editor._find_body(old).text_frame.paragraphs[0].runs[0].font.color.rgb
    edit(deck, {"action": "change", "slide": 3, "text": "Голубые\nЖёлтые\nОранжевые"})
    assert [slide_xml(deck, number) for number in (1, 2, 4)] == before
    body = editor._find_body(list(Presentation(deck).slides)[2])
    assert [line.text for line in body.text_frame.paragraphs] == [
        "•  Голубые", "•  Жёлтые", "•  Оранжевые"]
    assert {run.font.color.rgb for line in body.text_frame.paragraphs for run in line.runs} == {old_color}


def test_old_version_is_kept_next_to_file(deck):
    before = deck.read_bytes()
    backup, count, _ = edit(deck, {"action": "change", "slide": 1, "title": "Вселенная"})
    assert backup.parent.name == "backups" and backup.read_bytes() == before
    assert count == 4 and titles(deck)[0] == "Вселенная"
    # Следующая правка не заменяет первую копию.
    second, *_ = edit(deck, {"action": "change", "slide": 1, "title": "Небо"})
    assert second != backup and backup.read_bytes() == before


def test_failed_edit_does_not_change_file(deck):
    before = deck.read_bytes()
    with pytest.raises(FileProblem, match="слайда 99 нет"):
        edit(deck, {"action": "change", "slide": 1, "title": "Другое"},
             {"action": "delete", "slide": 99})
    assert deck.read_bytes() == before
    assert sorted(item.name for item in deck.parent.iterdir()) == ["photos", "work", "Космос.pptx"]


def test_authors_follow_moved_and_deleted_slides(deck):
    edit(deck, {"action": "move", "slide": 4, "position": 2})
    assert titles(deck) == ["Космос", "Галактики", "Планеты", "Звёзды", SOURCES_TITLE]
    assert "Слайд 2: Борис" in sources(deck) and "Слайд 3: Анна" in sources(deck)
    edit(deck, {"action": "delete", "slide": 2})
    assert titles(deck) == ["Космос", "Планеты", "Звёзды", SOURCES_TITLE]
    assert "Борис" not in sources(deck) and "Слайд 2: Анна" in sources(deck)


def test_picture_is_replaced_in_same_place_with_new_author(deck, photos):
    old = editor._box(editor._find_picture(list(Presentation(deck).slides)[1]))
    edit(deck, {"action": "change", "slide": 2, "picture": "Mars"},
         choose=lambda request: (photos["green"], "Вера, CC0"))
    slide = list(Presentation(deck).slides)[1]
    pictures = [shape for shape in slide.shapes if shape.shape_type == editor.PICTURE_SHAPE]
    assert len(pictures) == 1 and editor._box(pictures[0]) == pytest.approx(old)
    with Image.open(io.BytesIO(pictures[0].image.blob)) as image:
        red, green, blue = image.convert("RGB").getpixel((50, 50))
    assert green > red and green > blue
    assert "Вера" in sources(deck) and "Анна" not in sources(deck)


def test_picture_can_be_added_and_removed(deck, photos):
    edit(deck, {"action": "change", "slide": 3, "picture": "star"},
         choose=lambda request: (photos["green"], "Вера, CC0"))
    slides = editor.read_presentation(deck)
    assert slides[2]["has_picture"] and "Белые" in slides[2]["text"]
    assert "Слайд 3: Вера" in sources(deck)
    edit(deck, {"action": "change", "slide": 3, "picture": ""})
    assert not editor.read_presentation(deck)[2]["has_picture"]
    assert "Вера" not in sources(deck)


def test_missing_picture_is_reported_and_old_one_stays(deck):
    _, _, missing = edit(deck, {"action": "change", "slide": 2, "picture": "nothing"})
    assert missing == ["2"] and editor.read_presentation(deck)[1]["has_picture"]
    assert "Анна" in sources(deck)


def test_slide_is_added_in_same_style(deck, photos):
    edit(deck, {"action": "add", "slide": 1, "title": "План", "text": "Первое\nВторое",
                "picture": "plan", "notes": "Рассказать"},
         choose=lambda request: (photos["green"], "Вера, CC0"))
    slides = editor.read_presentation(deck)
    assert [slide["title"] for slide in slides][:3] == ["Космос", "План", "Планеты"]
    assert slides[1]["has_picture"] and slides[1]["notes"] == "Рассказать"
    background = list(Presentation(deck).slides)[1].background.fill.fore_color.rgb
    assert tuple(background) == THEMES["space"].background
    assert "Слайд 2: Вера" in sources(deck) and "Слайд 3: Анна" in sources(deck)


def test_theme_changes_but_content_stays(deck):
    before = editor.read_presentation(deck)
    edit(deck, theme="nature")
    after = editor.read_presentation(deck)
    for old, new in zip(before, after):
        assert (old["title"], old["has_picture"], old["notes"]) == (
            new["title"], new["has_picture"], new["notes"])
        assert old["text"].replace("•", "").split() == new["text"].replace("•", "").split()
    colors = {tuple(slide.background.fill.fore_color.rgb) for slide in Presentation(deck).slides}
    assert colors == {THEMES["nature"].background}
    assert "Анна" in sources(deck) and "Борис" in sources(deck)


def test_edited_file_opens_after_many_changes(deck, photos):
    choose = lambda request: (photos["green"], "Вера, CC0")  # noqa: E731
    for number in range(6):
        edit(deck, {"action": "add", "slide": number, "title": str(number), "text": "а",
                    "picture": "x"}, {"action": "move", "slide": 1, "position": 3}, choose=choose)
    assert len(editor.read_presentation(deck)) == 10
    edit(deck, {"action": "delete", "slide": 2}, {"action": "add", "slide": 1, "title": "а"},
         {"action": "delete", "slide": 5}, {"action": "add", "slide": 0, "title": "б"})
    with zipfile.ZipFile(deck) as content:
        names = content.namelist()
    # Из-за двух частей с одним именем PowerPoint посчитал бы файл повреждённым.
    assert len(names) == len(set(names)) and len(editor.read_presentation(deck)) == 10
    assert titles(deck)[-1] == SOURCES_TITLE and titles(deck).count(SOURCES_TITLE) <= 2


def test_text_itself_has_font_and_color(deck):
    edit(deck, {"action": "add", "slide": 1, "title": "Новый", "text": "Один\nДва"})
    for slide in Presentation(deck).slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        assert run.font.size and run.font.name and run.font.color.rgb is not None


def test_foreign_design_is_not_rebuilt(tmp_path):
    path = tmp_path / "Чужая.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text_frame.text = "Старый заголовок"
    slide.shapes.add_textbox(Inches(1), Inches(2), Inches(5), Inches(2)).text_frame.text = "Текст"
    presentation.save(path)
    edit(path, {"action": "change", "slide": 1, "title": "Новый", "text": "Другой"})
    assert editor.read_presentation(path)[0]["title"] == "Новый"
    for change in ({"action": "add", "slide": 1, "title": "Слайд"},):
        with pytest.raises(FileProblem, match="чужим оформлением"):
            edit(path, change)
    with pytest.raises(FileProblem, match="чужим оформлением"):
        edit(path, theme="nature")


def test_broken_file_is_explained(tmp_path):
    path = tmp_path / "Плохая.pptx"
    path.write_bytes(b"broken")
    with pytest.raises(FileProblem, match="не открылся"):
        editor.read_presentation(path)


@pytest.mark.parametrize("changes", [
    "нет", [5], [{"action": "format", "slide": 1}], [{"action": "change"}],
    [{"action": "change", "slide": True}], [{"action": "move", "slide": 1}],
    [{"action": "change", "slide": 1, "title": 5}], [{"action": "delete", "slide": 1}] * 50,
])
def test_wrong_changes_are_rejected(changes):
    with pytest.raises(ValueError):
        editor.check_changes(changes, ("change", "add", "delete", "move"), "slide")


def test_wrongly_built_file_never_replaces_old_one(deck):
    def save_broken(path):
        with zipfile.ZipFile(path, "w") as content:
            content.writestr("slide1.xml", "первый")
            with pytest.warns(UserWarning):
                content.writestr("slide1.xml", "второй")

    before = deck.read_bytes()
    with pytest.raises(FileProblem, match="остался прежним"):
        editor.save_safely(deck, save_broken)
    assert deck.read_bytes() == before


class OpenFile:
    def __init__(self, path, saved=True):
        self._path, self.Saved, self.calls = path, saved, []

    @property
    def FullName(self):
        if self._path is None:
            import pythoncom

            raise pythoncom.com_error(-2147220995, "файл уже закрыт", None, None)
        return self._path

    def Save(self):
        self.calls.append("save")

    def Close(self):
        self.calls.append("close")


def test_only_edited_file_is_closed_and_user_changes_are_saved(monkeypatch, tmp_path):
    import win32com.client

    path = tmp_path / "Космос.pptx"
    vanished, other = OpenFile(None), OpenFile(str(tmp_path / "Другая.pptx"), saved=False)
    wanted = OpenFile(str(path).upper(), saved=False)
    office = type("Office", (), {"Presentations": [vanished, other, wanted]})()
    monkeypatch.setattr(win32com.client, "GetActiveObject", lambda name: office)
    editor.close_in_office(path)
    assert (vanished.calls, other.calls, wanted.calls) == ([], [], ["save", "close"])


# ---------- Документы ----------

@pytest.fixture
def document(tmp_path):
    path = tmp_path / "Реферат.docx"
    build_document_file(parse_blocks("Байкал", "Первый\nВторой\nТретий", {}), path)
    return path


def lines(path) -> list[str]:
    return [item.text for item in Document(path).paragraphs]


def test_document_numbers_do_not_shift(document):
    assert editor.read_document(document)[1] == {
        "paragraph": 2, "style": "Normal", "text": "Первый"}
    before = document.read_bytes()
    backup = editor.edit_document(document, [
        {"action": "insert_after", "paragraph": 2, "text": "# Глава\n- пункт"},
        {"action": "insert_after", "paragraph": 2, "text": "Ещё"},
        {"action": "delete", "paragraph": 3},
        {"action": "replace", "paragraph": 4, "text": "Конец"},
        {"action": "insert_after", "paragraph": 0, "text": "Начало"},
    ], {})
    assert lines(document) == ["Начало", "Байкал", "Первый", "Глава", "пункт", "Ещё", "Конец"]
    assert backup.read_bytes() == before


def test_text_can_be_added_after_deleted_paragraph_place(document):
    editor.edit_document(document, [
        {"action": "insert_after", "paragraph": 3, "text": "Вместо второго"},
        {"action": "delete", "paragraph": 3},
    ], {})
    assert lines(document) == ["Байкал", "Первый", "Вместо второго", "Третий"]


def test_document_gets_picture_with_author(document, photos):
    editor.edit_document(document, [
        {"action": "insert_after", "paragraph": 2, "text": "[картинка: Baikal]"},
    ], {"baikal": (photos["blue"], "Анна, CC0")})
    result = Document(document)
    assert len(result.inline_shapes) == 1
    assert any("Анна" in line for line in lines(document))
    assert lines(document)[-1] == "Третий"


def test_wrong_paragraph_does_not_change_document(document):
    before = document.read_bytes()
    with pytest.raises(FileProblem):
        editor.edit_document(document, [{"action": "delete", "paragraph": 50}], {})
    assert document.read_bytes() == before


# ---------- Недавние файлы и доступ ----------

def test_recent_files_are_sorted_and_service_files_hidden(tmp_path):
    for number, name in enumerate(["старый.pptx", "новый.docx", "~$новый.docx", "фото.png"]):
        path = tmp_path / name
        path.write_bytes(b"")
        os.utime(path, (1000 + number, 1000 + number))
    assert [path.name for path in editor.list_recent_files(tmp_path)] == ["новый.docx", "старый.pptx"]
    assert editor.list_recent_files(tmp_path / "нет") == []


@pytest.fixture
def real_computer(tmp_path, monkeypatch, deck):
    mine, documents = tmp_path / "Личные", tmp_path / "Личные" / "Jarvis"
    documents.mkdir(parents=True)
    deck.replace(documents / "Космос.pptx")
    opened = []
    monkeypatch.setattr(computer_module, "get_user_folders", lambda: [mine])
    monkeypatch.setattr(computer_module.os, "startfile", opened.append)
    monkeypatch.setattr(editor, "close_in_office", lambda path: None)
    result = Computer(documents)
    result.test_opened = opened
    return result


def test_same_file_is_edited_and_opened_again(real_computer):
    changes = [{"action": "change", "slide": 1, "title": "Вселенная"}]
    real_computer.edit_presentation("Космос.pptx", changes, "", lambda request: None)
    path = real_computer._folder / "Космос.pptx"
    assert [str(item) for item in real_computer.test_opened] == [str(path.resolve())]
    assert titles(path)[0] == "Вселенная"
    assert len(list(real_computer._folder.glob("*.pptx"))) == 1


def test_file_is_opened_again_even_after_error(real_computer):
    with pytest.raises(FileProblem):
        real_computer.edit_presentation(
            "Космос.pptx", [{"action": "delete", "slide": 99}], "", lambda request: None)
    assert len(real_computer.test_opened) == 1


@pytest.mark.parametrize("name", ["../../secret.pptx", "C:/Windows/win.ini", "нет.pptx", "фото.png"])
def test_other_files_are_not_available(real_computer, name):
    with pytest.raises(FileProblem):
        real_computer.read_presentation(name)


def test_only_foreign_file_needs_confirmation(real_computer, tmp_path):
    foreign = tmp_path / "Личные" / "Моя.pptx"
    foreign.write_bytes((real_computer._folder / "Космос.pptx").read_bytes())
    memory = MemoryStore(tmp_path / "memory.db")
    tools = {tool.name: tool for tool in create_tools(real_computer, memory, lambda: NOW)}
    for name in ("read_presentation", "edit_presentation"):
        assert tools[name].confirmation({"file": "Космос.pptx"}) == ""
        assert "Моя.pptx" in tools[name].confirmation({"file": str(foreign)})
        assert tools[name].is_private
    memory.close()


# ---------- Память и просьбы ----------

class Brain:
    is_private = True

    def __init__(self):
        self.tools, self.prompts = [], []

    def chat(self, messages, tools):
        self.tools.append({tool["function"]["name"] for tool in tools})
        self.prompts.append(messages[0]["content"])
        return {"role": "assistant", "content": "готово."}


class FakeComputer:
    def __init__(self, files):
        self.files = files

    def list_recent_files(self):
        return self.files

    def list_other_recent_files(self):
        return []

    def __getattr__(self, name):
        return lambda *arguments, **named: None


@pytest.fixture(scope="module")
def base_model():
    model = IntentModel()
    model.train(TRAINING_PHRASES)
    return model


@pytest.fixture
def make(tmp_path, base_model):
    stores = []

    def create(brain, files=(Path("Космос.pptx"),)):
        memory = MemoryStore(tmp_path / "talk.db")
        stores.append(memory)
        return Assistant(memory, base_model, FakeComputer(list(files)), get_brain=lambda: brain,
                         get_time=lambda: NOW)

    yield create
    for store in stores:
        store.close()


@pytest.mark.parametrize("text", [
    "добавь в презентацию слайд про Марс", "отредактируй её и убери третий слайд",
    "исправь презентацию, там ошибка во втором слайде", "поменяй картинку на втором слайде",
])
def test_edit_request_cannot_create_new_file(make, text):
    brain = Brain()
    make(brain).handle(text)
    assert not brain.tools[0] & {"create_presentation", "create_document", "open_file"}
    assert {"read_presentation", "edit_presentation"} <= brain.tools[0]


@pytest.mark.parametrize("text", [
    "сделай презентацию про космос и добавь картинки", "создай новую презентацию про Марс",
    "сделай ещё одну презентацию и замени тему на море",
])
def test_new_file_can_be_created_but_old_one_is_not_opened(make, text):
    brain = Brain()
    make(brain).handle(text)
    assert "create_presentation" in brain.tools[0] and "open_file" not in brain.tools[0]


def test_old_file_is_opened_only_when_asked(make):
    brain = Brain()
    make(brain).handle("найди и открой мою прошлую презентацию про космос")
    assert "open_file" in brain.tools[0]


def test_file_can_be_created_if_there_is_nothing_to_edit(make):
    brain = Brain()
    make(brain, files=()).handle("добавь в презентацию слайд про Марс")
    assert "create_presentation" in brain.tools[0]


def test_ai_knows_recent_files_and_requests_after_restart(make):
    first = Brain()
    make(first).handle("сделай презентацию про безопасность в интернете")
    second = Brain()
    make(second).handle("сократи её до пяти слайдов пожалуйста")
    assert "«Космос.pptx»" in second.prompts[0]
    assert "«сделай презентацию про безопасность в интернете»" in second.prompts[0]
    # Текущая просьба передаётся отдельно, а ответы ИИ не восстанавливаются.
    assert "сократи её" not in second.prompts[0] and "«готово" not in second.prompts[0]


def test_storing_service_does_not_learn_file_names(make):
    brain = Brain()
    brain.is_private = False
    make(brain).handle("добавь в презентацию слайд про Марс")
    assert "Космос.pptx" not in brain.prompts[0]
    assert not brain.tools[0] & {"read_presentation", "edit_presentation", "read_document"}


def test_edit_tool_schema_is_valid_json(real_computer, tmp_path):
    memory = MemoryStore(tmp_path / "schema.db")
    for tool in create_tools(real_computer, memory, lambda: NOW):
        json.dumps(tool.schema(), ensure_ascii=False)
    memory.close()
