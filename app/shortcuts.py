"""Ярлыки Джарвиса на рабочем столе и в меню «Пуск».

Ярлыки появляются при первом запуске. Если человек удалил ярлык, Джарвис не создаёт
его снова, пока программа лежит на том же месте. Если папку с программой перенесли,
ярлыки обновляются: старые вели бы в пустоту.
"""

import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

SHORTCUT_NAME = "Джарвис.lnk"
DESCRIPTION = "Джарвис — личный помощник для Windows"
MARKER_NAME = "shortcuts.json"


@dataclass(frozen=True)
class Launch:
    """Что запускает ярлык."""

    target: Path
    arguments: str
    folder: Path
    icon: Path


def find_launch(app_folder: Path) -> Launch:
    """exe запускает сам себя, а запуск из кода идёт через pythonw без чёрного окна."""
    if getattr(sys, "frozen", False):
        program = Path(sys.executable)
        return Launch(program, "", program.parent, program)
    project = Path(__file__).resolve().parent.parent
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return Launch(pythonw if pythonw.is_file() else Path(sys.executable), f'"{project / "main.py"}"',
                  project, app_folder / "user_interface" / "images" / "icon.ico")


def _shell_folders() -> list[Path]:
    from win32com.shell import shell, shellcon

    return [Path(shell.SHGetFolderPath(0, place, None, 0))
            for place in (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_PROGRAMS)]


def _write_link(path: Path, launch: Launch) -> None:
    import pythoncom
    from win32com.shell import shell

    pythoncom.CoInitialize()
    link = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
    link.SetPath(str(launch.target))
    link.SetArguments(launch.arguments)
    link.SetWorkingDirectory(str(launch.folder))
    link.SetIconLocation(str(launch.icon), 0)
    link.SetDescription(DESCRIPTION)
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 0)


def ensure_shortcuts(data_folder: Path, launch: Launch, folders: list[Path] | None = None,
                     write_link=_write_link) -> list[Path]:
    """Создаёт ярлыки, если их ещё не делали для этого места программы. Возвращает новые."""
    marker = data_folder / MARKER_NAME
    where = f"{launch.target} {launch.arguments}".strip()
    try:
        if json.loads(marker.read_text(encoding="utf-8")).get("target") == where:
            return []
    except (OSError, ValueError, AttributeError):
        pass
    created = []
    for folder in folders if folders is not None else _shell_folders():
        try:
            folder.mkdir(parents=True, exist_ok=True)
            write_link(folder / SHORTCUT_NAME, launch)
            created.append(folder / SHORTCUT_NAME)
        except Exception:
            # Без ярлыка программа всё равно работает, поэтому только записываем причину.
            logger.exception("Не получилось создать ярлык в %s", folder)
    if created:
        marker.write_text(json.dumps({"target": where}, ensure_ascii=False), encoding="utf-8")
    return created
