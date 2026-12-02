"""Проверки самого кода: названия, описания, размер функций и забытые импорты."""

import ast
import builtins
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.actions import scripts
from app.actions.computer import Computer
from app.actions.document_editor import BACKUP_FOLDER
from app.actions.file_tools import SORT_GROUPS
from app.paths import system_program

PROJECT_FOLDER = Path(__file__).resolve().parent.parent
CODE_FILES = [
    PROJECT_FOLDER / "main.py",
    *sorted((PROJECT_FOLDER / "app").rglob("*.py")),
    *sorted((PROJECT_FOLDER / "tools").rglob("*.py")),
]
MAX_FUNCTION_LINES = 80
MAX_LINE_LENGTH = 105
SNAKE_CASE = re.compile(r"_{0,2}[a-z][a-z0-9_]*_{0,2}")
FOLDER_NAME = re.compile(r"[^A-ZА-ЯЁ\s]+")
# Здесь лежат чужие библиотеки и служебные файлы, а не код проекта.
SKIPPED_FOLDERS = {".venv", ".git", "__pycache__", "build", "dist", "voice_models"}


def read_tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def find_public(node: ast.AST) -> list[ast.AST]:
    """Возвращает классы, функции и методы без вложенных функций."""
    found = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
            if not child.name.startswith("_"):
                found.append(child)
            if isinstance(child, ast.FunctionDef):
                continue
        found += find_public(child)
    return found


def get_defined_names(tree: ast.Module) -> set[str]:
    names = set(dir(builtins)) | {"__file__", "__name__"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names |= {(alias.asname or alias.name).split(".")[0] for alias in node.names}
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            names.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


@pytest.mark.parametrize("path", CODE_FILES, ids=lambda path: path.name)
def test_every_name_is_defined_and_every_import_is_used(path):
    tree = read_tree(path)
    used = {
        node.id for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    assert used - get_defined_names(tree) == set()
    imported = {
        (alias.asname or alias.name).split(".")[0]
        for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert imported - used - {"annotations"} == set()


@pytest.mark.parametrize("path", CODE_FILES, ids=lambda path: path.name)
def test_public_code_is_described(path):
    tree = read_tree(path)
    assert ast.get_docstring(tree) or not tree.body
    assert [node.name for node in find_public(tree) if not ast.get_docstring(node)] == []


@pytest.mark.parametrize("path", CODE_FILES, ids=lambda path: path.name)
def test_functions_and_lines_are_short(path):
    functions = [node for node in ast.walk(read_tree(path)) if isinstance(node, ast.FunctionDef)]
    assert all(SNAKE_CASE.fullmatch(function.name) for function in functions)
    assert [
        function.name for function in functions
        if function.end_lineno - function.lineno + 1 > MAX_FUNCTION_LINES
    ] == []
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [number for number, line in enumerate(lines, 1) if len(line) > MAX_LINE_LENGTH] == []


def test_project_folders_are_lowercase_without_spaces():
    names = []
    for _, folders, _ in os.walk(PROJECT_FOLDER):
        folders[:] = [name for name in folders if name not in SKIPPED_FOLDERS]
        names += folders
    assert names and [name for name in names if not FOLDER_NAME.fullmatch(name)] == []


def test_created_folders_are_lowercase_without_spaces(tmp_path, monkeypatch):
    used = []
    monkeypatch.setattr(scripts, "run_script", lambda code, folder: used.append(folder.name))
    computer = Computer(tmp_path)
    computer.run_script("проверка", "print(1)")
    names = [*used, computer.pictures._folder.name, BACKUP_FOLDER, *SORT_GROUPS]
    assert [name for name in names if not FOLDER_NAME.fullmatch(name)] == []


def test_finished_program_runs_scripts_without_python(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "jarvis.exe"))
    with pytest.raises(scripts.ScriptProblem):
        scripts.find_runner()
    (tmp_path / "script_runner.exe").touch()
    assert scripts.find_runner() == [str(tmp_path / "script_runner.exe")]


def test_script_runner_shows_russian_text(tmp_path):
    script = tmp_path / "script.py"
    script.write_text("import sys\nprint('Привет', len(sys.argv))", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(PROJECT_FOLDER / "app" / "script_runner.py"), str(script)],
        capture_output=True, check=True,
    )
    assert result.stdout.decode("utf-8").strip() == "Привет 1"


def test_windows_programs_are_found_without_path(monkeypatch):
    monkeypatch.setenv("PATH", "")
    for name in ("shutdown.exe", "WindowsPowerShell/v1.0/powershell.exe"):
        assert Path(system_program(name)).is_file()
