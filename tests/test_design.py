"""Проверки оформления: файлы 3D, темы и агенты для всех голосов."""

import json
import re
from pathlib import Path

import pytest

from app.settings import THEMES, SettingsStore
from app.voice.voices import CLONE_VOICE, RECORDINGS_VOICE, SILENT_VOICE, VOICES

INTERFACE = Path(__file__).resolve().parent.parent / "user_interface"
OWN_SCRIPTS = sorted((INTERFACE / "js").rglob("*.js"))
# Импорты бывают и многострочными, поэтому ищем только адрес после слова from.
IMPORT = re.compile(r"""^(?:import|export|\})[^;'"]*?from\s+['"]([^'"]+)['"]""", re.MULTILINE)


def find_import(script: Path, address: str) -> Path:
    page = (INTERFACE / "index.html").read_text(encoding="utf-8")
    places = json.loads(re.search(r'<script type="importmap">(.*?)</script>', page, re.S)[1])
    for name, target in places["imports"].items():
        if address == name or (name.endswith("/") and address.startswith(name)):
            return INTERFACE / (target + address[len(name):])
    return (script.parent / address).resolve()


@pytest.mark.parametrize(
    "script", [*OWN_SCRIPTS, *sorted((INTERFACE / "vendor").rglob("*.js"))],
    ids=lambda path: path.relative_to(INTERFACE).as_posix())
def test_every_imported_file_exists(script):
    code = script.read_text(encoding="utf-8")
    missing = [
        address for address in IMPORT.findall(code) if not find_import(script, address).is_file()
    ]
    assert missing == []


def test_window_does_not_load_anything_from_internet():
    files = [INTERFACE / "index.html", *OWN_SCRIPTS, *(INTERFACE / "css").glob("*.css")]
    for path in files:
        content = path.read_text(encoding="utf-8")
        assert not re.search(r"""(?:src|href)=["']https?:|url\(["']?https?:""", content), path.name


def test_armour_files_match_scripts():
    folder = INTERFACE / "models" / "armour"
    script = (INTERFACE / "js" / "scene" / "armour.js").read_text(encoding="utf-8")
    builder = (INTERFACE.parent / "tools" / "build_armour.py").read_text(encoding="utf-8")
    robots = (INTERFACE / "js" / "scene" / "robots.js").read_text(encoding="utf-8")
    parts = re.findall(r"^  (\w+): \{ rows: (\d+), columns: (\d+) \},$", script, re.M)
    folders = set(re.findall(r'folder: "(\w+)"', robots))
    assert folders == {path.name for path in folder.iterdir()}
    for name, rows, columns in parts:
        assert f'"{name}": ({rows}, {columns})' in builder
        # Шея у всех роботов одна и лежит в папке Джарвиса.
        for robot in {"jarvis"} if name == "neck" else folders:
            model = folder / robot / f"{name}.bin"
            # У каждой точки сетки три числа по четыре байта.
            assert model.stat().st_size == int(rows) * int(columns) * 12
            for kind in ("color", "normal", "surface"):
                assert (folder / robot / f"{name}_{kind}.webp").is_file()
    assert (INTERFACE / "vendor" / "three" / "LICENSE").is_file()


def test_intro_moves_every_piece_except_mask():
    scene = INTERFACE / "js" / "scene"
    pieces = (scene / "armour_pieces.js").read_text(encoding="utf-8")
    intro = (scene / "intro_scene.js").read_text(encoding="utf-8")
    known = set(re.findall(r"^  (\w+): \{ source:", pieces, re.M))
    flying = set(re.findall(r"^  (\w+): \{ from:", intro, re.M))
    # Маска не прилетает, а поднимается перед глазами.
    assert flying == known - {"mask"}


def test_every_orb_place_is_known():
    page = (INTERFACE / "index.html").read_text(encoding="utf-8")
    script = (INTERFACE / "js" / "orb_place.js").read_text(encoding="utf-8")
    known = set(re.findall(r"^  (\w+): \{ size:", script, re.M))
    assert set(re.findall(r'data-orb="(\w+)"', page)) == known


def test_window_has_all_elements_for_scripts():
    page = (INTERFACE / "index.html").read_text(encoding="utf-8")
    elements = set(re.findall(r'id="([\w-]+)"', page))
    for script in OWN_SCRIPTS:
        code = script.read_text(encoding="utf-8")
        wanted = set(re.findall(r'getElement(?:ById)?\("([\w-]+)"\)', code))
        assert wanted <= elements, script.name
    app = (INTERFACE / "js" / "app.js").read_text(encoding="utf-8")
    for page_name in re.findall(r'showSettingsPage\("(\w+)"\)', app):
        assert f'data-page-content="{page_name}"' in page


def test_every_voice_has_agent():
    agents = (INTERFACE / "js" / "agents.js").read_text(encoding="utf-8")
    robots = (INTERFACE / "js" / "scene" / "robots.js").read_text(encoding="utf-8")
    known_robots = robots[robots.index("const ROBOTS"):]
    # Голос Fish Audio теперь у Джарвиса и Титана, отдельного агента у него нет.
    for voice in (RECORDINGS_VOICE, CLONE_VOICE, *VOICES):
        assert re.search(rf"^  {voice}:", agents, re.M), voice
        assert f"  {voice}: {{ folder:" in known_robots, voice
        assert (INTERFACE / "images" / "agents" / f"{voice}.webp").is_file(), voice
    assert re.search(rf"^  {SILENT_VOICE}:", agents, re.M)


def test_themes_are_the_same_everywhere(tmp_path):
    scripts = (INTERFACE / "js" / "themes.js").read_text(encoding="utf-8")
    styles = (INTERFACE / "css" / "themes.css").read_text(encoding="utf-8")
    assert tuple(re.findall(r"^  (\w+): \{$", scripts, re.M)) == THEMES
    assert all(f'[data-theme="{theme}"]' in styles for theme in THEMES)
    settings = SettingsStore(tmp_path)
    settings.update({"theme": "plum", "intro_enabled": False})
    assert SettingsStore(tmp_path).get("theme") == "plum"
    with pytest.raises(ValueError):
        settings.update({"theme": "../plum"})
