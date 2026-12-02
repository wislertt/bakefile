import shutil
from pathlib import Path

import pytest

from bake.ui.look import MARKS
from bake.utils.constants import CMD_BAKE, DEFAULT_FILE_NAME
from bake.utils.settings import bake_settings
from tests.conftest import RunCli

BAKEFILE = Path(__file__).parents[4] / "utils" / "bakefiles" / "run_summary.py"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copy(BAKEFILE, tmp_path / DEFAULT_FILE_NAME)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return tmp_path


def test_entries_print_last_in_the_order_added_after_one_blank_line(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["notes"])

    assert captured.exit_code == 0
    assert captured.out == ""
    assert captured.err == (
        "notes body\n"
        "\n"
        f"{MARKS.warn} 2 packages held back\n"
        f"{MARKS.ok} published\n"
        "docs at dist/\n"
        f"{MARKS.fail} lint  6 passed, 1 failed\n"
        "    ruff-check (exit 1)\n"
    )


def test_nothing_prints_when_no_entry_was_added(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["quiet"])

    assert captured.exit_code == 0
    assert captured.err == "quiet body\n"


def test_nested_commands_share_one_summary(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["outer"])

    assert captured.err == f"quiet body\n\nouter entry\n{MARKS.ok} inner entry\n"


def test_chained_commands_share_one_summary_printed_after_the_last(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["-c", "inner", "quiet", "outer"])

    assert captured.exit_code == 0
    assert captured.err.endswith(
        f"quiet body\n\n{MARKS.ok} inner entry\nouter entry\n{MARKS.ok} inner entry\n"
    )
    assert captured.err.count("inner entry") == 2


def test_a_second_invocation_starts_with_no_entries(project: Path, run_cli: RunCli) -> None:
    run_cli(command=CMD_BAKE, dir_path=project, args=["notes"])
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["inner"])

    assert captured.err == f"\n{MARKS.ok} inner entry\n"


def test_a_failing_command_still_prints_the_summary_and_keeps_its_exit_code(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["fail"])

    assert captured.exit_code == 3
    assert captured.err == f"\n{MARKS.fail} fail entry\n"


def test_a_failing_chain_prints_the_summary_of_the_commands_that_ran(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["-c", "inner", "fail", "notes"])

    assert captured.exit_code == 3
    assert captured.err.endswith(f"\n\n{MARKS.ok} inner entry\n{MARKS.fail} fail entry\n")


def test_an_error_entry_does_not_change_the_exit_code(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["notes"])

    assert f"{MARKS.fail} lint" in captured.err
    assert captured.exit_code == 0


def test_ctrl_c_still_prints_the_summary(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["interrupt"])

    assert captured.exit_code == 130
    assert captured.err.endswith("\ninterrupt entry\n")


def test_the_summary_comes_after_the_traceback_of_an_unhandled_exception(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["crash"])

    assert captured.exit_code == 1
    assert "RuntimeError" in captured.err
    assert "crash boom" in captured.err
    assert captured.err.endswith("\n\ncrash entry\n")
    assert captured.err.index("crash boom") < captured.err.rindex("crash entry")


def test_markup_flag_decides_whether_tags_are_read(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["raw"])

    assert captured.err == "\n[bold]kept[/bold] [as] typed\nstyled\n"


def test_github_actions_annotates_warning_and_error_with_the_first_line(
    project: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["notes"])

    assert captured.err == (
        "notes body\n"
        "\n"
        "::warning::2 packages held back\n"
        f"{MARKS.ok} published\n"
        "docs at dist/\n"
        "::error::lint  6 passed, 1 failed\n"
        "    ruff-check (exit 1)\n"
    )


def test_internal_variables_are_stripped_from_the_commands_bake_runs(
    project: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("_BAKE_CONCURRENCY_BUDGET", "4")
    monkeypatch.setenv("_BAKE_REINVOKED", "1")
    monkeypatch.setenv("_BAKE_NOT_YET_INVENTED", "1")
    monkeypatch.setenv("BAKE_A_SETTING", "1")

    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["child-env"])

    assert captured.exit_code == 0
    child, parent = captured.out.splitlines()
    assert child == "['BAKE_A_SETTING', '_BAKE_PASSED_ON']"
    assert parent == (
        "parent sees ['_BAKE_CONCURRENCY_BUDGET', '_BAKE_NOT_YET_INVENTED', '_BAKE_REINVOKED']"
    )
