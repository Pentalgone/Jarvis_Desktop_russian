"""Проверки изоляции и read-only инструментов ProjectWorkspace."""
from pathlib import Path

import pytest

from app.actions.project_workspace import ProjectWorkspace, WorkspaceError


@pytest.fixture
def workspace(tmp_path):
    jarvis = tmp_path / "jarvis"
    office = tmp_path / "office"
    jarvis.mkdir()
    office.mkdir()
    (jarvis / "app").mkdir()
    (jarvis / "app" / "agent.py").write_text("API_KEY = 'secret-value'\nprint('hello')", encoding="utf-8")
    (jarvis / "README.md").write_text("read only bridge", encoding="utf-8")
    (jarvis / ".env").write_text("API_KEY=never-read", encoding="utf-8")
    (jarvis / ".git").mkdir()
    (office / "main.py").write_text("FastAPI application", encoding="utf-8")
    return ProjectWorkspace({"jarvis": jarvis, "ai_office": office})


def test_lists_only_allowlisted_project_files(workspace):
    result = workspace.list_directory("jarvis", ".")
    assert "README.md" in result
    assert ".env" not in result and ".git" not in result


def test_reads_text_and_redacts_secret(workspace):
    result = workspace.read_file("jarvis", "app/agent.py")
    assert "hello" in result
    assert "secret-value" not in result
    assert "[СКРЫТО]" in result
    credentials = workspace._redact("GIGACHAT_CREDENTIALS = 'oauth-secret'\nSECRET_KEY=private-value")
    assert "oauth-secret" not in credentials and "private-value" not in credentials


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd", ".env", ".git/config", ".venv/pyvenv.cfg"])
def test_rejects_traversal_and_private_paths(workspace, path):
    with pytest.raises(WorkspaceError):
        workspace.read_file("jarvis", path)


def test_projects_are_isolated(workspace):
    with pytest.raises(WorkspaceError):
        workspace.read_file("jarvis", "../office/main.py")
    assert "FastAPI" in workspace.read_file("ai_office", "main.py")


def test_search_finds_text_without_entering_git_or_env(workspace):
    result = workspace.search_text("jarvis", "read only")
    assert "README.md" in result
    assert ".env" not in result and ".git" not in result


def test_git_commands_are_fixed_and_read_only(workspace, monkeypatch):
    calls = []
    class Result:
        returncode = 0
        stdout = "## main"
    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return Result()
    monkeypatch.setattr("app.actions.project_workspace.subprocess.run", fake_run)
    assert workspace.git_status("jarvis") == "## main"
    assert calls[0][0][2:] == ["status", "--short", "--branch"]
    assert calls[0][1]["shell"] is False


def test_registered_project_tools_always_require_confirmation():
    from app.brain.toolbox import _create_project_workspace_tools

    tools = _create_project_workspace_tools()
    names = {tool.name for tool in tools}
    assert names == {
        "project_list_directory",
        "project_read_file",
        "project_search_text",
        "project_git_status",
        "project_git_diff",
    }
    assert all(tool.locked_confirmation and tool.confirmation for tool in tools)


def test_search_rejects_non_text_file(workspace):
    (workspace.roots["jarvis"] / "binary.bin").write_bytes(b"not text")
    with pytest.raises(WorkspaceError):
        workspace.search_text("jarvis", "text", "binary.bin")
