import json
from pathlib import Path

from app.shortcuts import MARKER_NAME, SHORTCUT_NAME, Launch, ensure_shortcuts

LAUNCH = Launch(Path("C:/jarvis/jarvis.exe"), "", Path("C:/jarvis"), Path("C:/jarvis/jarvis.exe"))


def fake_writer(made):
    def write(path, launch):
        path.write_text(str(launch.target), encoding="utf-8")
        made.append(path)
    return write


def test_shortcuts_are_created_once(tmp_path):
    made = []
    desktop, menu = tmp_path / "desktop", tmp_path / "menu"
    created = ensure_shortcuts(tmp_path, LAUNCH, [desktop, menu], fake_writer(made))
    assert created == [desktop / SHORTCUT_NAME, menu / SHORTCUT_NAME]
    assert json.loads((tmp_path / MARKER_NAME).read_text(encoding="utf-8"))["target"].endswith("jarvis.exe")
    # Человек удалил ярлык: Джарвис не возвращает его сам.
    (desktop / SHORTCUT_NAME).unlink()
    assert ensure_shortcuts(tmp_path, LAUNCH, [desktop, menu], fake_writer(made)) == []


def test_moved_program_gets_new_shortcuts(tmp_path):
    made = []
    ensure_shortcuts(tmp_path, LAUNCH, [tmp_path / "desktop"], fake_writer(made))
    moved = Launch(Path("D:/apps/jarvis.exe"), "", Path("D:/apps"), Path("D:/apps/jarvis.exe"))
    assert ensure_shortcuts(tmp_path, moved, [tmp_path / "desktop"], fake_writer(made))
    assert (tmp_path / "desktop" / SHORTCUT_NAME).read_text(encoding="utf-8").startswith("D:")


def test_failed_shortcut_does_not_stop_program(tmp_path):
    def broken(path, launch):
        raise OSError("нет доступа")
    assert ensure_shortcuts(tmp_path, LAUNCH, [tmp_path / "desktop"], broken) == []
    assert not (tmp_path / MARKER_NAME).exists()
