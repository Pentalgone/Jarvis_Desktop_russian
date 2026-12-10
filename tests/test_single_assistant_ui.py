"""Проверки единого визуального помощника и отдельного выбора голоса."""

from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
INTERFACE = PROJECT / "user_interface"


def test_voice_dialog_is_a_picker_not_a_robot_carousel():
    page = (INTERFACE / "index.html").read_text(encoding="utf-8")
    script = (INTERFACE / "js" / "app.js").read_text(encoding="utf-8")
    assert '<dialog id="agents" class="voice-picker"' in page
    assert 'data-voice="choice"' in page
    assert 'data-voice="preview"' in page
    assert 'data-agent="stage"' not in page
    assert "VoicePicker" in script
    assert "AgentCarousel" not in script


def test_visual_identity_does_not_depend_on_selected_voice():
    script = (INTERFACE / "js" / "app.js").read_text(encoding="utf-8")
    assert 'const JARVIS_VISUAL_ID = "jarvis";' in script
    assert 'const JARVIS_PORTRAIT_ID = "recordings";' in script
    assert "liveAgent.show(JARVIS_VISUAL_ID" in script
    assert "showPortrait(image, JARVIS_PORTRAIT_ID)" in script
    assert "getJarvisAppearance().name" in script
