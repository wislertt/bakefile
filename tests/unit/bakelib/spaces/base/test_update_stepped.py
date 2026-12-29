import io
import re
import shlex
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import typer

from bake import Context, console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run.step import widen_step
from bake.ui.summary import SummaryEntry
from bake.utils._sigterm import sigterm_interrupts
from bake.utils.settings import (
    ENV__BAKE_CONCURRENCY_BUDGET,
    ENV__BAKE_ROW_WIDTH,
    ENV__BAKE_RUN_SUMMARY_FILE,
    PlatformType,
    bake_settings,
)
from bakelib import (
    BaseSpace,
    BunSpace,
    FnoxSpace,
    GitHubActionsSpace,
    NpmSpace,
    PreCommitSpace,
    PythonSpace,
    RustSpace,
    SubmodulesSpace,
    UpdateStep,
    UpdateSteps,
)
from bakelib.utils._mise import NODE, _strip_mise_options
from tests.utils.misc import write_pyproject
from tests.utils.post_update import PostUpdateProcess
from tests.utils.stepped import (
    BOTH_ORDERS,
    ConfiguredDvcSpace,
    ManagedPythonSpace,
    ManagedSpace,
    PlatformSpace,
    SteppedSpace,
    commands_ran,
    echo,
    failing,
    invoke,
    is_machine_lock_held,
    mise_commands,
    padded_step_rows,
    plain_text,
    plan_table,
    standalone_bakefile,
    step_rows,
)


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    return tmp_path


def _post_update(ctx: Context) -> str:
    return f"bake --chdir {shlex.quote(str(ctx.obj.start_dir))} post-update"


def _handovers(err: str, ctx: Context) -> list[str]:
    start = f"{MARKS.cmd} {_post_update(ctx)}"
    return [line.split(start)[1].strip() for line in strip_ansi(err).splitlines() if start in line]


def _update_ran(
    capsys: pytest.CaptureFixture, ctx: Context, space: BaseSpace | None = None, **kwargs: Any
) -> list[str]:
    with ctx, patch.object(bake_settings, "platform", "macos"):
        (space or SteppedSpace()).update(**kwargs)
    return commands_ran(capsys.readouterr().err)


def _steps(**fields: Any) -> dict[str, Any]:
    result = {
        "passed": [],
        "warned": [],
        "failed": [],
        "skipped": [],
        "seconds": 0.5,
        "interrupted": False,
    }
    return {"entries": [], "step_results": [result | fields]}


ALL_IN_ORDER = ["pre", "platform-a", "tools-anchor", "tools-a", "project-a", "project-b"]
WITHOUT_PLATFORM = [name for name in ALL_IN_ORDER if name != "platform-a"]


