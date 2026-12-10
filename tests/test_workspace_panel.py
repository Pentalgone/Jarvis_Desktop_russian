"""Регрессионные проверки трёхпанельной оболочки JARVIS."""

from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
INTERFACE = PROJECT / "user_interface"


def test_workspace_rail_is_part_of_the_desktop_layout():
    page = (INTERFACE / "index.html").read_text(encoding="utf-8")
    styles = (INTERFACE / "css" / "workspace.css").read_text(encoding="utf-8")
    assert '<aside id="workspace-rail" class="workspace-rail"' in page
    assert 'id="workspace-status"' in page
    assert 'id="workspace-events"' in page
    assert '"side screen rail"' in styles
    assert "@media (max-width: 1280px)" in styles


def test_workspace_panel_uses_existing_live_state_and_navigation():
    page = (INTERFACE / "index.html").read_text(encoding="utf-8")
    script = (INTERFACE / "js" / "workspace_panel.js").read_text(encoding="utf-8")
    assert 'data-open-view="chat"' in page
    assert 'data-open-view="tasks"' in page
    assert 'data-count="tasks-open"' in page
    assert 'data-load="processor"' in page
    assert 'get("#status")' in script
    assert 'get("#brain-name")' in script
    assert 'new MutationObserver(refreshPanel)' in script


def test_workspace_assets_are_loaded_in_desktop_and_browser_demo():
    page = (INTERFACE / "index.html").read_text(encoding="utf-8")
    demo = (PROJECT / "demo" / "index.html").read_text(encoding="utf-8")
    assert 'href="css/workspace.css"' in page
    assert 'src="js/workspace_panel.js"' in page
    assert 'href="css/workspace.css"' in demo
    assert 'src="js/workspace_panel.js"' in demo
