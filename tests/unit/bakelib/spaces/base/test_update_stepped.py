import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import PropertyMock, patch

import pytest
import typer
from rich.text import Text
from typer.testing import CliRunner, Result

from bake import Context, console
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.summary import SummaryEntry
from bake.utils.settings import PlatformType, bake_settings
from bakelib import (
    BaseSpace,
    BunSpace,
    DvcSpace,
    FnoxSpace,
    GitHubActionsSpace,
    ManagedContentSpace,
    NpmSpace,
    PythonSpace,
    RustSpace,
    SubmodulesSpace,
    UpdateStage,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base.steps import Steps
from tests.utils.post_update import PostUpdateProcess


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def real_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Context:
    # FORCE_COLOR makes the console interactive at import; these tests read the log shape
    monkeypatch.setattr(console.err, "is_interactive", False)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return context(chdir=tmp_path, dry_run=False)


def _fail(code: int) -> Callable[[], None]:
    def run() -> None:
        raise typer.Exit(code)

    return run


class SteppedSpace(BaseSpace):
    def _echo(self, name: str) -> Callable[[], object]:
        # a dry-run command prints its line and starts no process
        return lambda: self.ctx.run(f"echo {name}", dry_run=True)

    def _get_update_steps(self) -> UpdateSteps:
        return Steps(
            {
                "project-a": UpdateStep(self._echo("project-a")),
                "tools-a": UpdateStep(self._echo("tools-a"), tier="tools"),
                "platform-a": UpdateStep(self._echo("platform-a"), tier="platform"),
                "pre": UpdateStep(self._echo("pre"), priority=UpdateStage.PRE),
                "project-b": UpdateStep(self._echo("project-b")),
                "tools-anchor": UpdateStep(
                    self._echo("tools-anchor"), tier="tools", priority=UpdateStage.TOOLS - 5
                ),
            }
        )


def _plain(entry: SummaryEntry) -> str:
    return Text.from_markup(entry.message).plain if entry.markup else entry.message


def _ran(err: str) -> list[str]:
    echo = f"{MARKS.cmd} echo "
    return [line.split(echo)[1] for line in strip_ansi(err).splitlines() if echo in line]


def _rows(err: str) -> list[str]:
    return [
        line.rsplit("  ", 1)[0].rstrip()
        for line in strip_ansi(err).splitlines()
        if line.startswith(("✓", "✗"))
    ]


def _handovers(err: str, ctx: Context) -> list[str]:
    start = f"{MARKS.cmd} bake --chdir {shlex.quote(str(ctx.obj.start_dir))} post-update"
    return [line.split(start)[1].strip() for line in strip_ansi(err).splitlines() if start in line]


def _update_ran(
    capsys: pytest.CaptureFixture, ctx: Context, space: BaseSpace | None = None, **kwargs: Any
) -> list[str]:
    with ctx, patch.object(bake_settings, "platform", "macos"):
        (space or SteppedSpace()).update(**kwargs)
    return _ran(capsys.readouterr().err)


def _invoke(space: BaseSpace, args: list[str], ctx: Context) -> Result:
    return CliRunner().invoke(space._app, args, obj=ctx.obj)


ALL_IN_ORDER = ["pre", "platform-a", "tools-anchor", "tools-a", "project-a", "project-b"]


def test_update_prints_a_row_per_step_in_stage_order_and_adds_a_passing_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        SteppedSpace().update()

    err = capsys.readouterr().err
    assert _ran(err) == ALL_IN_ORDER
    assert _rows(err) == [f"✓ {name}" for name in ALL_IN_ORDER]
    assert "Upgrading" not in err
    assert "post-update" not in err
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert _plain(entry).startswith("update  6 passed in ")


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"fast": 1}, ["pre", "tools-anchor", "tools-a", "project-a", "project-b"]),
        ({"fast": 2}, ["pre", "project-a", "project-b"]),
        ({"tier": "platform"}, ["platform-a"]),
        ({"tier": "tools"}, ["tools-anchor", "tools-a"]),
        ({"fast": 2, "tier": "tools"}, ["tools-anchor", "tools-a"]),
        ({"include": ["tools-*", "pre"]}, ["pre", "tools-anchor", "tools-a"]),
        ({"fast": 2, "include": ["tools-*", "pre"]}, ["pre"]),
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


