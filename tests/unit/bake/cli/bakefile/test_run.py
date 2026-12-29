from pathlib import Path
from unittest.mock import Mock

import pytest

from bake.ui import run
from bake.utils.constants import CMD_BAKEFILE, DEFAULT_FILE_NAME
from tests.conftest import RunCli
from tests.utils.cli import get_error_label
from tests.utils.found_python import FOUND_PYTHON, finds_python_of


@pytest.fixture
def folder_with_python(
    empty_project_folder_no_inline: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    finds = finds_python_of(empty_project_folder_no_inline / DEFAULT_FILE_NAME)
    monkeypatch.setattr("bake.cli.bakefile.run.find_python_path", finds)
    return empty_project_folder_no_inline


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> Mock:
    ran = Mock(wraps=run)
    monkeypatch.setattr("bake.cli.bakefile.run._run", ran)
    return ran


def test_run_help_shows_help(tmp_path: Path, run_cli: RunCli) -> None:
    result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=["run", "--help"])

    assert result.exit_code == 1
    assert "python <args>" in result.out
    assert "bakefile's Python environment" in result.out


@pytest.mark.slow
def test_run_module_with_inline_metadata(empty_project_folder: Path, run_cli: RunCli) -> None:
    # Create a simple test script that we can run as a module
    test_script = empty_project_folder / "test_module.py"
    test_script.write_text("print('hello from module')")

    result = run_cli(
        command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["run", "test_module"]
    )

    assert result.exit_code == 0
    assert "hello from module" in result.out


def test_run_module_with_the_python_it_finds(
    folder_with_python: Path, ran: Mock, run_cli: RunCli
) -> None:
    (folder_with_python / "test_module.py").write_text("print('hello from module')")

    result = run_cli(command=CMD_BAKEFILE, dir_path=folder_with_python, args=["run", "test_module"])

    assert result.exit_code == 0
    assert "hello from module" in result.out
    assert "python -m test_module" in result.err
    assert ran.call_args.args[0] == [str(FOUND_PYTHON), "-m", "test_module"]


@pytest.mark.slow
def test_run_script_file_with_inline_metadata(empty_project_folder: Path, run_cli: RunCli) -> None:
    # Create a simple test script
    test_script = empty_project_folder / "test_script.py"
    test_script.write_text("print('hello from script')")

    result = run_cli(
        command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["run", "test_script.py"]
    )

    assert result.exit_code == 0
    assert "hello from script" in result.out
    # Check that the echo shows the script name as typed, not full path
    assert "python test_script.py" in result.err


def test_run_script_file(folder_with_python: Path, ran: Mock, run_cli: RunCli) -> None:
    # Create a simple test script
    test_script = folder_with_python / "test_script.py"
    test_script.write_text("print('hello from script')")

    result = run_cli(
        command=CMD_BAKEFILE, dir_path=folder_with_python, args=["run", "test_script.py"]
    )

    assert result.exit_code == 0
    assert "hello from script" in result.out
    # Check that the echo shows the script name as typed, not full path
    assert "python test_script.py" in result.err
    assert ran.call_args.args[0] == [str(FOUND_PYTHON), str(test_script.resolve())]


def test_run_error_no_bakefile(tmp_path: Path, run_cli: RunCli) -> None:
    result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=["run", "pytest"])

    assert result.exit_code == 1
    assert get_error_label() in result.err
    assert "Bakefile not found at" in result.err


def test_run_with_args(folder_with_python: Path, run_cli: RunCli) -> None:
    # Create a test script that prints sys.argv
    test_script = folder_with_python / "test_args.py"
    test_script.write_text("import sys; print(' '.join(sys.argv[1:]))")

    result = run_cli(
        command=CMD_BAKEFILE,
        dir_path=folder_with_python,
        args=["run", "test_args.py", "arg1", "arg2"],
    )

    assert result.exit_code == 0
    assert "arg1 arg2" in result.out


def test_run_script_fails_with_non_zero_exit(folder_with_python: Path, run_cli: RunCli) -> None:
    # Create a test script that exits with error
    test_script = folder_with_python / "test_fail.py"
    test_script.write_text("import sys; sys.exit(42)")

    result = run_cli(
        command=CMD_BAKEFILE, dir_path=folder_with_python, args=["run", "test_fail.py"]
    )

    assert result.exit_code == 42
