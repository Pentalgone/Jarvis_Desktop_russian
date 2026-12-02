"""Проверки видео, игр, подсказок, учёбы, списка дел и групп действий."""

import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.actions import file_tools, games, media, study, web_pages, window_control
from app.actions import computer as computer_module
from app.actions.computer import Computer
from app.actions.files import FileProblem
from app.actions.games import find_game
from app.actions.media import AUDIO_RATE, MediaProblem, Recorder, Scene
from app.actions.study import StudyProblem
from app.actions.window_control import WindowProblem, choose_window
from app.assistant import Assistant
from app.brain.agent import ENABLE_TOOL, TOOL_GROUPS, Agent, Tool, ToolFailure
from app.brain.toolbox import create_tools
from app.memory.memory_store import MemoryStore
from app.understanding.intent_model import IntentModel
from app.understanding.training_phrases import TRAINING_PHRASES

NOW = datetime(2026, 11, 30, 20, 0)


def tone(seconds: float, volume: float = 0.5) -> np.ndarray:
    moments = np.arange(round(AUDIO_RATE * seconds))
    return (np.sin(moments * 2 * np.pi * 440 / AUDIO_RATE) * volume).astype(np.float32)


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    """Три секунды: заставка, красная и синяя картинки. В середине есть озвучка."""
    folder = tmp_path_factory.mktemp("video")
    for color in ("red", "blue"):
        Image.new("RGB", (800, 600), color).save(folder / f"{color}.png")
    return media.create_video([
        Scene("Начало", seconds=1), Scene("", folder / "red.png", 1, tone(0.3)),
        Scene("", folder / "blue.png", 1),
    ], folder / "ролик.mp4")


# ---------- Видео ----------

def test_video_has_right_length_picture_and_sound(video):
    assert media.get_info(video) == {
        "seconds": pytest.approx(3, abs=0.2), "has_audio": True, "width": 1280, "height": 720}
    red = media.grab_frame(video, 1.9).getpixel((640, 300))
    blue = media.grab_frame(video, 2.9).getpixel((640, 300))
    assert red[0] > 200 > 60 > red[2] and blue[2] > 200 > 60 > blue[0]
    sound = media.read_audio(video)
    assert np.abs(sound[int(AUDIO_RATE * 1.05):int(AUDIO_RATE * 1.25)]).max() > 0.2
    assert np.abs(sound[:int(AUDIO_RATE * 0.8)]).max() < 0.05


def test_scene_waits_until_speech_ends():
    assert Scene("", seconds=1, speech=tone(3)).duration == pytest.approx(3 + media.SCENE_PAUSE)
    assert Scene("", seconds=5, speech=tone(1)).duration == 5


