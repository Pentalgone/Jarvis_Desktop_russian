"""Регрессионные проверки оригинального человекоподобного JARVIS."""

from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
INTERFACE = PROJECT / "user_interface"


def test_jarvis_model_is_procedural_humanoid_not_the_armoured_helmet():
    model = (INTERFACE / "js" / "scene" / "robots.js").read_text(encoding="utf-8")
    assert "createArmour" not in model
    assert "buildHead(head" in model
    assert "buildBody(figure" in model
    assert "eyeMaterial" in model
    assert "new THREE.TorusGeometry" in model or "new THREE.CylinderGeometry" in model
    assert "export async function createRobot" in model


def test_humanoid_keeps_the_live_agent_animation_contract():
    model = (INTERFACE / "js" / "scene" / "robots.js").read_text(encoding="utf-8")
    live_agent = (INTERFACE / "js" / "live_agent.js").read_text(encoding="utf-8")
    assert "return { group, head, lamps: [eyeMaterial, chestLamp], animate: () => {} }" in model
    assert "robot.head.rotation.set" in live_agent
    assert "robot.animate(time, this.level)" in live_agent


def test_home_screen_makes_jarvis_the_primary_visual_scene():
    styles = (INTERFACE / "css" / "screens.css").read_text(encoding="utf-8")
    appearance = (INTERFACE / "js" / "agents.js").read_text(encoding="utf-8")
    assert ".view-home > .agent-hero { grid-column: 1; grid-row: 2; }" in styles
    assert "0x63d9ff" in appearance
    assert "Оригинальный человекоподобный андроид Pentalgone JARVIS." in appearance


def test_sidebar_portrait_uses_the_same_original_android():
    loader = (INTERFACE / "js" / "portraits.js").read_text(encoding="utf-8")
    portrait = INTERFACE / "images" / "agents" / "jarvis-android.svg"
    assert portrait.is_file()
    assert 'id === "recordings"' in loader
    assert "images/agents/jarvis-android.svg" in loader
    svg = portrait.read_text(encoding="utf-8")
    assert "Pentalgone JARVIS" in svg
    assert "Iron Man" not in svg


def test_humanoid_model_has_layered_shoulders_and_arms():
    model = (INTERFACE / "js" / "scene" / "robots.js").read_text(encoding="utf-8")
    assert "function buildArm" in model
    assert "buildArm(figure, -1" in model
    assert "buildArm(figure, 1" in model
    assert "function panel" in model
    assert "emissiveIntensity: 1.45" in model
