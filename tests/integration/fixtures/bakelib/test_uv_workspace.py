import json
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bake import context
from bake.bakebook.get import retry_load_module_with_uv_sync
from bake.ui import run
from bakelib.spaces.python import PythonSpace
from tests.utils.machine_guard import MISE_FOLDERS

Sync = Callable[[Path, pytest.MonkeyPatch], None]

_ROOT_PYPROJECT = """\
[project]
name = "root"
version = "0.0.0"
requires-python = ">=3.11"

[tool.uv]
package = false

[tool.uv.workspace]
members = ["svc-*"]
exclude = ["svc-own-lock"]
"""

_MEMBER_PYPROJECT = """\
[project]
name = "{name}"
version = "1.2.3"
requires-python = ">=3.11"

[build-system]
requires = ["uv_build"]
build-backend = "uv_build"
"""


def _write_project(folder: Path) -> None:
    package = folder / "src" / folder.name.replace("-", "_")
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    (folder / "pyproject.toml").write_text(_MEMBER_PYPROJECT.format(name=folder.name))


def _uv(folder: Path, *args: str) -> str:
    return run(["uv", *args], cwd=folder, capture_output=True, stream=False).stdout


def _installed(folder: Path) -> set[str]:
    listed = _uv(folder, "pip", "list", "--python", ".venv", "--format", "json")
    return {package["name"] for package in json.loads(listed)}


@pytest.fixture
def allowed_machine_commands() -> tuple[str, ...]:
    # these run for real: `workspace` puts mise's folders in tmp_path, else the guard refuses them
    return ("uv lock", "uv sync")


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_virtual_env: None) -> Path:
    _ = isolate_virtual_env
    monkeypatch.setenv("UV_OFFLINE", "1")
    for name in MISE_FOLDERS:
        monkeypatch.setenv(name, str(tmp_path / name))
    (tmp_path / "pyproject.toml").write_text(_ROOT_PYPROJECT)
    for name in ("svc-a", "svc-b", "svc-own-lock"):
        _write_project(tmp_path / name)
    _uv(tmp_path, "lock")
    _uv(tmp_path / "svc-own-lock", "lock")
    return tmp_path


def _set_up(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(folder)
    with context(chdir=folder):
        run(PythonSpace()._get_install_commands()[-1], cwd=folder)


def _update(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(folder)
    with context(chdir=folder):
        PythonSpace().update(no_tiers=True, include=["uv-upgrade"])


def _set_version(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(folder)
    with context(chdir=folder):
        PythonSpace().version("9.9.9")


def _retry_import(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(folder)
    retry_load_module_with_uv_sync(
        target_dir_path=folder / "bakefile.py",
        error=ImportError("No module named 'x'", name="x"),
        parent_dir=str(folder),
        loader=MagicMock(),
        module=MagicMock(),
    )


@pytest.mark.parametrize("sync", [_set_up, _update])
def test_syncing_one_member_keeps_every_member_installed(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, sync: Sync
) -> None:
    for name in ("svc-a", "svc-b"):
        sync(workspace / name, monkeypatch)
        assert _installed(workspace) == {"svc-a", "svc-b"}


@pytest.mark.parametrize("sync", [_set_up, _update, _set_version, _retry_import])
def test_syncing_the_root_after_a_member_keeps_every_member_installed(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, sync: Sync
) -> None:
    _set_up(workspace / "svc-a", monkeypatch)
    sync(workspace, monkeypatch)

    assert _installed(workspace) == {"svc-a", "svc-b"}


def test_the_import_retry_in_one_member_keeps_every_member_installed(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("svc-a", "svc-b"):
        _retry_import(workspace / name, monkeypatch)

    assert _installed(workspace) == {"svc-a", "svc-b"}


@pytest.mark.parametrize("sync", [_set_up, _update, _retry_import])
def test_a_project_the_workspace_excludes_keeps_its_own_environment(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, sync: Sync
) -> None:
    sync(workspace / "svc-own-lock", monkeypatch)

    assert _installed(workspace / "svc-own-lock") == {"svc-own-lock"}
    assert not (workspace / ".venv").exists()
