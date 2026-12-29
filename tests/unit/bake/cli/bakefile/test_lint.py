import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from bake.manage.tool_pins import TOOL_PINS
from bake.ui.look import MARKS
from bake.utils.constants import CMD_BAKEFILE, CMD_LINT, DEFAULT_FILE_NAME
from tests.conftest import RunCli
from tests.utils.found_python import FOUND_PYTHON, finds_python_of

RUFF_FORMAT = f"ruff@{TOOL_PINS['ruff']} format"
RUFF_CHECK = f"ruff@{TOOL_PINS['ruff']} check"
TY_CHECK = f"ty@{TOOL_PINS['ty']} check"


@pytest.fixture
def folder_with_python(
    empty_project_folder_no_inline: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    finds = finds_python_of(empty_project_folder_no_inline / DEFAULT_FILE_NAME)
    monkeypatch.setattr("bake.cli.bakefile.lint.find_python_path", finds)
    return empty_project_folder_no_inline


def test_lint_default_runs_all_linters(folder_with_python: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE, dir_path=folder_with_python, args=["--dry-run", CMD_LINT]
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK in result.err
    assert f"--python {FOUND_PYTHON} " in result.err.replace("'", "")


def test_lint_only_bakefile(folder_with_python: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE, dir_path=folder_with_python, args=["--dry-run", CMD_LINT, "-b"]
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK in result.err


@pytest.mark.slow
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


@pytest.mark.slow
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


@pytest.mark.slow
def test_lint_no_ty(empty_project_folder: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["--dry-run", CMD_LINT, "--no-ty"]
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK not in result.err


def test_lint_combined_flags(folder_with_python: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE,
        dir_path=folder_with_python,
        args=["--dry-run", CMD_LINT, "-b", "--no-ty"],
    )
    assert result.exit_code == 0
    assert RUFF_FORMAT in result.err
    assert RUFF_CHECK in result.err
    assert TY_CHECK not in result.err


def test_lint_all_linters_disabled(folder_with_python: Path, run_cli: RunCli) -> None:
    result = run_cli(
        command=CMD_BAKEFILE,
        dir_path=folder_with_python,
        args=["--dry-run", CMD_LINT, "--no-ruff-format", "--no-ruff-check", "--no-ty"],
    )

    assert result.exit_code == 0
    assert f"{MARKS.skip} All linters disabled. Nothing to run." in result.err


def test_lint_no_bakefile(tmp_path: Path, run_cli: RunCli) -> None:
    result = run_cli(command=CMD_BAKEFILE, dir_path=tmp_path, args=[CMD_LINT])

    assert result.exit_code == 1
    assert "Bakefile not found" in result.err


@pytest.mark.parametrize("linter", ["run_ruff_format", "run_ruff_check", "run_ty_check"])
def test_lint_runs_every_linter_and_exits_with_the_code_of_the_one_that_failed(
    linter: str, folder_with_python: Path, run_cli: RunCli
) -> None:
    failed = subprocess.CompletedProcess(args="", returncode=3, stdout="", stderr="")

    with patch(f"bake.cli.bakefile.lint.{linter}", return_value=failed):
        result = run_cli(
            command=CMD_BAKEFILE, dir_path=folder_with_python, args=["--dry-run", CMD_LINT]
        )

    assert result.exit_code == 3
    assert "Linting failed" in result.err
    commands = {
        "run_ruff_format": RUFF_FORMAT,
        "run_ruff_check": RUFF_CHECK,
        "run_ty_check": TY_CHECK,
    }
    others = [command for name, command in commands.items() if name != linter]
    assert all(command in result.err for command in others)


@pytest.mark.parametrize("only_bakefile", [False, True])
@pytest.mark.slow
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


FORMATTERS_ONLY = [CMD_LINT, "-b", "--no-ty"]


def _append(folder: Path, text: str) -> Path:
    bakefile_path = folder / DEFAULT_FILE_NAME
    content = bakefile_path.read_text(encoding="utf-8") + text
    bakefile_path.write_text(content, encoding="utf-8")
    return bakefile_path


@pytest.mark.parametrize(
    ("text", "fixed"),
    [
        pytest.param("\nX = [ 1,2 ]\n", "\nX = [1, 2]\n", id="ruff-format"),
        pytest.param('\nX = str("a")\n', '\nX = "a"\n', id="ruff-check"),
    ],
)
def test_lint_fails_when_ruff_fixes_the_file_and_the_next_run_passes(
    text: str, fixed: str, folder_with_python: Path, run_cli: RunCli
) -> None:
    bakefile_path = _append(folder_with_python, text)

    first = run_cli(command=CMD_BAKEFILE, dir_path=folder_with_python, args=FORMATTERS_ONLY)

    assert first.exit_code == 1, first.err
    assert "run `bakefile lint` again" in first.err
    assert bakefile_path.read_text(encoding="utf-8").endswith(fixed)

    second = run_cli(command=CMD_BAKEFILE, dir_path=folder_with_python, args=FORMATTERS_ONLY)

    assert second.exit_code == 0, second.err


def test_lint_keeps_failing_on_what_ruff_cannot_fix(
    folder_with_python: Path, run_cli: RunCli
) -> None:
    _append(folder_with_python, "\nX = undefined_name\n")

    for _ in range(2):
        result = run_cli(command=CMD_BAKEFILE, dir_path=folder_with_python, args=FORMATTERS_ONLY)

        assert result.exit_code == 1
        assert "Linting failed" in result.err
