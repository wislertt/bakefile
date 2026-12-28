import json
import os
import shutil
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

import pytest

from bake.ui.look import MARKS
from bake.utils.constants import CMD_BAKE, DEFAULT_FILE_NAME
from bake.utils.settings import (
    ENV__BAKE_CONCURRENCY_BUDGET,
    ENV__BAKE_REINVOKED,
    ENV__BAKE_RUN_SUMMARY_FILE,
    INTERNAL_ENV_PREFIX,
    bake_settings,
)
from tests.conftest import RunCli

# no bake reads it: the strip goes by prefix, so it covers a variable added later
NOT_YET_INVENTED = f"{INTERNAL_ENV_PREFIX}NOT_YET_INVENTED"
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
        f"{MARKS.start} docs at dist/\n"
        f"{MARKS.fail} lint  6 passed, 1 failed\n"
        "    ruff-check (exit 1)\n"
    )


def test_nothing_prints_when_no_entry_was_added(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["quiet"])

    assert captured.exit_code == 0
    assert captured.err == "quiet body\n"


def test_nested_commands_share_one_summary(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["outer"])

    assert captured.err == f"quiet body\n\n{MARKS.start} outer entry\n{MARKS.ok} inner entry\n"


def test_chained_commands_share_one_summary_printed_after_the_last(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["-c", "inner", "quiet", "outer"])

    assert captured.exit_code == 0
    assert captured.err.endswith(
        f"quiet body\n\n{MARKS.ok} inner entry\n{MARKS.start} outer entry\n{MARKS.ok} inner entry\n"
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
    assert captured.err.endswith(f"\n{MARKS.start} interrupt entry\n")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX pipes")
@pytest.mark.parametrize(("command", "code"), [("interrupt", 130), ("terminate", 143)])
def test_a_stopped_bake_does_not_wait_for_a_pipe_that_nobody_reads(
    command: str, code: int, project: Path
) -> None:
    reader, writer = os.pipe()
    os.set_blocking(writer, False)
    with suppress(BlockingIOError):
        while True:
            os.write(writer, b"x")
    os.set_blocking(writer, True)
    bake = [sys.executable, "-c", "from bake.cli.bake.main import main; main()"]
    with subprocess.Popen(
        [*bake, command], cwd=project, stdout=subprocess.DEVNULL, stderr=writer
    ) as program:
        os.close(writer)
        try:
            assert program.wait(timeout=30) == code
        finally:
            program.kill()
            os.close(reader)


def test_the_summary_comes_after_the_traceback_of_an_unhandled_exception(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["crash"])

    assert captured.exit_code == 1
    assert "RuntimeError" in captured.err
    assert "crash boom" in captured.err
    assert captured.err.endswith(f"\n\n{MARKS.start} crash entry\n")
    assert captured.err.index("crash boom") < captured.err.rindex("crash entry")


def test_markup_flag_decides_whether_tags_are_read(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["raw"])

    assert captured.err == (f"\n{MARKS.start} [bold]kept[/bold] [as] typed\n{MARKS.start} styled\n")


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
        f"{MARKS.start} docs at dist/\n"
        "::error::lint  6 passed, 1 failed\n"
        "    ruff-check (exit 1)\n"
    )


def test_a_tally_prints_as_an_entry_with_the_severity_of_its_steps(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["tallied"])

    assert captured.err == (
        "tallied body\n"
        "\n"
        f"{MARKS.warn} held [bold]back[/bold]\n"
        "  second line\n"
        f"{MARKS.fail} steps  1 passed, 1 failed, 1 skipped\n"
        f"{MARKS.start} after the tally\n"
    )


def test_a_process_given_a_summary_file_writes_its_entries_and_step_results_and_prints_no_summary(
    project: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    summary_file = tmp_path / "handover" / "run-summary.json"
    summary_file.parent.mkdir()
    monkeypatch.setenv(ENV__BAKE_RUN_SUMMARY_FILE, str(summary_file))

    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["tallied"])

    assert captured.exit_code == 0
    assert captured.err == "tallied body\n"
    assert json.loads(summary_file.read_text()) == {
        "entries": [
            {
                "severity": "warning",
                "message": "held [bold]back[/bold]\nsecond line",
                "markup": False,
                "under": None,
                "output": [],
            },
            {
                "severity": "info",
                "message": "after the tally",
                "markup": True,
                "under": None,
                "output": [],
            },
        ],
        "step_results": [
            {
                "passed": ["a"],
                "warned": [],
                "failed": [["b", 2]],
                "skipped": ["c"],
                "seconds": 1.5,
                "interrupted": False,
                "not_run": [],
                "failed_output": {},
            }
        ],
    }


@pytest.mark.parametrize("command", ["fail", "interrupt", "crash"])
def test_a_process_given_a_summary_file_writes_it_however_the_command_ends(
    command: str, project: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    summary_file = tmp_path / "run-summary.json"
    monkeypatch.setenv(ENV__BAKE_RUN_SUMMARY_FILE, str(summary_file))

    captured = run_cli(command=CMD_BAKE, dir_path=project, args=[command])

    assert not captured.err.endswith(f"{command} entry\n")
    [entry] = json.loads(summary_file.read_text())["entries"]
    assert entry["message"] == f"{command} entry"


def test_a_process_given_no_entries_still_writes_the_summary_file(
    project: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    summary_file = tmp_path / "run-summary.json"
    monkeypatch.setenv(ENV__BAKE_RUN_SUMMARY_FILE, str(summary_file))

    run_cli(command=CMD_BAKE, dir_path=project, args=["quiet"])

    assert json.loads(summary_file.read_text()) == {"entries": [], "step_results": []}


def test_internal_variables_are_stripped_from_the_commands_bake_runs(
    project: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV__BAKE_CONCURRENCY_BUDGET, "4")
    monkeypatch.setenv(ENV__BAKE_REINVOKED, "1")
    monkeypatch.setenv(ENV__BAKE_RUN_SUMMARY_FILE, str(project / "run-summary.json"))
    monkeypatch.setenv(NOT_YET_INVENTED, "1")
    monkeypatch.setenv("BAKE_A_SETTING", "1")

    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["child-env"])

    assert captured.exit_code == 0
    child, parent = captured.out.splitlines()
    assert child == f"['BAKE_A_SETTING', '{INTERNAL_ENV_PREFIX}PASSED_ON']"
    internal = [
        ENV__BAKE_CONCURRENCY_BUDGET,
        NOT_YET_INVENTED,
        ENV__BAKE_REINVOKED,
        ENV__BAKE_RUN_SUMMARY_FILE,
    ]
    assert parent == f"parent sees {internal}"