def test_music_is_quieter_under_speech_and_never_too_loud():
    music = tone(1, 1.0)
    mixed = media.mix_audio([Scene("", seconds=4, speech=tone(1, 1.0))], music)
    assert len(mixed) == AUDIO_RATE * 4 and np.abs(mixed).max() <= 1
    assert np.abs(mixed[AUDIO_RATE * 3 // 2:AUDIO_RATE * 2]).max() < 0.3
    assert media.mix_audio([Scene("а")], None) is None


def test_cutting_keeps_original_and_chooses_right_part(video, tmp_path):
    before = video.read_bytes()
    result = media.cut_and_join([(video, 2.2, None)], tmp_path / "часть.mp4")
    assert media.get_info(result)["seconds"] == pytest.approx(0.8, abs=0.2)
    assert media.grab_frame(result, 0.5).getpixel((640, 300))[2] > 200
    assert video.read_bytes() == before


def test_joining_never_replaces_existing_file(video, tmp_path):
    target = tmp_path / "вместе.mp4"
    target.write_bytes(b"old")
    result = media.cut_and_join([(video, 0, None), (video, 0, 1)], target)
    assert result.name == "вместе 2.mp4" and target.read_bytes() == b"old"
    assert media.get_info(result)["seconds"] == pytest.approx(4, abs=0.3)


@pytest.mark.parametrize("start, end", [(2, 1), (5, 6), (-1, 1), (1, 1)])
def test_wrong_part_is_rejected(video, tmp_path, start, end):
    with pytest.raises(MediaProblem):
        media.cut_and_join([(video, start, end)], tmp_path / "часть.mp4")
    assert list(tmp_path.iterdir()) == []


def test_failed_video_leaves_no_file(tmp_path):
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"broken")
    with pytest.raises(MediaProblem, match="картинок"):
        media.create_video([Scene("а", seconds=1), Scene("", broken, 1)], tmp_path / "ролик.mp4")
    assert [path.name for path in tmp_path.iterdir()] == ["broken.png"]


@pytest.mark.parametrize("scenes", [
    [], [Scene("а", seconds=0)], [Scene("а", seconds=31)], [Scene("а")] * 41,
])
def test_wrong_scenes_are_rejected(tmp_path, scenes):
    with pytest.raises(MediaProblem):
        media.create_video(scenes, tmp_path / "ролик.mp4")


def test_audio_is_extracted_and_silent_video_is_explained(video, tmp_path):
    result = media.extract_audio(video, tmp_path / "звук.wav")
    assert media.get_info(result)["seconds"] == pytest.approx(3, abs=0.2)
    silent = media.create_video([Scene("а", seconds=1)], tmp_path / "тихо.mp4")
    with pytest.raises(MediaProblem, match="нет звука"):
        media.extract_audio(silent, tmp_path / "нет.wav")


@pytest.mark.parametrize("function", [media.get_info, media.read_audio])
def test_broken_media_is_explained(tmp_path, function):
    path = tmp_path / "плохой.mp4"
    path.write_bytes(b"broken" * 100)
    with pytest.raises(MediaProblem):
        function(path)


def test_missing_video_library_is_explained(monkeypatch, tmp_path):
    monkeypatch.setitem(__import__("sys").modules, "av", None)
    with pytest.raises(MediaProblem, match="нет библиотеки"):
        media.create_video([Scene("а")], tmp_path / "ролик.mp4")
    with pytest.raises(MediaProblem, match="нет библиотеки"):
        Recorder(tmp_path).start_screen()


# ---------- Запись ----------

def test_warning_appears_before_recording_and_disappears_after(tmp_path):
    events = []

    def grab():
        events.append("grab")
        return Image.new("RGB", (640, 360), "teal")

    recorder = Recorder(tmp_path, events.append, grab)
    recorder.start_screen()
    assert events[0] == "screen" and recorder.is_active
    with pytest.raises(MediaProblem, match="уже идёт"):
        recorder.start_voice()
    time.sleep(0.6)
    path = recorder.stop()
    assert events[-1] == "" and not recorder.is_active
    assert 0.3 < media.get_info(path)["seconds"] < 3
    with pytest.raises(MediaProblem, match="ничего не записывается"):
        recorder.stop()


def test_recording_stops_at_limit_by_itself(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "MAX_SCREEN_SECONDS", 0.3)
    finished = threading.Event()
    recorder = Recorder(tmp_path, lambda kind: kind or finished.set(),
                        lambda: Image.new("RGB", (320, 240)))
    recorder.start_screen()
    assert finished.wait(5)
    assert recorder.stop().is_file()


def test_failed_recording_hides_warning(tmp_path):
    events = []

    def fail():
        raise OSError("нет доступа")

    with pytest.raises(MediaProblem):
        Recorder(tmp_path, events.append, fail).start_screen()
    time.sleep(0.2)
    assert events == ["screen", ""] and list(tmp_path.iterdir()) == []


# ---------- Игры ----------

@pytest.mark.parametrize("request_text, game", [
    ("давай сыграем в шахматы", "chess"), ("открой шашки", "checkers"),
    ("поиграем в крестики-нолики", "tic_tac_toe"), ("запусти сапёр", "minesweeper"),
    ("хочу сыграть в шашки с тобой", "checkers"), ("сыграем в четыре в ряд", "four_in_row"),
    ("поиграем в виселицу", "guess_word"), ("запусти шахматы с сайта", None),
    ("найди правила шахмат", None), ("открой майнкрафт", None), ("расскажи про шахматы", None),
    ("сыграем в слова", None),
])
def test_game_is_recognized(request_text, game):
    assert find_game(request_text) == game


def test_every_game_page_and_its_files_exist():
    folder = Path(__file__).parent.parent / "user_interface" / "games"
    for name in [*games.GAMES, games.POMODORO]:
        page = (folder / f"{name}.html").read_text(encoding="utf-8")
        for source in page.split('src="')[1:]:
            assert (folder / source.split('"')[0]).is_file()
        # Игры работают без интернета.
        assert "http://" not in page and "https://" not in page


def test_only_known_pages_can_be_opened(computer):
    shown = []
    computer.show_page = shown.append
    assert "Игры" in computer.open_game("chess")
    computer.open_pomodoro()
    assert shown == ["chess", "pomodoro"]
    with pytest.raises(ValueError):
        computer.open_game("../index")
    # Игры остаются в окне Джарвиса, браузер для них не нужен.
    assert shown == ["chess", "pomodoro"] and computer.test_opened == []


def test_games_tab_shows_every_page(computer, memory):
    from app.settings import SettingsStore
    from app.window_api import WindowApi

    folder = Path(__file__).parent.parent / "user_interface"
    api = WindowApi(None, memory, SettingsStore(computer._folder), None, None, None, computer, None)
    pages = api.get_games()
    assert [page["id"] for page in pages] == [*games.GAMES, games.POMODORO]
    assert all(page["title"] and page["description"] for page in pages)
    content = (folder / "index.html").read_text(encoding="utf-8")
    assert 'data-view="games"' in content and 'id="view-games"' in content


def test_chat_opens_games_tab():
    from main import Application

    sent = []
    window = Application.__new__(Application)
    window._window = type("Window", (), {"run_js": lambda self, code: sent.append(code)})()
    window._is_page_ready = threading.Event()
    window._is_page_ready.set()
    window._show_page("chess")
    assert '"type": "open_page"' in sent[0] and '"name": "chess"' in sent[0]


# ---------- Подсказки по экрану ----------

WINDOWS = [(1, "game.exe", "Моя игра"), (2, "chrome.exe", "Новости — Chrome")]


def test_top_or_named_window_is_chosen():
    assert choose_window("", WINDOWS) == (1, "Моя игра")
    assert choose_window("новости", WINDOWS)[0] == 2
    for name, windows in (("музыка", WINDOWS), ("", [])):
        with pytest.raises(WindowProblem):
            choose_window(name, windows)


@pytest.mark.parametrize("process, title", [
    ("KeePass.exe", "База"), ("chrome.exe", "СберБанк Онлайн"), ("msedge.exe", "Новая вкладка InPrivate"),
    ("chrome.exe", "Менеджер паролей"), ("chrome.exe", "Sign in – Google"), ("chrome.exe", "Оплата заказа"),
    ("chrome.exe", "Госуслуги"),
])
def test_private_window_is_never_captured(process, title):
    with pytest.raises(WindowProblem, match="личные данные"):
        choose_window("", [(1, process, title), *WINDOWS])


@pytest.mark.parametrize("image, problem", [
    (Image.new("RGB", (800, 600), "black"), "пустым"), (OSError("нет доступа"), "не дала"),
])
def test_failed_capture_is_explained(monkeypatch, image, problem):
    def grab(**options):
        if isinstance(image, Exception):
            raise image
        return image

    monkeypatch.setattr(window_control, "_visible_windows", lambda: WINDOWS)
    monkeypatch.setattr(window_control, "_is_hidden_app", lambda handle: False)
    monkeypatch.setattr(window_control.win32gui, "IsIconic", lambda handle: False)
    monkeypatch.setattr(window_control.win32gui, "GetWindowRect", lambda handle: (0, 0, 800, 600))
    monkeypatch.setattr(window_control.ImageGrab, "grab", grab)
    with pytest.raises(WindowProblem, match=problem):
        window_control.capture_window()


# ---------- Учёба ----------

@pytest.mark.parametrize("formula, expected", [
    ("2x+1", [1, 3, 5]), ("y = x^2 - 4", [-4, -3, 0]), ("f(x)=3(x+1)", [3, 6, 9]),
    ("(x+1)(x-1)", [-1, 0, 3]), ("х²", [0, 1, 4]), ("0,5x", [0, 0.5, 1]), ("x(x+1)", [0, 2, 6]),
    ("5", [5, 5, 5]), ("-x", [0, -1, -2]), ("2sqrt(4)", [4, 4, 4]), ("log10(100)", [2, 2, 2]),
    ("log2(8)x", [0, 3, 6]), ("sin(0)", [0, 0, 0]),
])
def test_school_formulas_are_understood(formula, expected):
    result = study.calculate_points(formula, np.array([0.0, 1.0, 2.0]))
    assert result == pytest.approx(expected)


@pytest.mark.parametrize("formula", [
    "__import__('os')", "x.real", "[x]", "open('a')", "lambda: 1", "x if x else 1", "'a'", "x;x",
    "", "sin", "sin(x, 1)", "abs(x=1)", "y+z", "x+" * 60 + "x", "(" * 100 + "x" + ")" * 100,
])
def test_unsafe_or_wrong_formula_is_rejected(formula):
    with pytest.raises(StudyProblem):
        study.calculate_points(formula, np.array([1.0]))


def test_plot_handles_breaks_and_wrong_limits():
    assert study.plot_functions(["1/x", "tan(x)", "sqrt(x)", "5"], -5, 5).size == study.PLOT_SIZE
    for formulas, start, end in (([], 0, 1), (["x"] * 6, 0, 1), (["x"], 1, 1), (["x"], 0, 1e9),
                                 (["sqrt(-1-x^2)"], -1, 1)):
        with pytest.raises(StudyProblem):
            study.plot_functions(formulas, start, end)


@pytest.mark.parametrize("value, source, target, expected", [
    ("100", "км/ч", "м/с", "27,777778 м/с"), ("0", "°C", "°F", "32 °F"), ("1,5", "ГБ", "МБ", "1536 МБ"),
    ("300", "K", "°C", "26,85 °C"), ("1", "га", "м2", "10000 м2"), ("2", "ч", "мин", "120 мин"),
])
def test_units_are_converted(value, source, target, expected):
    assert study.convert_units(value, source, target).endswith(expected)


@pytest.mark.parametrize("value, source, target", [
    ("1", "кг", "м"), ("много", "м", "км"), ("-300", "°C", "K"), ("nan", "м", "км"), ("1e30", "м", "км"),
])
def test_impossible_conversion_is_rejected(value, source, target):
    with pytest.raises(StudyProblem):
        study.convert_units(value, source, target)


def test_calendar_event_text_cannot_add_new_fields():
    content = study.build_event("Тест; физика\r\nATTACH:http://bad.com", NOW, 45, "Каб. 5, 2 этаж")
    assert "DTSTART:20261130T200000" in content and "DTEND:20261130T204500" in content
    unfolded = content.replace("\r\n ", "")
    assert not any(line.startswith("ATTACH") for line in unfolded.splitlines())
    assert "LOCATION:Каб. 5\\, 2 этаж" in unfolded
    long = study.build_event("Очень длинное название " * 20, NOW, 45)
    assert all(len(line.encode()) <= 75 for line in long.split("\r\n"))


def test_trainer_is_safe_and_checked():
    page = web_pages.build_trainer("Слова", [{"question": "</script>", "answers": ["cat", "a cat"]}])
    assert page.count("</script>") == 1 and "a cat" in page
    for item in ({}, {"question": "а", "answers": []}, {"question": "а", "answers": [" "]}):
        with pytest.raises(ValueError):
            web_pages.build_trainer("Слова", [item])


# ---------- Дела и расходы ----------

@pytest.fixture
def memory(tmp_path):
    store = MemoryStore(tmp_path / "memory.db")
    yield store
    store.close()


def test_done_tasks_go_last(memory):
    memory.add_task("первое", NOW)
    memory.add_task("второе", NOW)
    first = memory.list_tasks()[0]
    assert memory.set_task_done(first.id, True) and not memory.set_task_done(999, True)
    assert [(task.text, task.is_done) for task in memory.list_tasks()] == [
        ("второе", False), ("первое", True)]
    memory.erase_all()
    assert memory.list_tasks() == []


def test_expenses_are_exact_and_filtered_by_days(memory):
    for _ in range(10):
        memory.add_expense(0.1, "еда", "", NOW)
    memory.add_expense(50, "книги", "", NOW - timedelta(days=6, hours=10))
    memory.add_expense(70, "игры", "", NOW - timedelta(days=40))
    assert memory.sum_expenses("today", NOW) == {"еда": 1.0}
    assert memory.sum_expenses("week", NOW) == {"книги": 50.0, "еда": 1.0}
    assert list(memory.sum_expenses("all", NOW)) == ["игры", "книги", "еда"]


# ---------- Файлы ----------

def make_pdf(path: Path, widths: list[int]) -> Path:
    writer = PdfWriter()
    for width in widths:
        writer.add_blank_page(width=width, height=100)
    with path.open("wb") as file:
        writer.write(file)
    return path


def get_widths(path: Path) -> list[int]:
    return [int(page.mediabox.width) for page in PdfReader(path).pages]


def test_pdfs_are_merged_in_order_and_pages_extracted(tmp_path):
    first, second = make_pdf(tmp_path / "1.pdf", [101, 102]), make_pdf(tmp_path / "2.pdf", [201])
    merged = file_tools.merge_pdfs([second, first], tmp_path / "вместе.pdf")
    assert get_widths(merged) == [201, 101, 102] and get_widths(first) == [101, 102]
    part = file_tools.extract_pdf_pages(merged, "3, 1–2", tmp_path / "часть.pdf")
    assert get_widths(part) == [102, 201, 101]


@pytest.mark.parametrize("pages", ["", "0", "4", "2-1", "а", "1-", "1;2"])
def test_wrong_pages_are_rejected(tmp_path, pages):
    source = make_pdf(tmp_path / "1.pdf", [100, 100, 100])
    with pytest.raises(FileProblem):
        file_tools.extract_pdf_pages(source, pages, tmp_path / "часть.pdf")
    assert not (tmp_path / "часть.pdf").exists()


def test_broken_and_protected_pdfs_are_explained(tmp_path):
    good, broken = make_pdf(tmp_path / "1.pdf", [100]), tmp_path / "2.pdf"
    broken.write_bytes(b"broken")
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.encrypt("secret", algorithm="RC4-128")
    with (tmp_path / "3.pdf").open("wb") as file:
        writer.write(file)
    for other, text in ((broken, "повреждён"), (tmp_path / "3.pdf", "паролем")):
        with pytest.raises(FileProblem, match=text):
            file_tools.merge_pdfs([good, other], tmp_path / "вместе.pdf")


def test_duplicates_are_found_by_content_and_nothing_changes(tmp_path):
    (tmp_path / "node_modules").mkdir()
    for name, content in (("а.txt", b"same"), ("б.txt", b"same"), ("в.txt", b"diff"),
                          ("node_modules/г.txt", b"same"), ("д.txt", b""), ("е.txt", b"")):
        (tmp_path / name).write_bytes(content)
    before = sorted(tmp_path.rglob("*"))
    groups = file_tools.find_duplicates(tmp_path, {"node_modules"})
    assert [sorted(path.name for path in group) for group in groups] == [["а.txt", "б.txt"]]
    assert sorted(tmp_path.rglob("*")) == before


@pytest.mark.parametrize("title", ["", "con", "..\\..", "a/b:c*?", "LPT1", "я" * 200])
def test_file_name_is_safe(title):
    name = file_tools.clean_name(title)
    assert name and len(name) <= 50 and not set(name) & set('\\/:*?"<>|.')
    assert name.lower() not in {"con", "lpt1"}


# ---------- Действия на компьютере ----------

@pytest.fixture
def computer(tmp_path, monkeypatch):
    mine = tmp_path / "Личные"
    (mine / "Jarvis").mkdir(parents=True)
    opened = []
    monkeypatch.setattr(computer_module, "get_user_folders", lambda: [mine])
    monkeypatch.setattr(computer_module.os, "startfile", opened.append)
    result = Computer(mine / "Jarvis")
    result.test_opened = opened
    return result


def test_video_names_authors_and_uses_ordinary_voice(computer, monkeypatch):
    spoken, created = [], []
    computer.create_speech = lambda text: (spoken.append(text) or np.ones(100, dtype=np.int16), 22050)
    monkeypatch.setattr(media, "create_video",
                        lambda scenes, path, music: created.append((scenes, path)) or path)
    scene = {"text": "Сатурн", "picture": None, "seconds": 5, "narration": "Это Сатурн"}
    path = computer.create_video("Космос", [scene], "", [f"Автор {n}, CC BY" for n in range(5)])
    scenes = created[0][0]
    assert spoken == ["Это Сатурн"] and computer.test_opened == [path]
    assert len(scenes) == 3 and "Автор 0" in scenes[1].text and "Автор 4" in scenes[2].text


@pytest.mark.parametrize("name", ["../secret.mp4", "C:/Windows/notepad.exe", "нет.mp4"])
def test_media_outside_user_folders_is_protected(computer, name):
    with pytest.raises(FileProblem):
        computer.cut_video(name, 0, 1)


def test_screen_is_not_captured_without_picture_service(computer, memory, monkeypatch):
    calls = []
    monkeypatch.setattr(Computer, "capture_window", lambda self, name="": calls.append(name))
    tools = {tool.name: tool for tool in create_tools(computer, memory, lambda: NOW)}
    with pytest.raises(ToolFailure, match="GigaChat"):
        tools["look_at_screen"].run(question="что делать?")
    assert calls == []


def test_recording_and_screen_tools_are_protected(computer, memory):
    tools = {tool.name: tool for tool in create_tools(computer, memory, lambda: NOW)}
    for name in ("start_recording", "look_at_screen"):
        assert tools[name].is_risky and tools[name].is_private
    assert tools["look_at_screen"].returns_untrusted and tools["look_at_screen"].confirmation({})
    assert not any(word in tool.description.lower() for tool in tools.values()
                   for word in ("чит-код", "автоматически играть"))


# ---------- Группы действий ----------

class Brain:
    is_private = True

    def __init__(self, *answers):
        self.answers, self.tools = list(answers), []

    def chat(self, messages, tools):
        self.tools.append([tool["function"]["name"] for tool in tools])
        answer = self.answers.pop(0)
        if isinstance(answer, str):
            return {"role": "assistant", "content": answer}
        return {"role": "assistant", "content": "", "tool_calls": [{
            "id": "1", "type": "function",
            "function": {"name": answer[0], "arguments": json.dumps(answer[1])},
        }]}


def test_every_tool_group_is_known_and_described(computer, memory):
    tools = create_tools(computer, memory, lambda: NOW)
    assert {tool.group for tool in tools if tool.group} == set(TOOL_GROUPS)
    assert len({tool.name for tool in tools}) == len(tools) >= 88


def test_hidden_group_can_be_enabled_by_ai():
    log = []
    agent = Agent([
        Tool("simple", "Обычное", {}, lambda: "ок"),
        Tool("draw_plot", "График", {}, lambda: log.append(1) or "готово", group="study"),
        Tool("secret", "Личное", {}, lambda: "нет", group="study", is_private=True),
    ])
    brain = Brain((ENABLE_TOOL, {"group": "study"}), ("draw_plot", {}), "Готово.")
    brain.is_private = False
    assert agent.start(brain, "система", [], "помоги").text == "Готово."
    assert brain.tools[0] == ["simple", ENABLE_TOOL]
    # Подключение группы не открывает то, что запрещено этому сервису.
    assert brain.tools[1] == ["simple", "draw_plot", ENABLE_TOOL] and log == [1]


def test_unknown_group_is_explained():
    agent = Agent([Tool("plot", "График", {}, lambda: "", group="study")])
    brain = Brain((ENABLE_TOOL, {"group": "admin"}), (ENABLE_TOOL, ["x"]), "Не нашёл.")
    assert agent.start(brain, "", [], "помоги").text == "Не нашёл."


@pytest.mark.parametrize("request_text, group", [
    ("сделай видео про космос", "media"), ("запиши экран", "media"), ("обрежь ролик", "media"),
    ("подскажи, как пройти этот уровень", "games"), ("что делать дальше на экране", "games"),
    ("построй график y = x^2", "study"), ("помоги выучить слова", "study"),
    ("добавь в список дел молоко", "tasks"), ("я потратил 300 на еду", "tasks"),
    ("создай событие в календаре", "tasks"), ("объедини эти pdf", "files"),
    ("найди одинаковые файлы", "files"),
])
def test_group_is_enabled_at_once_by_request(request_text, group):
    agent = Agent([Tool("tool", "Действие", {}, lambda: "", group=group)])
    brain = Brain("Готово.")
    agent.start(brain, "система", [], request_text)
    assert brain.tools[0][0] == "tool"


def test_group_stays_for_next_message_in_conversation():
    agent = Agent([Tool("cut", "Обрезать", {}, lambda: "", group="media")])
    brain = Brain("Готово.")
    history = [{"role": "user", "content": "сделай видео"}, {"role": "assistant", "content": "готово"}]
    agent.start(brain, "система", history, "теперь обрежь до пяти секунд")
    assert brain.tools[0][0] == "cut"


# ---------- Разговор ----------

@pytest.fixture(scope="module")
def base_model():
    model = IntentModel()
    model.train(TRAINING_PHRASES)
    return model


class GameComputer:
    def __init__(self, is_broken=False):
        self.opened, self.is_broken = [], is_broken

    def open_game(self, game):
        if self.is_broken:
            raise OSError("нет браузера")
        self.opened.append(game)

    def list_recent_files(self):
        return []

    def list_other_recent_files(self):
        return []

    def __getattr__(self, name):
        return lambda *arguments, **named: None


@pytest.mark.parametrize("brain", [None, Brain()])
def test_game_opens_at_once_with_or_without_ai(memory, base_model, brain):
    computer = GameComputer()
    jarvis = Assistant(memory, base_model, computer, lambda: brain, lambda: NOW)
    reply = jarvis.handle("Джарвис, давай сыграем в шахматы")
    assert computer.opened == ["chess"] and reply.phrase == "opening"
    assert brain is None or brain.tools == []


class RecordComputer(GameComputer):
    def __init__(self, problem=""):
        super().__init__()
        self.calls, self.problem = [], problem

    def start_recording(self, what):
        self.calls.append(what)
        if self.problem:
            raise MediaProblem(self.problem)
        return "Запись началась"

    def stop_recording(self):
        self.calls.append("stop")
        return "Запись сохранена"


@pytest.mark.parametrize("request_text, call", [
    ("запиши экран", "screen"), ("Джарвис, начни запись экрана", "screen"),
    ("запиши мой голос", "voice"), ("включи запись голоса", "voice"),
    ("останови запись", "stop"), ("закончи запись экрана", "stop"), ("хватит записывать", "stop"),
])
@pytest.mark.parametrize("brain", [None, Brain()])
def test_recording_is_controlled_at_once(memory, base_model, request_text, call, brain):
    computer = RecordComputer()
    reply = Assistant(memory, base_model, computer, lambda: brain, lambda: NOW).handle(request_text)
    assert computer.calls == [call] and memory.list_notes() == []
    # Голос Джарвиса не должен попасть в запись с микрофона.
    assert reply.is_silent is (call == "voice")


@pytest.mark.parametrize("request_text", [
    "запиши купить хлеб", "запиши экран нужно протереть", "запиши голосовать в пятницу",
])
def test_note_does_not_start_recording(memory, base_model, request_text):
    computer = RecordComputer()
    Assistant(memory, base_model, computer, lambda: None, lambda: NOW).handle(request_text)
    assert computer.calls == []


def test_window_receives_recording_event():
    from main import Application

    sent = []
    window = Application.__new__(Application)
    window._window = type("Window", (), {"run_js": lambda self, code: sent.append(code)})()
    window._is_page_ready = threading.Event()
    window._is_page_ready.set()
    # Событие передаёт свой параметр kind, и он не должен мешать названию события.
    window._emit("recording", kind="screen")
    assert '"type": "recording"' in sent[0] and '"kind": "screen"' in sent[0]


def test_recording_problem_is_explained(memory, base_model):
    computer = RecordComputer("микрофон не подключён")
    reply = Assistant(memory, base_model, computer, lambda: None, lambda: NOW).handle("запиши голос")
    assert "микрофон не подключён" in reply.text


def test_failed_game_is_explained(memory, base_model):
    jarvis = Assistant(memory, base_model, GameComputer(is_broken=True), lambda: None, lambda: NOW)
    assert jarvis.handle("открой шашки").phrase == "failed"
