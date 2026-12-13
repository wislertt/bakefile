import logging
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from _bake_launcher.target_python import (
    can_import,
    find_project_python,
    find_project_root,
    logger,
)
from bake.ui.logger import capsys_to_logs, setup_logging
from bake.ui.logger.keys import LogKey


def test_launcher_log_names_the_calling_function(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").touch()
    setup_logging(level_per_module={"": logging.DEBUG})
    find_project_root(tmp_path / "bakefile.py")
    [log] = [log for log in capsys_to_logs(capsys) if log[LogKey.NAME] == "bake.launcher"]
    assert log[LogKey.MESSAGE] == f"Found project root at {tmp_path}"
    assert log[LogKey.FUNCTION_NAME] == "find_project_root"


def test_launcher_logs_nothing_before_logging_is_imported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pyproject.toml").touch()
    setup_logging(level_per_module={"": logging.DEBUG})
    monkeypatch.delitem(sys.modules, "logging")
    assert find_project_root(tmp_path / "bakefile.py") == tmp_path
    assert capsys.readouterr().err == ""


def test_launcher_logger_supports_every_level(capsys: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG})
    logger.info("an info record")
    [log] = [log for log in capsys_to_logs(capsys) if log[LogKey.NAME] == "bake.launcher"]
    assert (log[LogKey.LEVEL], log[LogKey.MESSAGE]) == ("INFO", "an info record")


def _find_with_virtual_env(
    project_root: Path, virtual_env: Path, monkeypatch: pytest.MonkeyPatch
) -> list[tuple[Path, Mapping[str, str | None] | None]]:
    monkeypatch.setenv("VIRTUAL_ENV", str(virtual_env))
    python = project_root / ".venv" / "bin" / "python"
    calls: list[tuple[Path, Mapping[str, str | None] | None]] = []

    def run_uv(
        cmd: list[str], cwd: Path, *, env: Mapping[str, str | None] | None = None
    ) -> subprocess.CompletedProcess[str]:
        calls.append((cwd, env))
        stderr = f"Found `cpython-3.13` at `{python}` (virtual environment)"
        return subprocess.CompletedProcess(cmd, 0, stdout=f"{python}\n", stderr=stderr)

    assert find_project_python(project_root, run_uv) == python
    return calls


def test_project_python_ignores_a_virtual_env_outside_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "worktree"
    calls = _find_with_virtual_env(project, tmp_path / "main" / ".venv", monkeypatch)
    assert calls == [(project, {"VIRTUAL_ENV": None})]


def test_project_python_keeps_a_virtual_env_inside_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _find_with_virtual_env(tmp_path, tmp_path / "venv-alt", monkeypatch)
    assert calls == [(tmp_path, None)]


def test_can_import_is_false_when_the_python_is_gone(tmp_path: Path) -> None:
    assert can_import(tmp_path / ".venv" / "bin" / "python", "bake") is False
