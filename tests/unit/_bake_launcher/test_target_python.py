import logging
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from _bake_launcher import target_python
from _bake_launcher.target_python import (
    can_import,
    find_project_python,
    find_project_root,
    find_target_python,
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


INLINE_BAKEFILE = '# /// script\n# dependencies = ["bakefile"]\n# ///\n'


def _lookup_script_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, lock: str | None, synced: str | None
) -> tuple[Path, Path | None]:
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text(INLINE_BAKEFILE, encoding="utf-8")
    if lock is not None:
        (tmp_path / "bakefile.py.lock").write_text(lock, encoding="utf-8")
    env = tmp_path / "env"
    python = env / "bin" / "python"
    python.parent.mkdir(parents=True)
    (env / "pyvenv.cfg").write_text("prompt = bakefile.py\n", encoding="utf-8")
    if synced is not None:
        (env / "bake-synced.lock").write_text(synced, encoding="utf-8")
    monkeypatch.setattr(target_python, "can_find_package", lambda *_: True)

    def run_uv(
        cmd: list[str], *_args: object, **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout=f"{python}\n", stderr="")

    return python, find_target_python(bakefile, "bake.cli.bake", run_uv).python


@pytest.mark.parametrize(
    ("lock", "synced", "reused"),
    [
        pytest.param("lock a", "lock a", True, id="synced from this lock"),
        pytest.param("lock b", "lock a", False, id="synced from another lock"),
        pytest.param("lock a", None, False, id="synced before bake recorded the lock"),
        pytest.param(None, None, True, id="no lock yet"),
    ],
)
def test_script_env_is_reused_only_when_synced_from_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    lock: str | None,
    synced: str | None,
    reused: bool,
) -> None:
    python, found = _lookup_script_env(tmp_path, monkeypatch, lock=lock, synced=synced)
    assert found == (python if reused else None)


@pytest.mark.parametrize(
    "logged",
    [
        pytest.param("{env}", id="absolute"),
        pytest.param("`{env}`", id="in backticks, as uv before 0.13"),
        pytest.param("cache/env", id="relative to the bakefile's folder"),
    ],
)
def test_an_env_uv_rejects_is_stale_however_uv_logs_its_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, logged: str
) -> None:
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text(INLINE_BAKEFILE, encoding="utf-8")
    (tmp_path / "bakefile.py.lock").write_text("lock b", encoding="utf-8")
    env = tmp_path / "cache" / "env"
    env.mkdir(parents=True)
    (env / "pyvenv.cfg").write_text("prompt = bakefile.py\n", encoding="utf-8")
    subfolder = tmp_path / "sub"
    subfolder.mkdir()
    monkeypatch.chdir(subfolder)
    log = f"DEBUG Checking for Python environment at: {logged.format(env=env)}\nDEBUG next\n"

    def run_uv(
        cmd: list[str], *_args: object, **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 2, stdout="", stderr=log)

    lookup = find_target_python(bakefile, "bake.cli.bake", run_uv)

    assert lookup.stale_python == env / "bin" / "python"
