from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bake.cli.bakefile import venv as venv_mod
from bake.ui import run_uv
from bake.ui.look import MARKS
from bake.utils.constants import CMD_BAKEFILE, CMD_INIT, DEFAULT_FILE_NAME
from bake.utils.exceptions import PythonNotFoundError
from tests.conftest import RunCli
from tests.utils.cli import get_error_label, record_live_terminal, shows_spinner
from tests.utils.found_python import finds_python_of


@pytest.fixture
def linked_folder(tmp_path: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch) -> Path:
    run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=[CMD_INIT, "--inline"])
    env_dir = tmp_path / "env"
    env_dir.mkdir()
    finds = finds_python_of(tmp_path / DEFAULT_FILE_NAME, env_dir / "bin" / "python")
    monkeypatch.setattr(venv_mod, "find_python_path", finds)
    return tmp_path


@pytest.mark.slow
def test_venv_creates_symlink_for_pep723(
    empty_project_folder: Path,
    run_cli: RunCli,
) -> None:
    bakefile_path = empty_project_folder / DEFAULT_FILE_NAME
    dummy_test_package = "leetcode-py-sdk"
    run_uv(
        ["add", dummy_test_package, "--script", str(bakefile_path.name)], cwd=bakefile_path.parent
    )

    result = run_cli(command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["venv"])

    venv_path = empty_project_folder / ".venv"
    assert result.exit_code == 0
    assert venv_path.is_symlink()
    assert f"{MARKS.ok} .venv  linked to " in result.err


def test_venv_fails_when_venv_directory_exists(
    linked_folder: Path,
    run_cli: RunCli,
) -> None:
    # Create a real .venv directory
    venv_path = linked_folder / ".venv"
    venv_path.mkdir()

    result = run_cli(command=CMD_BAKEFILE, dir_path=linked_folder, args=["venv"])

    assert result.exit_code == 1
    assert get_error_label() in result.err
    assert "already exists (directory)" in result.err


def test_venv_fails_when_symlink_exists_without_force(
    linked_folder: Path,
    run_cli: RunCli,
) -> None:
    # Create symlink first
    run_cli(command=CMD_BAKEFILE, dir_path=linked_folder, args=["venv"])

    result = run_cli(command=CMD_BAKEFILE, dir_path=linked_folder, args=["venv"])

    assert result.exit_code == 1
    assert get_error_label() in result.err
    assert "already exists (symlink" in result.err


def test_venv_force_overwrites_symlink(
    linked_folder: Path,
    run_cli: RunCli,
) -> None:
    # Create symlink first
    run_cli(command=CMD_BAKEFILE, dir_path=linked_folder, args=["venv"])
    venv_path = linked_folder / ".venv"
    assert venv_path.is_symlink()

    result = run_cli(command=CMD_BAKEFILE, dir_path=linked_folder, args=["venv", "--force"])

    assert result.exit_code == 0
    assert venv_path.resolve() == (linked_folder / "env").resolve()
    assert f"{MARKS.ok} .venv  linked to " in result.err


def test_venv_force_does_not_remove_real_directory(
    linked_folder: Path,
    run_cli: RunCli,
) -> None:
    venv_path = linked_folder / ".venv"
    venv_path.mkdir()

    result = run_cli(command=CMD_BAKEFILE, dir_path=linked_folder, args=["venv", "--force"])

    assert result.exit_code == 1
    assert get_error_label() in result.err
    assert "already exists (directory)" in result.err


def test_venv_runs_sync_for_pyproject(
    uv_project_folder_without_dep: Path,
    run_cli: RunCli,
    isolate_virtual_env: None,
) -> None:
    _ = isolate_virtual_env
    result = run_cli(command=CMD_BAKEFILE, dir_path=uv_project_folder_without_dep, args=["venv"])

    venv_path = uv_project_folder_without_dep / ".venv"
    assert result.exit_code == 0
    assert venv_path.exists()
    assert f"{MARKS.ok} .venv  ready at {venv_path}" in result.err


def test_venv_fails_when_no_bakefile(
    tmp_path: Path,
    run_cli: RunCli,
) -> None:
    result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=["venv"])

    assert result.exit_code == 1
    assert get_error_label() in result.err
    assert "Bakefile not found" in result.err


def test_venv_fails_when_python_not_found(
    linked_folder: Path,
    run_cli: RunCli,
    isolate_virtual_env: None,
) -> None:
    _ = isolate_virtual_env
    from unittest.mock import patch

    with patch(
        "bake.cli.bakefile.venv.find_python_path", side_effect=PythonNotFoundError("no python")
    ):
        result = run_cli(command=CMD_BAKEFILE, dir_path=linked_folder, args=["venv"])

    assert result.exit_code == 1
    assert get_error_label() in result.err
    assert "no python" in result.err


def test_venv_shows_a_spinner_while_it_waits_on_uv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = MagicMock()
    ctx.obj.bakefile_path = tmp_path / DEFAULT_FILE_NAME
    ctx.obj.bakefile_path.touch()
    env_dir = tmp_path / "env"
    env_dir.mkdir()
    monkeypatch.setattr(venv_mod, "is_standalone_bakefile", lambda _: True)
    monkeypatch.setattr(venv_mod, "find_python_path", lambda _: env_dir / "bin" / "python")
    shown = record_live_terminal(monkeypatch)

    venv_mod.venv(ctx, force=False)

    assert shows_spinner(shown.getvalue(), ".venv")
    assert shown.getvalue().count(f"{MARKS.ok} ") == 1