@pytest.mark.parametrize("option", ["include", "exclude"])
def test_update_fails_on_an_include_or_exclude_name_that_matches_no_step(
    option: str, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with (
        real_ctx,
        pytest.raises(
            ValueError, match=rf"--{option} 'tols-a' matches no step\. Existing steps: project-a,"
        ),
    ):
        if option == "include":
            SteppedSpace().update(include=["tols-a"])
        else:
            SteppedSpace().update(exclude=["tols-a"])

    assert _ran(capsys.readouterr().err) == []
    assert real_ctx.summary.entries == ()


class FailingSpace(SteppedSpace):
    def _get_update_steps(self) -> UpdateSteps:
        return super()._get_update_steps().replace("tools-a", run=_fail(3))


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
    assert _ran(err) == ["pre", "platform-a", "tools-anchor"]
    assert _rows(err)[-1] == "✗ tools-a       exit 3"
    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("update  3 passed, 1 failed, 2 skipped in ")
    assert rest == ["  ✗ tools-a (exit 3)"]


def test_update_no_fail_fast_keeps_going(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    with (
        real_ctx,
        patch.object(bake_settings, "platform", "macos"),
        pytest.raises(typer.Exit) as exc_info,
    ):
        FailingSpace().update(fail_fast=False)

    assert exc_info.value.exit_code == 1
    assert _ran(capsys.readouterr().err) == [
        "pre",
        "platform-a",
        "tools-anchor",
        "project-a",
        "project-b",
    ]
    [entry] = real_ctx.summary.entries
    assert _plain(entry).splitlines()[0].startswith("update  5 passed, 1 failed in ")


class HandoverSpace(SteppedSpace):
    def _get_update_steps(self) -> UpdateSteps:
        return (
            super()
            ._get_update_steps()
            .add(
                {
                    "post-tools": UpdateStep(
                        self._echo("post-tools"), tier="tools", priority=UpdateStage.POST + 5
                    ),
                    "post-a": UpdateStep(self._echo("post-a"), priority=UpdateStage.POST),
                }
            )
        )


def test_update_plan_prints_every_step_of_both_processes_in_run_order_and_runs_nothing(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        HandoverSpace().update(plan=True, fast=1, exclude=["project-b"])

    captured = capsys.readouterr()
    assert [line.split() for line in captured.out.splitlines()] == [
        ["STEP", "TIER", "PRIORITY", "STAGE", "SELECTED"],
        ["pre", "project", "10", "PRE", "yes"],
        ["platform-a", "platform", "20", "PLATFORM", "no"],
        ["tools-anchor", "tools", "25", "TOOLS-5", "yes"],
        ["tools-a", "tools", "30", "TOOLS", "yes"],
        ["project-a", "project", "40", "PROJECT", "yes"],
        ["project-b", "project", "40", "PROJECT", "no"],
        ["post-a", "project", "50", "POST", "yes"],
        ["post-tools", "tools", "55", "POST+5", "yes"],
    ]
    assert captured.err == ""
    assert real_ctx.summary.entries == ()


def test_update_dry_run_prints_the_steps_and_adds_no_tally(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _update_ran(capsys, mock_ctx) == ALL_IN_ORDER
    assert mock_ctx.summary.entries == ()


def test_update_runs_the_steps_below_post_then_starts_post_update(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        HandoverSpace().update()

    err = capsys.readouterr().err
    assert _ran(err) == ALL_IN_ORDER
    assert _handovers(err, mock_ctx) == [""]
    assert strip_ansi(err).index("echo project-b") < strip_ansi(err).index("post-update")
    assert mock_ctx.summary.entries == ()


@pytest.mark.parametrize(
    ("kwargs", "passed_on"),
    [
        ({"fast": 1}, "-f"),
        ({"fast": 2}, "-ff"),
        ({"tier": "project"}, "--tier project"),
        ({"fail_fast": False}, "--no-fail-fast"),
        ({"concurrency": 3}, "--concurrency 3"),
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
    "kwargs",
    [{"tier": "platform"}, {"exclude": ["post-*"]}, {"include": ["pre"]}],
    ids=lambda value: " ".join(f"{k}={v}" for k, v in value.items()),
)
def test_update_starts_no_second_process_when_no_selected_step_sits_at_post(
    kwargs: dict[str, Any], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        HandoverSpace().update(**kwargs)

    assert "post-update" not in capsys.readouterr().err


def _steps(**fields: Any) -> dict[str, Any]:
    result = {"passed": [], "failed": [], "skipped": [], "seconds": 0.5, "interrupted": False}
    return {"entries": [], "step_results": [result | fields]}


@pytest.mark.parametrize("interactive", [True, False], ids=["terminal", "log"])
def test_post_update_gets_the_terminal_and_is_not_told_to_force_colour_in_a_log(
    interactive: bool, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(console.err, "is_interactive", interactive)
    child = PostUpdateProcess(_steps(passed=["post-a", "post-tools"]))

    # every command is recorded, none starts: the steps of HandoverSpace only echo
    with real_ctx, patch.object(real_ctx, "run", side_effect=child.run):
        HandoverSpace().update(concurrency=1)

    [kwargs] = child.started
    assert kwargs["interactive"] is True
    removed = {name for name, value in kwargs["env"].items() if value is None}
    assert removed == (set() if interactive else {"FORCE_COLOR", "CLICOLOR_FORCE"})


def test_update_names_a_summary_file_for_post_update_in_its_environment(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("_BAKE_RUN_SUMMARY_FILE", raising=False)
    seen: list[bool] = []
    child = PostUpdateProcess(_steps(passed=["post-a", "post-tools"]))

    def run(cmd: str, **kwargs: Any) -> subprocess.CompletedProcess[None] | None:
        if "post-update" in cmd:
            seen.append(Path(kwargs["env"]["_BAKE_RUN_SUMMARY_FILE"]).parent.is_dir())
        return child.run(cmd, **kwargs)

    with real_ctx, patch.object(real_ctx, "run", side_effect=run):
        HandoverSpace().update()

    assert seen == [True]
    [kwargs] = child.started
    assert not Path(kwargs["env"]["_BAKE_RUN_SUMMARY_FILE"]).parent.exists()


class RemarkingSpace(HandoverSpace):
    def _get_update_steps(self) -> UpdateSteps:
        return (
            super()
            ._get_update_steps()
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
    assert _plain(tally).startswith("update  8 passed in ")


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
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("update  6 passed, 1 failed, 1 skipped in ")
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
    assert died == SummaryEntry("error", "post-update ended without reporting its steps (exit 137)")
    assert _plain(tally).startswith("update  6 passed in ")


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
    assert failed == SummaryEntry("error", "post-update failed (exit 1)")
    assert _plain(tally).startswith("update  8 passed in ")


def test_an_interrupted_post_update_ends_the_one_tally_as_interrupted(real_ctx: Context) -> None:
    child = PostUpdateProcess(
        _steps(failed=[["post-a", 130]], skipped=["post-tools"], interrupted=True)
    )

    def run(cmd: str, **kwargs: Any) -> None:
        if child.run(cmd, **kwargs) is not None:
            raise KeyboardInterrupt

    with (
        real_ctx,
        patch.object(real_ctx, "run", side_effect=run),
        pytest.raises(KeyboardInterrupt),
    ):
        HandoverSpace().update()

    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first = _plain(entry).splitlines()[0]
    assert first.startswith("update  6 passed, 1 failed, 1 skipped in ")
    assert first.endswith(" (interrupted)")


class FailingHandoverSpace(HandoverSpace):
    def _get_update_steps(self) -> UpdateSteps:
        return super()._get_update_steps().replace("tools-a", run=_fail(3))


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
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("update  3 passed, 1 failed, 4 skipped in ")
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
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("update  7 passed, 1 failed in ")
    assert rest == ["  ✗ tools-a (exit 3)"]


def test_update_no_fail_fast_still_starts_post_update_and_exits_1(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, pytest.raises(typer.Exit) as exc_info:
        FailingHandoverSpace().update(fail_fast=False)

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert _ran(err)[-1] == "project-b"
    assert _handovers(err, mock_ctx) == ["--no-fail-fast"]


def test_post_update_runs_only_the_steps_at_or_above_post_and_adds_its_own_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        HandoverSpace().post_update()

    err = capsys.readouterr().err
    assert _ran(err) == ["post-a", "post-tools"]
    assert _rows(err) == ["✓ post-a", "✓ post-tools"]
    assert "post-update" not in err
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert _plain(entry).startswith("post-update  2 passed in ")


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"fast": 2}, ["post-a"]),
        ({"tier": "tools"}, ["post-tools"]),
        ({"include": ["post-t*"]}, ["post-tools"]),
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

    assert _ran(capsys.readouterr().err) == expected


def test_post_update_exits_1_for_a_failed_step_and_skips_the_rest(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class FailsAfterUpgrade(HandoverSpace):
        def _get_update_steps(self) -> UpdateSteps:
            return super()._get_update_steps().replace("post-a", run=_fail(2))

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        FailsAfterUpgrade().post_update()

    assert exc_info.value.exit_code == 1
    assert _ran(capsys.readouterr().err) == []
    [entry] = real_ctx.summary.entries
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("post-update  0 passed, 1 failed, 1 skipped in ")
    assert rest == ["  ✗ post-a (exit 2)"]


def test_update_cli_takes_the_selection_flags(real_ctx: Context) -> None:
    with patch.object(bake_settings, "platform", "macos"):
        result = _invoke(
            SteppedSpace(),
            [
                "update",
                "-f",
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
    assert _ran(result.output) == ["tools-anchor", "tools-a", "project-a"]


def test_update_cli_tier_and_plan(real_ctx: Context) -> None:
    result = _invoke(HandoverSpace(), ["update", "--tier", "tools", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    selected = {row.split()[0] for row in result.output.splitlines()[1:] if row.endswith("yes")}
    assert selected == {"tools-anchor", "tools-a", "post-tools"}


def test_update_cli_rejects_an_unknown_tier(real_ctx: Context) -> None:
    result = _invoke(SteppedSpace(), ["update", "--tier", "fast"], real_ctx)

    assert result.exit_code == 2


def test_post_update_cli_takes_the_flags_update_passes_on(real_ctx: Context) -> None:
    result = _invoke(
        HandoverSpace(),
        ["post-update", "-f", "--include", "post-*", "--exclude", "post-a", "--no-fail-fast"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert _ran(result.output) == ["post-tools"]


class ChildSpace(HandoverSpace):
    def _get_update_steps(self) -> UpdateSteps:
        steps = super()._get_update_steps()
        steps.add(
            {
                "after-anchor": UpdateStep(
                    self._echo("after-anchor"), tier="tools", priority=UpdateStage.TOOLS - 2
                ),
                "appended": UpdateStep(self._echo("appended")),
            }
        )
        steps.add({"between": UpdateStep(self._echo("between"))}, after="project-a")
        steps.replace("project-b", run=self._echo("own-project-b"))
        steps.replace("platform-a", tier="project")
        steps.replace("post-a", priority=UpdateStage.PROJECT + 5)
        steps.remove("pre", "post-tools")
        return steps


def test_a_child_adds_replaces_removes_and_places_update_steps_by_name(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _update_ran(capsys, mock_ctx, ChildSpace()) == [
        "tools-anchor",
        "after-anchor",
        "tools-a",
        "project-a",
        "between",
        "platform-a",
        "own-project-b",
        "appended",
        "post-a",
    ]


class MarkerSpace(BaseSpace):
    def _echo_step(self, spot: str, **kwargs: Any) -> UpdateStep:
        return UpdateStep(lambda: self.ctx.run(f"echo {spot}"), **kwargs)

    def _get_update_steps(self) -> UpdateSteps:
        return (
            super()
            ._get_update_steps()
            .add(
                {
                    "marker-project": self._echo_step("project"),
                    "marker-pre": self._echo_step("before-any-upgrade", priority=UpdateStage.PRE),
                    "marker-before-project": self._echo_step(
                        "before-project", priority=UpdateStage.PROJECT - 2
                    ),
                    "marker-tools": self._echo_step(
                        "after-mise-upgrade", tier="tools", priority=UpdateStage.TOOLS - 2
                    ),
                    "marker-post": self._echo_step("after-upgrade", priority=UpdateStage.POST),
                }
            )
        )


class MarkerFirst(MarkerSpace, PythonSpace): ...


class MarkerAfterStack(PythonSpace, MarkerSpace): ...


BOTH_ORDERS = pytest.mark.parametrize(
    "space", [MarkerFirst, MarkerAfterStack], ids=["marker-first", "marker-after-stack"]
)


@BOTH_ORDERS
def test_a_sibling_space_places_update_steps_by_stage_whatever_the_base_order(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        space().update(fast=1)

    err = strip_ansi(capsys.readouterr().err)
    order = [
        "echo before-any-upgrade",
        "mise upgrade",
        "echo after-mise-upgrade",
        "uv python upgrade",
        "uv tool upgrade --all",
        "echo before-project",
        "pre-commit autoupdate",
        "uv lock --upgrade",
        "uv sync --all-extras --all-groups",
        "post-update -f",
    ]
    assert [err.index(text) for text in order] == sorted(err.index(text) for text in order)
    # at one priority the collection's order decides, so only the stage is promised
    assert err.index("pre-commit autoupdate") < err.index("echo project")
    assert err.index("echo project") < err.index("post-update -f")
    assert "echo after-upgrade" not in err


@BOTH_ORDERS
def test_a_sibling_space_step_at_post_runs_in_post_update(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        space().post_update(fast=1)

    err = strip_ansi(capsys.readouterr().err)
    assert "echo after-upgrade" in err
    assert "echo before-any-upgrade" not in err
    assert "pre-commit autoupdate" not in err


class ManagedFirst(ManagedContentSpace, PythonSpace): ...


class ManagedAfterStack(PythonSpace, ManagedContentSpace): ...


BOTH_MANAGED_ORDERS = pytest.mark.parametrize(
    "space", [ManagedFirst, ManagedAfterStack], ids=["managed-first", "managed-after-stack"]
)


@BOTH_MANAGED_ORDERS
def test_update_locks_managed_content_before_any_upgrade_and_refreshes_it_in_post_update(
    space: type[BaseSpace], project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        space().update(plan=True)

    names = [line.split()[0] for line in capsys.readouterr().out.splitlines()[1:]]
    assert names[0] == "managed-content-lock"
    assert names[-2:] == ["apply-migrations", "managed-content-refresh"]

    with mock_ctx:
        space().post_update()

    err = strip_ansi(capsys.readouterr().err)
    assert "would write oxfmt.config.ts" in err
    assert "pre-commit autoupdate" not in err
    assert list(project.iterdir()) == []


def _standalone(ctx: Context, standalone: bool):
    return patch.object(
        type(ctx.obj), "is_standalone_bakefile", new_callable=PropertyMock, return_value=standalone
    )


@pytest.mark.parametrize("standalone", [True, False])
def test_bakefile_upgrade_step_runs_only_for_a_standalone_bakefile(
    standalone: bool, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, _standalone(mock_ctx, standalone):
        BaseSpace().update(fast=2)

    err = strip_ansi(capsys.readouterr().err)
    assert "pre-commit autoupdate" in err
    assert ("bakefile lock --upgrade" in err) is standalone
    assert ("bakefile sync" in err) is standalone


def test_update_runs_the_platform_then_the_tools_then_the_project_steps(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        BaseSpace().update()

    err = strip_ansi(capsys.readouterr().err)
    order = [
        "brew update",
        "brew leaves",
        "mise upgrade",
        "uv python upgrade",
        "uv tool upgrade --all",
        "pre-commit autoupdate",
        "post-update",
    ]
    assert [err.index(text) for text in order] == sorted(err.index(text) for text in order)
    assert "brew install mise" not in err


def test_update_ff_leaves_the_rust_toolchain_alone(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        RustSpace().update(fast=2)

    err = strip_ansi(capsys.readouterr().err)
    assert "cargo update" in err
    assert "rustup update" not in err


def test_update_f_updates_the_rust_toolchain_before_the_uv_tools_batch(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        RustSpace().update(fast=1)

    err = strip_ansi(capsys.readouterr().err)
    assert (
        err.index("mise upgrade")
        < err.index("rustup update")
        < err.index("uv python upgrade")
        < err.index("cargo update")
    )


class PlatformSpace(BaseSpace):
    seen: ClassVar[list[tuple[str, PlatformType, bool]]] = []

    def _record(self, name: str) -> Callable[[], None]:
        return lambda: self.seen.append((name, self.ctx.platform, self.ctx.dry_run))

    def _get_update_steps(self) -> UpdateSteps:
        return Steps(
            {
                "pre": UpdateStep(self._record("pre"), priority=UpdateStage.PRE),
                "platform-a": UpdateStep(self._record("platform-a"), tier="platform"),
                "platform-b": UpdateStep(
                    self._record("platform-b"), tier="platform", parallel=True
                ),
                "at-platform": UpdateStep(
                    self._record("at-platform"), priority=UpdateStage.PLATFORM, parallel=True
                ),
                "tools-a": UpdateStep(self._record("tools-a"), tier="tools"),
            }
        )


@pytest.fixture
def platform_space() -> PlatformSpace:
    PlatformSpace.seen = []
    return PlatformSpace()


def test_an_unsupported_platform_runs_every_platform_step_dry_and_warns_once(
    platform_space: PlatformSpace, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        platform_space.update()

    assert sorted(platform_space.seen) == [
        ("at-platform", "linux", False),
        ("platform-a", "linux", True),
        ("platform-b", "linux", True),
        ("pre", "linux", False),
        ("tools-a", "linux", False),
    ]
    captured = capsys.readouterr()
    err = strip_ansi(captured.err)
    assert captured.out.count("Detected platform: linux") == 1
    assert err.count("is not officially supported") == 1
    assert err.index("pre") < err.index("is not officially supported") < err.index("platform-a")
    assert real_ctx.dry_run is False


def test_no_platform_line_prints_when_no_platform_step_is_selected(
    platform_space: PlatformSpace, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        platform_space.update(fast=1)

    captured = capsys.readouterr()
    assert "Detected platform" not in captured.out
    assert "not officially supported" not in strip_ansi(captured.err)


ALONE = ("alone", None, False)
PARALLEL = ("parallel", None, False)
BASE_STEPS = {
    "brew": ("platform", "PLATFORM", "alone", "brew", True),
    "mise-upgrade": ("tools", "TOOLS-5", *ALONE),
    "uv-python-upgrade": ("tools", "TOOLS", *PARALLEL),
    "uv-tool-upgrade": ("tools", "TOOLS", *PARALLEL),
    "pre-commit-autoupdate": ("project", "PROJECT", *PARALLEL),
    "bakefile-upgrade": ("project", "PROJECT", *PARALLEL),
    "apply-migrations": ("project", "POST", *ALONE),
}
MANAGED_STEPS = {
    **BASE_STEPS,
    "managed-content-lock": ("project", "PRE", *ALONE),
    "managed-content-refresh": ("project", "POST", *ALONE),
}


class ConfiguredDvcSpace(DvcSpace):
    dvc_remote_name = "origin"
    dvc_remote_url = "s3://test-bucket/path"


@pytest.mark.parametrize(
    ("space", "expected"),
    [
        (BaseSpace, BASE_STEPS),
        (ManagedContentSpace, MANAGED_STEPS),
        (PythonSpace, {**BASE_STEPS, "uv-upgrade": ("project", "PROJECT", *PARALLEL)}),
        (
            RustSpace,
            {
                **BASE_STEPS,
                "rustup": ("tools", "TOOLS-5", "alone", "rustup", False),
                "cargo-update": ("project", "PROJECT", *PARALLEL),
                "rust-version-check": ("project", "PROJECT", *PARALLEL),
            },
        ),
        (BunSpace, {**BASE_STEPS, "bun-update": ("project", "PROJECT", *PARALLEL)}),
        (NpmSpace, {**BASE_STEPS, "npm-update": ("project", "PROJECT", *PARALLEL)}),
        (SubmodulesSpace, {**BASE_STEPS, "submodules-update": ("project", "PROJECT", *PARALLEL)}),
        (
            GitHubActionsSpace,
            {
                **MANAGED_STEPS,
                "action-pin-sources": ("project", "PROJECT-5", *ALONE),
                "actions-up": ("project", "PROJECT", *PARALLEL),
            },
        ),
        (FnoxSpace, BASE_STEPS),
        (ConfiguredDvcSpace, MANAGED_STEPS),
    ],
    ids=lambda value: value.__name__ if isinstance(value, type) else "",
)
def test_built_in_update_steps_match_the_audit(
    space: type[BaseSpace],
    expected: dict[str, tuple[str, str, str, str | None, bool]],
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with mock_ctx:
        space().update(plan=True)
        # --plan has no column for the flags: they never change the order
        steps = space()._get_update_steps()

    rows = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert rows[0] == ["STEP", "TIER", "PRIORITY", "STAGE", "SELECTED"]
    assert {
        name: (
            tier,
            stage,
            "parallel" if steps[name].parallel else "alone",
            steps[name].machine_lock,
            steps[name].interactive,
        )
        for name, tier, _, stage, _ in rows[1:]
    } == expected


def test_built_in_update_steps_run_in_the_audited_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class Everything(GitHubActionsSpace, SubmodulesSpace, RustSpace, PythonSpace, BunSpace): ...

    with mock_ctx:
        Everything().update(plan=True)

    names = [line.split()[0] for line in capsys.readouterr().out.splitlines()[1:]]
    assert names == [
        "managed-content-lock",
        "brew",
        "mise-upgrade",
        "rustup",
        "uv-python-upgrade",
        "uv-tool-upgrade",
        "action-pin-sources",
        "pre-commit-autoupdate",
        "bakefile-upgrade",
        "bun-update",
        "uv-upgrade",
        "cargo-update",
        "rust-version-check",
        "submodules-update",
        "actions-up",
        "apply-migrations",
        "managed-content-refresh",
    ]