def test_update_prints_a_row_per_step_in_stage_order_and_adds_a_passing_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        SteppedSpace().update()

    err = capsys.readouterr().err
    assert commands_ran(err) == WITHOUT_PLATFORM
    assert step_rows(err) == [f"✓ {name}" for name in WITHOUT_PLATFORM]
    assert "Upgrading" not in err
    assert "post-update" not in err
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert plain_text(entry).startswith("update  5 passed, 1 not run  ")


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"slow": 1}, ALL_IN_ORDER),
        ({"fast": 1}, ["pre", "project-a", "project-b"]),
        pytest.param(
            {"fast": 2}, ["pre", "project-a", "project-b"], id="fast=2 stops at the lowest tier"
        ),
        ({"tier": ["platform"]}, ["platform-a"]),
        ({"tier": ["tools"]}, ["tools-anchor", "tools-a"]),
        ({"tier": ["tools", "platform"]}, ["platform-a", "tools-anchor", "tools-a"]),
        ({"no_tiers": True, "include": ["tools-*", "pre"]}, ["pre", "tools-anchor", "tools-a"]),
        (
            {"fast": 2, "include": ["tools-*"]},
            ["pre", "tools-anchor", "tools-a", "project-a", "project-b"],
        ),
        ({"exclude": ["*-a"]}, ["pre", "tools-anchor", "project-b"]),
    ],
    ids=lambda value: (
        " ".join(f"{k}={v}" for k, v in value.items()) if isinstance(value, dict) else ""
    ),
)
def test_update_selects_steps_by_tier_then_include_and_exclude(
    kwargs: dict[str, Any], expected: list[str], real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _update_ran(capsys, real_ctx, **kwargs) == expected


EXISTING_STEPS = "Existing steps: project-a, tools-a, platform-a, pre, project-b, tools-anchor."


@pytest.mark.parametrize("option", ["include", "exclude"])
def test_update_cli_ends_with_one_error_line_for_a_name_that_matches_no_step(
    option: str, real_ctx: Context
) -> None:
    result = invoke(SteppedSpace(), ["update", f"--{option}", "tols-a"], real_ctx)

    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert strip_ansi(result.output).splitlines() == [
        f"{MARKS.fail} --{option} 'tols-a' matches no step. "
        f"Did you mean 'tools-a'? {EXISTING_STEPS}"
    ]
    assert real_ctx.summary.entries == ()


def test_update_cli_ends_with_one_error_line_for_a_hook_that_names_no_step(
    real_ctx: Context,
) -> None:
    class Misspelt(SteppedSpace):
        def _get_update_steps(self, **options: object):
            return super()._get_update_steps(**options).remove("tols-a")

    result = invoke(Misspelt(), ["update"], real_ctx)

    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert strip_ansi(result.output).splitlines() == [
        f"{MARKS.fail} No step named 'tols-a'. Did you mean 'tools-a'? {EXISTING_STEPS}"
    ]


class FailingSpace(SteppedSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return super()._get_update_steps(**options).replace("tools-a", run=failing(3))


def test_update_stops_at_the_first_failure_and_counts_the_rest_as_skipped(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with (
        real_ctx,
        patch.object(bake_settings, "platform", "macos"),
        pytest.raises(typer.Exit) as exc_info,
    ):
        FailingSpace().update()

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert commands_ran(err) == ["pre", "tools-anchor"]
    assert step_rows(err)[-1] == "✗ tools-a       exit 3"
    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("update  2 passed, 1 failed, 2 skipped, 1 not run  ")
    assert rest == ["  ✗ tools-a (exit 3)"]


def test_update_no_fail_fast_keeps_going(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    with (
        real_ctx,
        patch.object(bake_settings, "platform", "macos"),
        pytest.raises(typer.Exit) as exc_info,
    ):
        FailingSpace().update(fail_fast=False)

    assert exc_info.value.exit_code == 1
    assert commands_ran(capsys.readouterr().err) == [
        "pre",
        "tools-anchor",
        "project-a",
        "project-b",
    ]
    [entry] = real_ctx.summary.entries
    assert plain_text(entry).splitlines()[0].startswith("update  4 passed, 1 failed, 1 not run  ")


class HandoverSpace(SteppedSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return (
            super()
            ._get_update_steps(**options)
            .add(
                {
                    "post-a": UpdateStep(echo(self, "post-a"), at="post"),
                    "post-tools": UpdateStep(echo(self, "post-tools"), tier="tools", at="post"),
                }
            )
        )


def test_update_plan_prints_every_step_of_both_processes_in_run_order_and_runs_nothing(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        HandoverSpace().update(plan=True, exclude=["project-b"])

    captured = capsys.readouterr()
    assert [line.split() for line in captured.out.splitlines()] == [
        ["TIERS", "●", "project", "●", "tools", "○", "platform"],
        [],
        ["PHASE", "STEP", "TIER", "WAITS", "FOR", "SELECTED"],
        ["pre", "pre", "project", "-", "yes"],
        ["platform", "platform-a", "platform", "-", "no"],
        ["tools", "tools-anchor", "tools", "-", "yes"],
        ["tools-a", "tools", "tools-anchor", "yes"],
        ["project", "project-a", "project", "-", "yes"],
        ["project-b", "project", "-", "no"],
        ["post", "post-a", "project", "-", "yes"],
        ["post-tools", "tools", "-", "yes"],
    ]
    assert captured.err == ""
    assert real_ctx.summary.entries == ()


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], {"project", "tools"}),
        (["-s"], {"project", "tools", "platform"}),
        (["-f"], {"project"}),
    ],
    ids=["default", "-s", "-f"],
)
def test_update_leaves_out_the_platform_tier_and_f_the_tools_tier_too(
    args: list[str], expected: set[str], real_ctx: Context
) -> None:
    result = invoke(PythonSpace(), ["update", *args, "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    selected = {row["TIER"] for row in plan_table(result.output) if row["SELECTED"] == "yes"}
    assert selected == expected


def test_update_dry_run_prints_the_steps_and_adds_no_tally(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _update_ran(capsys, mock_ctx) == WITHOUT_PLATFORM
    assert mock_ctx.summary.entries == ()


def test_update_runs_the_steps_below_post_then_starts_post_update(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        HandoverSpace().update()

    err = capsys.readouterr().err
    assert commands_ran(err) == WITHOUT_PLATFORM
    assert _handovers(err, mock_ctx) == [""]
    assert strip_ansi(err).index("echo project-b") < strip_ansi(err).index("post-update")
    assert mock_ctx.summary.entries == ()


@pytest.mark.parametrize(
    ("kwargs", "passed_on"),
    [
        ({"fast": 1}, "-f"),
        ({"fast": 2}, "-ff"),
        ({"fast": 2, "slow": 1}, "-ff -s"),
        ({"tier": ["project"]}, "--tier project"),
        ({"tier": ["project", "tools"]}, "--tier project --tier tools"),
        ({"all_tiers": True}, "--all-tiers"),
        ({"no_tiers": True, "include": ["post-*"]}, "--no-tiers --include 'post-*'"),
        ({"fail_fast": False}, "--no-fail-fast"),
        ({"concurrency": 3}, "--concurrency 3"),
        ({"verbose": True}, "-v"),
        (
            {"include": ["post-*", "pre"], "exclude": ["post-tools"]},
            "--include 'post-*' --include pre --exclude post-tools",
        ),
        (
            {"fast": 1, "exclude": ["tools-a"], "fail_fast": False},
            "-f --exclude tools-a --no-fail-fast",
        ),
    ],
    ids=lambda value: (
        " ".join(f"{k}={v}" for k, v in value.items()) if isinstance(value, dict) else ""
    ),
)
def test_update_passes_its_flags_on_to_post_update(
    kwargs: dict[str, Any], passed_on: str, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        HandoverSpace().update(**kwargs)

    assert _handovers(capsys.readouterr().err, mock_ctx) == [passed_on]


@pytest.mark.parametrize(
    ("changes", "passed_on"),
    [
        ({"bake_log_verbosity": 1}, "-v"),
        ({"bake_log_verbosity": 3}, "-vvv"),
        ({"bake_log": "info,bakelib=debug"}, "--bake-log info,bakelib=debug"),
        ({"bake_log_pretty": False}, "--no-log-pretty"),
    ],
    ids=["-v", "-vvv", "--bake-log", "--no-log-pretty"],
)
def test_update_passes_the_global_output_options_on_to_post_update(
    changes: dict[str, Any], passed_on: str, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    for name, value in changes.items():
        setattr(mock_ctx.obj, name, value)
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        HandoverSpace().update()

    start = f"{MARKS.cmd} bake --chdir {shlex.quote(str(mock_ctx.obj.start_dir))} "
    [line] = [line for line in strip_ansi(capsys.readouterr().err).splitlines() if start in line]
    assert line.split(start)[1] == f"{passed_on} post-update"


@pytest.mark.parametrize("budget", ["3", None])
def test_update_passes_the_concurrency_budget_it_was_given_on_to_post_update(
    budget: str | None, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    if budget is None:
        monkeypatch.delenv(ENV__BAKE_CONCURRENCY_BUDGET, raising=False)
    else:
        monkeypatch.setenv(ENV__BAKE_CONCURRENCY_BUDGET, budget)
    child = PostUpdateProcess(_steps(passed=["post-a", "post-tools"]))

    with real_ctx, patch.object(real_ctx, "run", side_effect=child.run):
        HandoverSpace().update()

    [kwargs] = child.started
    assert kwargs["env"].get(ENV__BAKE_CONCURRENCY_BUDGET) == budget


@pytest.mark.parametrize(
    "kwargs",
    [{"tier": ["platform"]}, {"exclude": ["post-*"]}, {"no_tiers": True, "include": ["pre"]}],
    ids=lambda value: " ".join(f"{k}={v}" for k, v in value.items()),
)
def test_update_starts_no_second_process_when_no_selected_step_sits_at_post(
    kwargs: dict[str, Any], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        HandoverSpace().update(**kwargs)

    assert "post-update" not in capsys.readouterr().err


@pytest.mark.parametrize("coloured", [True, False], ids=["colour", "plain"])
def test_post_update_gets_the_terminal_and_is_told_to_force_colour_only_where_update_has_it(
    coloured: bool, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    err = console.Console(file=io.StringIO(), force_terminal=coloured, force_interactive=False)
    monkeypatch.setattr(console, "err", err)
    child = PostUpdateProcess(_steps(passed=["post-a", "post-tools"]))

    # every command is recorded, none starts: the steps of HandoverSpace only echo
    with real_ctx, patch.object(real_ctx, "run", side_effect=child.run):
        HandoverSpace().update(concurrency=1)

    [kwargs] = child.started
    assert kwargs["interactive"] is True
    # no row of its own: the two processes read as one command
    assert kwargs["echo"] is False
    removed = {name for name, value in kwargs["env"].items() if value is None}
    assert removed == (set() if coloured else {"FORCE_COLOR", "CLICOLOR_FORCE"})


def test_update_names_a_summary_file_for_post_update_in_its_environment(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ENV__BAKE_RUN_SUMMARY_FILE, raising=False)
    seen: list[bool] = []
    child = PostUpdateProcess(_steps(passed=["post-a", "post-tools"]))

    def run(cmd: str, **kwargs: Any) -> subprocess.CompletedProcess[None] | None:
        if "post-update" in cmd:
            seen.append(Path(kwargs["env"][ENV__BAKE_RUN_SUMMARY_FILE]).parent.is_dir())
        return child.run(cmd, **kwargs)

    with real_ctx, patch.object(real_ctx, "run", side_effect=run):
        HandoverSpace().update()

    assert seen == [True]
    [kwargs] = child.started
    assert not Path(kwargs["env"][ENV__BAKE_RUN_SUMMARY_FILE]).parent.exists()


class RemarkingSpace(HandoverSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return (
            super()
            ._get_update_steps(**options)
            .replace("pre", run=lambda: self.ctx.summary.info("remark of update"))
        )


def test_update_merges_the_steps_of_post_update_into_one_tally_after_both_sets_of_entries(
    real_ctx: Context,
) -> None:
    written = _steps(passed=["post-a", "post-tools"])
    written["entries"] = [
        {"severity": "warning", "message": "[held] back\nby post-update", "markup": False},
        {"severity": "success", "message": "[bold]refreshed[/bold]", "markup": True},
    ]
    child = PostUpdateProcess(written)

    with real_ctx, patch.object(real_ctx, "run", side_effect=child.run):
        RemarkingSpace().update()

    remark, held, refreshed, tally = real_ctx.summary.entries
    assert remark == SummaryEntry("info", "remark of update")
    assert held == SummaryEntry("warning", "[held] back\nby post-update", markup=False)
    assert refreshed == SummaryEntry("success", "[bold]refreshed[/bold]")
    assert tally.severity == "success"
    assert plain_text(tally).startswith("update  7 passed, 1 not run  ")


def test_a_step_failed_in_post_update_fails_the_one_tally(real_ctx: Context) -> None:
    child = PostUpdateProcess(_steps(failed=[["post-a", 2]], skipped=["post-tools"]), returncode=1)

    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=child.run),
        pytest.raises(typer.Exit) as exc_info,
    ):
        HandoverSpace().update()

    assert exc_info.value.exit_code == 1
    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("update  5 passed, 1 failed, 1 skipped, 1 not run  ")
    assert rest == ["  ✗ post-a (exit 2)"]


@pytest.mark.parametrize("written", [None, "", '{"entries": ['], ids=["none", "empty", "cut"])
def test_a_post_update_that_dies_without_writing_leaves_the_tally_of_update_and_an_error_entry(
    written: str | None, real_ctx: Context
) -> None:
    child = PostUpdateProcess(written, returncode=137, died=written is None)

    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=child.run),
        pytest.raises(typer.Exit) as exc_info,
    ):
        HandoverSpace().update()

    assert exc_info.value.exit_code == 1
    died, tally = real_ctx.summary.entries
    assert died == SummaryEntry(
        "error",
        f"post-update ended without reporting its steps (exit 137): {_post_update(real_ctx)}",
        markup=False,
    )
    assert plain_text(tally).startswith("update  5 passed, 1 not run  ")


def test_update_merges_the_steps_post_update_left_out_by_tier_into_the_not_run_count(
    real_ctx: Context,
) -> None:
    child = PostUpdateProcess(_steps(passed=["post-tools"], not_run=["post-a"]))

    with real_ctx, patch.object(real_ctx, "run", side_effect=child.run):
        HandoverSpace().update(tier=["tools"])

    assert len(child.started) == 1
    [tally] = real_ctx.summary.entries
    # pre, platform-a, project-a and project-b here, post-a in post-update
    assert plain_text(tally).startswith("update  3 passed, 5 not run  ")


def test_update_counts_the_steps_at_post_left_out_by_tier_when_post_update_never_starts(
    real_ctx: Context,
) -> None:
    child = PostUpdateProcess(died=True)

    with real_ctx, patch.object(real_ctx, "run", side_effect=child.run):
        HandoverSpace().update(tier=["platform"])

    assert child.started == []
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("update  1 passed, 7 not run  ")


def test_a_fail_fast_stop_counts_the_steps_at_post_left_out_by_tier_as_not_run(
    real_ctx: Context,
) -> None:
    class FailsInProject(HandoverSpace):
        def _get_update_steps(self, **options: object) -> UpdateSteps:
            return super()._get_update_steps(**options).replace("project-a", run=failing(3))

    child = PostUpdateProcess(died=True)

    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=child.run),
        pytest.raises(typer.Exit),
    ):
        FailsInProject().update(tier=["project"])

    assert child.started == []
    [tally] = real_ctx.summary.entries
    assert (
        plain_text(tally)
        .splitlines()[0]
        .startswith("update  1 passed, 1 failed, 2 skipped, 4 not run  ")
    )


def test_a_post_update_that_fails_outside_its_steps_adds_an_error_entry(
    real_ctx: Context,
) -> None:
    child = PostUpdateProcess(_steps(passed=["post-a", "post-tools"]), returncode=1)

    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=child.run),
        pytest.raises(typer.Exit) as exc_info,
    ):
        HandoverSpace().update()

    assert exc_info.value.exit_code == 1
    failed, tally = real_ctx.summary.entries
    assert failed == SummaryEntry(
        "error", f"post-update failed (exit 1): {_post_update(real_ctx)}", markup=False
    )
    assert plain_text(tally).startswith("update  7 passed, 1 not run  ")


def test_an_interrupted_post_update_ends_the_one_tally_as_interrupted(real_ctx: Context) -> None:
    child = PostUpdateProcess(
        _steps(failed=[["post-a", 130]], skipped=["post-tools"], interrupted=True)
    )

    def run(cmd: str, **kwargs: Any) -> None:
        child.run(cmd, **kwargs)
        if "post-update" in cmd:
            raise KeyboardInterrupt

    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=run),
        pytest.raises(KeyboardInterrupt),
    ):
        HandoverSpace().update()

    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first = plain_text(entry).splitlines()[0]
    assert first.startswith("update  5 passed, 1 failed, 1 skipped, 1 not run  ")
    assert first.endswith(" (interrupted)")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_a_post_update_ended_by_sigterm_names_the_exit_code_of_bake(real_ctx: Context) -> None:
    def run(cmd: str, **_: Any) -> None:
        if "post-update" in cmd:
            signal.raise_signal(signal.SIGTERM)

    with (
        pytest.raises(SystemExit) as exc_info,
        sigterm_interrupts(),
        real_ctx,
        patch.object(real_ctx, "run", side_effect=run),
    ):
        HandoverSpace().update()

    assert exc_info.value.code == 143
    unreported = real_ctx.summary.entries[0]
    assert "without reporting its steps (exit 143)" in unreported.message


class FailingHandoverSpace(HandoverSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return super()._get_update_steps(**options).replace("tools-a", run=failing(3))


def test_update_does_not_start_post_update_after_a_fail_fast_stop(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, pytest.raises(typer.Exit) as exc_info:
        FailingHandoverSpace().update()

    assert exc_info.value.exit_code == 1
    assert "post-update" not in capsys.readouterr().err


def test_a_fail_fast_stop_counts_the_steps_of_post_update_as_skipped(real_ctx: Context) -> None:
    child = PostUpdateProcess(died=True)

    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=child.run),
        pytest.raises(typer.Exit),
    ):
        FailingHandoverSpace().update()

    assert child.started == []
    [entry] = real_ctx.summary.entries
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("update  2 passed, 1 failed, 4 skipped, 1 not run  ")
    assert rest == ["  ✗ tools-a (exit 3)"]


def test_update_no_fail_fast_merges_its_failure_with_the_steps_of_post_update(
    real_ctx: Context,
) -> None:
    child = PostUpdateProcess(_steps(passed=["post-a", "post-tools"]))

    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=child.run),
        pytest.raises(typer.Exit) as exc_info,
    ):
        FailingHandoverSpace().update(fail_fast=False)

    assert exc_info.value.exit_code == 1
    [entry] = real_ctx.summary.entries
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("update  6 passed, 1 failed, 1 not run  ")
    assert rest == ["  ✗ tools-a (exit 3)"]


