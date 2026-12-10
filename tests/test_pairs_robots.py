"""«Найди пары» берёт роботов из зала агентов, и каждому нужен портрет."""

import re
from pathlib import Path

INTERFACE = Path(__file__).resolve().parent.parent / "user_interface"


def agent_ids() -> list[str]:
    text = (INTERFACE / "js" / "agents.js").read_text(encoding="utf-8")
    voices = text.split("const VOICES = {", 1)[1].split("};", 1)[0]
    return [voice for voice in re.findall(r"^  (\w+): \{", voices, re.MULTILINE) if voice != "none"]


def test_every_voice_has_a_portrait():
    for robot in agent_ids():
        assert (INTERFACE / "images" / "agents" / f"{robot}.webp").is_file(), robot


def test_pairs_never_need_more_robots_than_exist():
    # Раньше в списке был робот «fish», которого нет, и поле оставалось пустым.
    text = (INTERFACE / "games" / "pairs.js").read_text(encoding="utf-8")
    assert "const ROBOTS = [" not in text
    kinds = [int(number) for number in re.findall(r"kinds: (\d+)", text)]
    assert kinds and max(kinds) <= len(agent_ids())
