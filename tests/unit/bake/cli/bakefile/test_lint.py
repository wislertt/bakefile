from pathlib import Path
from unittest.mock import patch

import pytest
import typer

from bake.manage.tool_pins import TOOL_PINS
from bake.utils.constants import CMD_BAKEFILE, CMD_LINT, DEFAULT_FILE_NAME
from tests.conftest import RunCli

RUFF_FORMAT = f"ruff@{TOOL_PINS['ruff']} format"
RUFF_CHECK = f"ruff@{TOOL_PINS['ruff']} check"
TY_CHECK = f"ty@{TOOL_PINS['ty']} check"


def test_lint_default_runs_all_linters(empty_project_folder: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["--dry-run", CMD_LINT]
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK in result.err


def test_lint_only_bakefile(empty_project_folder: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["--dry-run", CMD_LINT, "-b"]
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK in result.err


def test_lint_no_ruff_format(empty_project_folder: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE,
        dir_path=empty_project_folder,
        args=["--dry-run", CMD_LINT, "--no-ruff-format"],
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT not in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK in result.err


def test_lint_no_ruff_check(empty_project_folder: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE,
        dir_path=empty_project_folder,
        args=["--dry-run", CMD_LINT, "--no-ruff-check"],
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK not in result.err
    assert TY_CHECK in result.err


def test_lint_no_ty(empty_project_folder: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["--dry-run", CMD_LINT, "--no-ty"]
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK not in result.err


def test_lint_combined_flags(empty_project_folder: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE,
        dir_path=empty_project_folder,
        args=["--dry-run", CMD_LINT, "-b", "--no-ty"],
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK not in result.err


def test_lint_all_linters_disabled(empty_project_folder: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE,
        dir_path=empty_project_folder,
        args=["--dry-run", CMD_LINT, "--no-ruff-format", "--no-ruff-check", "--no-ty"],
    )

    assert result.exit_code == 0
    assert "All linters disabled" in result.err


def test_lint_no_bakefile(tmp_path: Path, run_cli: RunCli) -> None:
    result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=[CMD_LINT])

    assert result.exit_code == 1
    assert "Bakefile not found" in result.err


def test_lint_reports_error_when_linter_fails(empty_project_folder: Path, run_cli: RunCli) -> None:
    """Test that lint reports error when a linter raises typer.Exit with non-zero exit code."""

    def mock_run_ruff_check(*_, **__):
        raise typer.Exit(code=1)

    with patch("bake.cli.bakefile.lint.run_ruff_check", side_effect=mock_run_ruff_check):
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["--dry-run", CMD_LINT]
        )

    assert result.exit_code == 1
    assert "Linting failed" in result.err


@pytest.mark.parametrize("only_bakefile", [False, True])
def test_lint_ty_resolves_sibling_package(
    empty_project_folder: Path, run_cli: RunCli, only_bakefile: bool
) -> None:
    staging = empty_project_folder / "staging_pkg"
    staging.mkdir()
    (staging / "__init__.py").write_text('def greet() -> str:\n    return "hi"\n')
    bakefile_path = empty_project_folder / DEFAULT_FILE_NAME
    bakefile_path.write_text(
        bakefile_path.read_text() + "\nfrom staging_pkg import greet\n\nGREETING: str = greet()\n"
    )
    args = [CMD_LINT, "--no-ruff-format", "--no-ruff-check", *(["-b"] if only_bakefile else [])]

    result = run_cli(command=CMD_BAKEFILE, dir_path=empty_project_folder, args=args)

    assert result.exit_code == 0, result.err