def test_update_no_fail_fast_still_starts_post_update_and_exits_1(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, pytest.raises(typer.Exit) as exc_info:
        FailingHandoverSpace().update(fail_fast=False)

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert commands_ran(err)[-1] == "project-b"
    assert _handovers(err, mock_ctx) == ["--no-fail-fast"]


def test_post_update_runs_only_the_steps_at_post_and_adds_its_own_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        HandoverSpace().post_update()

    err = capsys.readouterr().err
    assert commands_ran(err) == ["post-a", "post-tools"]
    assert step_rows(err) == ["✓ post-a", "✓ post-tools"]
    assert "post-update" not in err
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert plain_text(entry).startswith("post-update  2 passed  ")


class AfterPostSpace(HandoverSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return (
            super()
            ._get_update_steps(**options)
            .add_phase("after-post", after="post")
            .add({"after-post-a": UpdateStep(echo(self, "after-post-a"), at="after-post")})
        )


def test_update_hands_a_step_at_a_phase_after_post_over_to_post_update(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        AfterPostSpace().update()

    err = capsys.readouterr().err
    assert commands_ran(err) == WITHOUT_PLATFORM
    assert _handovers(err, mock_ctx) == [""]


def test_post_update_runs_the_steps_at_a_phase_after_post_too(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        AfterPostSpace().post_update()

    assert commands_ran(capsys.readouterr().err) == ["post-a", "post-tools", "after-post-a"]


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"fast": 2}, ["post-a"]),
        ({"tier": ["tools"]}, ["post-tools"]),
        ({"no_tiers": True, "include": ["post-t*"]}, ["post-tools"]),
        ({"exclude": ["post-a", "pre"]}, ["post-tools"]),
    ],
    ids=lambda value: (
        " ".join(f"{k}={v}" for k, v in value.items()) if isinstance(value, dict) else ""
    ),
)
def test_post_update_selects_its_steps_by_the_flags_passed_on(
    kwargs: dict[str, Any], expected: list[str], real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        HandoverSpace().post_update(**kwargs)

    assert commands_ran(capsys.readouterr().err) == expected


def test_post_update_exits_1_for_a_failed_step_and_skips_the_rest(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class FailsAfterUpgrade(HandoverSpace):
        def _get_update_steps(self, **options: object) -> UpdateSteps:
            return super()._get_update_steps(**options).replace("post-a", run=failing(2))

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        FailsAfterUpgrade().post_update()

    assert exc_info.value.exit_code == 1
    assert commands_ran(capsys.readouterr().err) == []
    [entry] = real_ctx.summary.entries
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("post-update  0 passed, 1 failed, 1 skipped  ")
    assert rest == ["  ✗ post-a (exit 2)"]


def test_update_cli_takes_the_selection_flags(real_ctx: Context) -> None:
    with patch.object(bake_settings, "platform", "macos"):
        result = invoke(
            SteppedSpace(),
            [
                "update",
                "-n",
                "--include",
                "tools-*",
                "--include",
                "project-*",
                "--exclude",
                "project-b",
                "-c",
                "1",
                "--no-fail-fast",
            ],
            real_ctx,
        )

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["tools-anchor", "tools-a", "project-a"]


def test_update_cli_tier_and_plan(real_ctx: Context) -> None:
    result = invoke(HandoverSpace(), ["update", "--tier", "tools", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    selected = {row["STEP"] for row in plan_table(result.output) if row["SELECTED"] == "yes"}
    assert selected == {"tools-anchor", "tools-a", "post-tools"}


def test_update_cli_rejects_an_unknown_tier(real_ctx: Context) -> None:
    result = invoke(SteppedSpace(), ["update", "--tier", "fast"], real_ctx)

    assert result.exit_code == 2


def test_post_update_cli_takes_the_flags_update_passes_on(real_ctx: Context) -> None:
    result = invoke(
        HandoverSpace(),
        ["post-update", "-f", "--include", "post-*", "--exclude", "post-a", "--no-fail-fast"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["post-tools"]


def test_update_cli_takes_verbose(real_ctx: Context) -> None:
    result = invoke(HandoverSpace(), ["update", "-v", "--tier", "tools", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output


def test_post_update_cli_takes_verbose(real_ctx: Context) -> None:
    result = invoke(HandoverSpace(), ["post-update", "-v", "-ff"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["post-a"]


def test_update_cli_s_adds_back_a_tier_that_f_dropped(real_ctx: Context) -> None:
    with patch.object(bake_settings, "platform", "macos"):
        result = invoke(SteppedSpace(), ["update", "-f", "-s"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == [
        "pre",
        "tools-anchor",
        "tools-a",
        "project-a",
        "project-b",
    ]


class ProjectDefaultSpace(HandoverSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return super()._get_update_steps(**options).set_default_tier("project")


def test_update_cli_all_tiers_runs_every_tier_in_both_processes(real_ctx: Context) -> None:
    result = invoke(ProjectDefaultSpace(), ["update", "-a", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert all(row["SELECTED"] == "yes" for row in plan_table(result.output))


def test_post_update_cli_takes_all_tiers(real_ctx: Context) -> None:
    result = invoke(ProjectDefaultSpace(), ["post-update", "-a"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["post-a", "post-tools"]


def test_post_update_cli_takes_s(real_ctx: Context) -> None:
    result = invoke(HandoverSpace(), ["post-update", "-f", "-s"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["post-a", "post-tools"]


class ChildSpace(HandoverSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        steps = super()._get_update_steps(**options)
        steps.add(
            {
                "after-anchor": UpdateStep(
                    echo(self, "after-anchor"), tier="tools", at="tools", after="tools-anchor"
                ),
                "appended": UpdateStep(echo(self, "appended"), at="project"),
                "between": UpdateStep(echo(self, "between"), at="project", after="project-a"),
            }
        )
        steps.extend("project-b", after="between")
        steps.replace("project-b", run=echo(self, "own-project-b"))
        steps.replace("platform-a", tier="project")
        steps.replace("post-a", at="project")
        steps.remove("pre", "post-tools")
        return steps


def test_a_child_adds_replaces_removes_and_places_update_steps_by_phase(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        ChildSpace().update()

    err = capsys.readouterr().err
    assert commands_ran(err) == [
        "platform-a",
        "tools-anchor",
        "tools-a",
        "after-anchor",
        "project-a",
        "between",
        "own-project-b",
        "post-a",
        "appended",
    ]
    assert "post-update" not in err


@BOTH_ORDERS
def test_a_sibling_space_places_update_steps_by_phase_whatever_the_base_order(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        space().update()

    err = strip_ansi(capsys.readouterr().err)
    order = [
        "echo before-any-upgrade",
        "mise upgrade",
        "uv python upgrade",
        "uv tool upgrade --all",
        "echo after-mise-upgrade",
        "uv lock --upgrade",
        "uv sync --all-extras --all-groups",
        "post-update",
    ]
    assert [err.index(text) for text in order] == sorted(err.index(text) for text in order)
    assert err.index("echo project") < err.index("post-update")
    assert "echo after-upgrade" not in err


@BOTH_ORDERS
def test_a_sibling_space_step_at_post_runs_in_post_update(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        space().post_update()

    err = strip_ansi(capsys.readouterr().err)
    assert "echo after-upgrade" in err
    assert "echo before-any-upgrade" not in err
    assert "pre-commit autoupdate" not in err


def test_update_locks_managed_content_before_any_upgrade_and_refreshes_it_in_post_update(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        ManagedPythonSpace().update(plan=True)

    names = [row["STEP"] for row in plan_table(capsys.readouterr().out)]
    assert names[0] == "managed-content-lock"
    assert names[-3:] == ["apply-migrations", "managed-content-refresh", "release-age"]

    with mock_ctx:
        ManagedPythonSpace().post_update()

    err = strip_ansi(capsys.readouterr().err)
    assert re.search(r"oxfmt\.config\.ts +would write", err)
    assert "pre-commit autoupdate" not in err
    assert [path.name for path in project.iterdir()] == ["pyproject.toml"]


@pytest.mark.parametrize("standalone", [True, False])
def test_the_pep723_bakefile_step_is_planned_only_for_a_bakefile_with_pep723_metadata(
    standalone: bool, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, standalone_bakefile(mock_ctx, standalone):
        BaseSpace().update(fast=2)
        BaseSpace().update(plan=True)

    captured = capsys.readouterr()
    err = strip_ansi(captured.err)
    assert ("bakefile lock --upgrade" in err) is standalone
    assert ("bakefile sync" in err) is standalone
    assert ("pep723-bakefile-upgrade" in captured.out) is standalone


def test_update_runs_the_platform_then_the_tools_then_the_project_steps(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        BaseSpace().update(slow=1)

    err = strip_ansi(capsys.readouterr().err)
    order = [
        "brew update",
        "brew cleanup",
        "mise upgrade",
        "uv python upgrade",
        "uv tool upgrade --all",
        "post-update",
    ]
    assert [err.index(text) for text in order] == sorted(err.index(text) for text in order)
    assert "brew install mise" not in err


def test_update_f_leaves_the_rust_toolchain_alone(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        RustSpace().update(fast=1)

    err = strip_ansi(capsys.readouterr().err)
    assert "cargo update" in err
    assert "rustup update" not in err


def test_update_updates_the_rust_toolchain_before_the_uv_tools_batch(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        RustSpace().update()

    err = strip_ansi(capsys.readouterr().err)
    assert (
        err.index("mise upgrade")
        < err.index("rustup update")
        < err.index("uv python upgrade")
        < err.index("cargo update")
    )


def test_an_unsupported_platform_runs_the_platform_phase_dry_inside_open_and_close_rows(
    platform_space: PlatformSpace, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        platform_space.update(slow=1)

    # by phase, not by tier: at-platform is a project-tier step
    assert platform_space.seen == [
        ("pre", "linux", False),
        ("platform-a", "linux", True),
        ("platform-b", "linux", True),
        ("at-platform", "linux", True),
        ("tools-a", "linux", False),
    ]
    captured = capsys.readouterr()
    assert step_rows(captured.err) == ["✓ pre", "! open unsupported-platform", "✓ tools-a"]
    assert "close unsupported-platform" in strip_ansi(captured.err)
    assert strip_ansi(captured.err).splitlines().count("● Detected platform: linux") == 1
    warning, tally = real_ctx.summary.entries
    assert plain_text(warning) == (
        "Platform 'linux' is not officially supported, so the platform phase runs as a dry run."
    )
    assert plain_text(tally).startswith("update  5 passed  ")
    assert real_ctx.dry_run is False


@pytest.mark.parametrize(
    ("platform", "kwargs"),
    [("macos", {"slow": 1, "verbose": True}), ("linux", {"tier": ["tools"]})],
    ids=["supported", "no platform step selected"],
)
def test_no_platform_rows_print_on_a_supported_platform_or_without_a_platform_step(
    platform: str,
    kwargs: dict[str, Any],
    platform_space: PlatformSpace,
    real_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", platform):
        platform_space.update(**kwargs)

    captured = capsys.readouterr()
    assert "Detected platform" not in captured.out + captured.err
    assert "unsupported-platform" not in strip_ansi(captured.err)
    assert [entry.severity for entry in real_ctx.summary.entries] == ["success"]


ALONE = ("alone", "-")
MISE = ("alone", "mise")
PARALLEL = ("parallel", "-")
BASE_STEPS = {
    "brew-update": ("platform", "platform", "alone", "brew"),
    "brew-upgrade": ("platform", "platform", "interactive", "brew"),
    "brew-cleanup": ("platform", "platform", "alone", "brew"),
    "mise-upgrade": ("tools", "tools", *MISE),
    "uv-python-upgrade": ("tools", "tools", *PARALLEL),
    "uv-tool-upgrade": ("tools", "tools", *PARALLEL),
    "apply-migrations": ("project", "post", *MISE),
    "release-age": ("project", "post", *MISE),
}
MANAGED_STEPS = {
    **BASE_STEPS,
    "managed-content-lock": ("project", "pre", *ALONE),
    "managed-content-refresh": ("project", "post", *ALONE),
}


@pytest.mark.parametrize(
    ("space", "expected"),
    [
        (BaseSpace, BASE_STEPS),
        (ManagedSpace, MANAGED_STEPS),
        (PythonSpace, {**BASE_STEPS, "uv-upgrade": ("project", "project", *PARALLEL)}),
        (
            RustSpace,
            {
                **BASE_STEPS,
                "rustup": ("tools", "tools", *MISE),
                "cargo-update": ("project", "project", *PARALLEL),
                "rust-version-check": ("project", "project", *PARALLEL),
            },
        ),
        (BunSpace, {**BASE_STEPS, "bun-update": ("project", "project", *PARALLEL)}),
        (NpmSpace, {**BASE_STEPS, "npm-update": ("project", "project", *PARALLEL)}),
        (SubmodulesSpace, {**BASE_STEPS, "submodules-update": ("project", "project", *PARALLEL)}),
        (
            GitHubActionsSpace,
            {
                **BASE_STEPS,
                "action-pin-sources": ("project", "project", *ALONE),
                "actions-up": ("project", "post", *ALONE),
            },
        ),
        (FnoxSpace, BASE_STEPS),
        (
            ConfiguredDvcSpace,
            {**MANAGED_STEPS, "pre-commit-autoupdate": ("project", "project", *PARALLEL)},
        ),
        (
            PreCommitSpace,
            {**BASE_STEPS, "pre-commit-autoupdate": ("project", "project", *PARALLEL)},
        ),
    ],
    ids=lambda value: value.__name__ if isinstance(value, type) else "",
)
def test_built_in_update_steps_match_the_audit(
    space: type[BaseSpace], expected: dict[str, tuple[str, str, str, str]], mock_ctx: Context
) -> None:
    with mock_ctx:
        steps = space()._get_update_steps()

    assert {
        name: (
            step.tier,
            step.at,
            "interactive" if step.interactive else "parallel" if step.parallel else "alone",
            step.machine_lock or "-",
        )
        for name, step in steps.items()
    } == expected


@pytest.mark.parametrize("space", [BaseSpace, RustSpace])
def test_mise_upgrade_keeps_its_machine_lock_in_another_tier(
    space: type[BaseSpace], mock_ctx: Context
) -> None:
    with mock_ctx:
        steps = space()._get_update_steps().replace("mise-upgrade", tier="project")

    assert steps["mise-upgrade"].tier == "project"
    assert steps["mise-upgrade"].machine_lock == "mise"


def test_update_holds_the_mise_lock_while_it_upgrades_and_frees_it_before_post_update(
    real_ctx: Context,
) -> None:
    held: dict[str, bool] = {}

    def record(cmd: str, **_: Any) -> None:
        held["post-update" if "post-update" in cmd else cmd] = is_machine_lock_held("mise")

    child = PostUpdateProcess(also=record)
    with real_ctx, patch.object(real_ctx, "run", side_effect=child.run):
        BaseSpace().update(no_tiers=True, include=["mise-upgrade", "apply-migrations"])

    assert held["mise upgrade"]
    assert not held["post-update"]


UPDATE_PLAN = [
    "managed-content-lock",
    "brew-update",
    "brew-upgrade",
    "brew-cleanup",
    "mise-upgrade",
    "rustup",
    "uv-python-upgrade",
    "uv-tool-upgrade",
    "action-pin-sources",
    "pre-commit-autoupdate",
    "bun-update",
    "uv-upgrade",
    "cargo-update",
    "rust-version-check",
    "submodules-update",
    "apply-migrations",
    "managed-content-refresh",
    "actions-up",
    "release-age",
]

# on any other platform the platform phase runs inside the unsupported-platform context
UPDATE_PLAN_UNSUPPORTED = [
    UPDATE_PLAN[0],
    "open unsupported-platform",
    *UPDATE_PLAN[1:4],
    "close unsupported-platform",
    *UPDATE_PLAN[4:],
]


@pytest.mark.parametrize(
    ("platform", "expected"),
    [("macos", UPDATE_PLAN), ("linux", UPDATE_PLAN_UNSUPPORTED)],
    ids=["supported", "unsupported"],
)
def test_built_in_update_steps_run_in_the_audited_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture, platform: PlatformType, expected: list[str]
) -> None:
    class Everything(
        GitHubActionsSpace, SubmodulesSpace, RustSpace, PythonSpace, BunSpace, PreCommitSpace
    ):
        bake_manage_content = True

    with mock_ctx, patch.object(bake_settings, "platform", platform):
        Everything().update(plan=True, slow=1)

    assert [row["STEP"] for row in plan_table(capsys.readouterr().out)] == expected


@pytest.mark.parametrize("removed", ["managed-content-refresh", "actions-up"])
def test_a_child_may_remove_a_step_that_runs_before_release_age(
    mock_ctx: Context, capsys: pytest.CaptureFixture, removed: str
) -> None:
    class Child(GitHubActionsSpace):
        bake_manage_content = True

        def _get_update_steps(self, **options: object) -> UpdateSteps:
            return super()._get_update_steps(**options).remove(removed)

    with mock_ctx:
        Child().update(plan=True)

    names = [row["STEP"] for row in plan_table(capsys.readouterr().out)]
    [kept] = {"managed-content-refresh", "actions-up"} - {removed}
    assert names[-2:] == [kept, "release-age"]


def test_update_stops_when_mise_upgrade_fails(real_ctx: Context) -> None:
    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=typer.Exit(1)),
        pytest.raises(typer.Exit),
    ):
        BaseSpace().update(no_tiers=True, include=["mise-upgrade"])

    assert [entry.severity for entry in real_ctx.summary.entries] == ["error"]


class LongNameSpace(HandoverSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return (
            super()
            ._get_update_steps(**options)
            .add({"a-step-with-a-long-name": UpdateStep(echo(self, "long"), at="project")})
        )


def test_the_rows_of_update_and_post_update_share_one_name_width(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    width = len("a-step-with-a-long-name")

    with real_ctx:
        LongNameSpace().post_update()
    after = padded_step_rows(capsys.readouterr().err)
    with real_ctx, patch.object(real_ctx, "run", side_effect=PostUpdateProcess().run):
        LongNameSpace().update(exclude=["a-step-with-a-long-name"])
    own = padded_step_rows(capsys.readouterr().err)

    # post-update has no long name of its own: it pads to the longest name of the whole update
    assert [row.split()[1] for row in after] == ["post-a", "post-tools"]
    assert {len(row) for row in after} == {len(f"{MARKS.ok} ") + width}
    # an excluded step runs in neither process, so it sets the width of neither
    assert {len(row) for row in own} == {len(f"{MARKS.ok} ") + len("tools-anchor")}


class WideningSpace(HandoverSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        # stands in for a step whose nested rows are wider than any step name
        return (
            super()
            ._get_update_steps(**options)
            .add({"widens": UpdateStep(lambda: widen_step(40), at="project")})
        )


def test_update_tells_post_update_the_row_width_it_ended_with(real_ctx: Context) -> None:
    child = PostUpdateProcess(_steps(passed=["post-a", "post-tools"]))

    with real_ctx, patch.object(real_ctx, "run", side_effect=child.run):
        WideningSpace().update()

    [kwargs] = child.started
    assert kwargs["env"][ENV__BAKE_ROW_WIDTH] == "40"


def test_post_update_pads_its_rows_to_the_width_update_ended_with(
    real_ctx: Context, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV__BAKE_ROW_WIDTH, "30")

    with real_ctx:
        HandoverSpace().post_update()

    assert {len(row) for row in padded_step_rows(capsys.readouterr().err)} == {
        len(f"{MARKS.ok} ") + 30
    }


MISE_CHECK = "mise lock --check"


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ([".mise.toml"], ["mise use 'uv'", "mise lock", MISE_CHECK, "mise upgrade", MISE_CHECK]),
        (["mise.toml"], ["mise use 'uv'", "mise lock", MISE_CHECK, "mise upgrade", MISE_CHECK]),
        ([".mise.toml", "mise.lock"], ["mise use 'uv'", "mise upgrade", MISE_CHECK]),
        ([], ["mise use 'uv'", "mise upgrade"]),
    ],
    ids=["dot-config-no-lock", "config-no-lock", "locked", "no-config-mock-writes-none"],
)
def test_mise_upgrade_adds_missing_tools_and_locks_an_unlocked_config_before_upgrading(
    files: list[str],
    expected: list[str],
    project: Path,
    mock_ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    for name in files:
        (project / name).touch()
    # mise list reports bare ids
    listed = ({_strip_mise_options(tool) for tool in BaseSpace()._get_mise_tools()} | {NODE}) - {
        "uv"
    }
    monkeypatch.setattr("bakelib.utils._mise.local_mise_tools", lambda _ctx: listed)

    with mock_ctx:
        BaseSpace().update(no_tiers=True, include=["mise-upgrade"])

    assert mise_commands(capsys.readouterr().err) == expected
