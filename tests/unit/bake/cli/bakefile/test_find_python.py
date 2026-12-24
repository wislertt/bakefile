from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from _bake_launcher.inline import read_inline
from bake.cli.bakefile.find_python import find_python
from bake.ui import run_uv
from bake.utils.constants import CMD_BAKEFILE, DEFAULT_FILE_NAME
from tests.conftest import RunCli
from tests.utils.cli import get_error_label, record_terminal


def test_a_script_reads_the_path_as_given(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # GitHub Actions gets a coloured console though stdout is a pipe
    _shown, terminal = record_terminal(coloured=True)
    monkeypatch.setattr("bake.ui.console.out", terminal)
    monkeypatch.setattr(
        "bake.cli.bakefile.find_python.find_python_path", lambda _: Path("/work/##[x]/python")
    )
    ctx: Any = SimpleNamespace(obj=SimpleNamespace(bakefile_path=None))
    find_python(ctx)
    assert capsys.readouterr().out == "/work/##[x]/python\n"


def test_find_python_cli_error_no_bakefile(
    tmp_path: Path,
    run_cli: RunCli,
) -> None:
    result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=["find-python"])

    assert result.exit_code == 1
    assert get_error_label() in result.err
    assert "Bakefile not found at" in result.err


def test_find_python_cli_success_with_uv_project_without_lock_and_venv(
    uv_project_folder_without_dep: Path,
    run_cli: RunCli,
    isolate_virtual_env: None,
) -> None:
    _ = isolate_virtual_env
    result = run_cli(
        command=CMD_BAKEFILE, dir_path=uv_project_folder_without_dep, args=["find-python"]
    )

    assert result.exit_code == 0
    assert len(result.out.splitlines()) == 1
    assert "This is the reinvoked Python." in result.err
    assert ".venv" in result.out
    assert "python" in result.out.lower()


def test_find_python_cli_success_with_uv_project_with_lock_without_venv(
    uv_project_folder_without_dep: Path,
    run_cli: RunCli,
    isolate_virtual_env: None,
) -> None:
    _ = isolate_virtual_env
    # Create lock but no venv
    run_uv(["lock"], cwd=uv_project_folder_without_dep)

    result = run_cli(
        command=CMD_BAKEFILE, dir_path=uv_project_folder_without_dep, args=["find-python"]
    )

    assert result.exit_code == 0
    assert len(result.out.splitlines()) == 1
    assert "This is the reinvoked Python." in result.err
    assert ".venv" in result.out
    assert "python" in result.out.lower()


def test_find_python_cli_error_no_inline_metadata_no_project(
    empty_project_folder_no_inline: Path,
    run_cli: RunCli,
    isolate_virtual_env: None,
) -> None:
    _ = isolate_virtual_env
    bakefile_path = empty_project_folder_no_inline / DEFAULT_FILE_NAME

    metadata = read_inline(bakefile_path)
    assert metadata is None

    result = run_cli(
        command=CMD_BAKEFILE,
        dir_path=empty_project_folder_no_inline,
        args=["find-python"],
    )

    assert result.exit_code == 1
    assert get_error_label() in result.err
    assert "No pyproject.toml found in" in result.err
