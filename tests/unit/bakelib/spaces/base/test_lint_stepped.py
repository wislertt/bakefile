import importlib
import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import typer
from rich.text import Text
from typer.testing import CliRunner, Result

from bake import Context, console
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.summary import SummaryEntry
from bake.utils.settings import bake_settings
from bakelib import BaseSpace, LintStage, LintStep, LintSteps
from bakelib.spaces.base.steps import Steps

step_module = importlib.import_module("bake.ui.run.step")


def _fail(code: int) -> Callable[[], None]:
    def run() -> None:
        raise typer.Exit(code)

    return run


class SteppedSpace(BaseSpace):
    def _echo(self, name: str) -> Callable[[], object]:
        # a dry-run command prints its line and starts no process
        return lambda: self.ctx.run(f"echo {name}", dry_run=True)

    def _get_lint_steps(self) -> LintSteps:
        return Steps(
            {
                "check-a": LintStep(self._echo("check-a"), tier="fast"),
                "format-a": LintStep(
                    self._echo("format-a"), tier="fast", priority=LintStage.FORMAT
                ),
                "slow-check": LintStep(self._echo("slow-check")),
                "check-b": LintStep(self._echo("check-b"), tier="fast"),
            }
        )


class FailingSpace(SteppedSpace):
    def _get_lint_steps(self) -> LintSteps:
        return (
            super()
            ._get_lint_steps()
            .replace("format-a", run=_fail(3))
            .replace("check-a", run=_fail(1))
        )


class PlanSpace(SteppedSpace):
    def _get_lint_steps(self) -> LintSteps:
        return (
            super()
            ._get_lint_steps()
            .add(
                {
                    "pre": LintStep(self._echo("pre"), tier="fast", priority=LintStage.PRE_FORMAT),
                    "past-format": LintStep(self._echo("past"), priority=LintStage.FORMAT + 2),
                    "anchor": LintStep(self._echo("anchor"), tier="fast", priority=25),
                }
            )
        )


@pytest.fixture
def real_ctx(tmp_path: Path) -> Context:
    return context(chdir=tmp_path, dry_run=False)


class _NoLive:
    def __init__(self, _frame: object) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> io.StringIO:
    # an interactive terminal, where a step collapses; capfd swallows the commands' own output
    _ = capfd
    buf = io.StringIO()
    tty = console.Console(
        file=buf, force_terminal=True, color_system="standard", width=100, legacy_windows=False
    )
    monkeypatch.setattr(console, "err", tty)
    monkeypatch.setattr(console.err, "is_interactive", True)
    monkeypatch.setattr(step_module, "_make_live", _NoLive)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return buf


class ShellSpace(BaseSpace):
    def _get_lint_steps(self) -> LintSteps:
        return Steps(
            {
                "passes": LintStep(lambda: self.ctx.run("echo fine"), tier="fast"),
                "fails-longer": LintStep(lambda: self.ctx.run("echo boom; exit 3"), tier="fast"),
            }
        )


def _plain(entry: SummaryEntry) -> str:
    return Text.from_markup(entry.message).plain if entry.markup else entry.message


def _ran(err: str) -> list[str]:
    echo = f"{MARKS.cmd} echo "
    return [line.split(echo)[1] for line in strip_ansi(err).splitlines() if echo in line]


def _rows(err: str) -> list[str]:
    return [
        line.rsplit("  ", 1)[0]
        for line in strip_ansi(err).splitlines()
        if line.startswith(("✓", "✗"))
    ]


def _lint_ran(capsys: pytest.CaptureFixture, ctx: Context, **kwargs: Any) -> list[str]:
    with ctx:
        SteppedSpace().lint(**kwargs)
    return _ran(capsys.readouterr().err)


def _invoke(space: BaseSpace, args: list[str], ctx: Context) -> Result:
    return CliRunner().invoke(space._app, args, obj=ctx.obj)


def test_lint_prints_a_row_per_step_in_priority_order_and_adds_a_passing_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        SteppedSpace().lint()

    err = capsys.readouterr().err
    assert _ran(err) == ["format-a", "check-a", "check-b"]
    assert _rows(err) == ["✓ format-a", "✓ check-a ", "✓ check-b "]
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert _plain(entry).startswith("lint  3 passed in ")


def test_lint_keeps_going_after_a_failure_and_exits_1_with_the_failed_steps_in_the_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        FailingSpace().lint()

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert _ran(err) == ["check-b"]
    assert _rows(err) == [
        "✗ format-a  exit 3",
        "✗ check-a   exit 1",
        "✓ check-b ",
    ]
    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("lint  1 passed, 2 failed in ")
    assert rest == ["  ✗ format-a (exit 3)", "  ✗ check-a (exit 1)"]


def test_lint_slow_adds_the_slow_tier(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    assert _lint_ran(capsys, real_ctx, slow=1) == ["format-a", "check-a", "slow-check", "check-b"]


def test_lint_tier_runs_only_that_tier(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    assert _lint_ran(capsys, real_ctx, tier="slow") == ["slow-check"]


def test_lint_include_keeps_only_the_matching_steps_of_the_selected_tiers(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _lint_ran(capsys, real_ctx, include=["check-*", "slow-check"]) == ["check-a", "check-b"]


def test_lint_exclude_drops_the_matching_steps(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _lint_ran(capsys, real_ctx, slow=1, exclude=["check-*", "format-a"]) == ["slow-check"]


@pytest.mark.parametrize("option", ["include", "exclude"])
def test_lint_fails_on_an_include_or_exclude_name_that_matches_no_step(
    option: str, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with (
        real_ctx,
        pytest.raises(
            ValueError,
            match=rf"--{option} 'chekc-a' matches no step\. Existing steps: check-a, format-a,",
        ),
    ):
        if option == "include":
            SteppedSpace().lint(include=["chekc-a"])
        else:
            SteppedSpace().lint(exclude=["chekc-a"])

    assert _ran(capsys.readouterr().err) == []
    assert real_ctx.summary.entries == ()


def test_lint_counts_no_skipped_step_when_it_keeps_going(real_ctx: Context) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        FailingSpace().lint(exclude=["check-b"])

    [entry] = real_ctx.summary.entries
    assert _plain(entry).splitlines()[0].startswith("lint  0 passed, 2 failed in ")


def test_lint_fail_fast_stops_at_the_first_failure_and_counts_the_rest_as_skipped(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        FailingSpace().lint(fail_fast=True)

    assert exc_info.value.exit_code == 1
    assert _rows(capsys.readouterr().err) == ["✗ format-a  exit 3"]
    [entry] = real_ctx.summary.entries
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("lint  0 passed, 1 failed, 2 skipped in ")
    assert rest == ["  ✗ format-a (exit 3)"]


def test_lint_plan_prints_every_step_in_run_order_and_runs_nothing(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        PlanSpace().lint(plan=True, exclude=["check-b"])

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "STEP         TIER  PRIORITY  STAGE       SELECTED",
        "pre          fast  10        PRE_FORMAT  yes",
        "format-a     fast  20        FORMAT      yes",
        "past-format  slow  22        FORMAT+2    no",
        "anchor       fast  25        CHECK-5     yes",
        "check-a      fast  30        CHECK       yes",
        "slow-check   slow  30        CHECK       no",
        "check-b      fast  30        CHECK       no",
    ]
    assert captured.err == ""
    assert real_ctx.summary.entries == ()


def test_lint_dry_run_prints_the_steps_and_adds_no_tally(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        SteppedSpace().lint()

    err = capsys.readouterr().err
    assert _ran(err) == ["format-a", "check-a", "check-b"]
    assert "● format-a" in strip_ansi(err)
    assert mock_ctx.summary.entries == ()


def test_lint_adds_an_interrupted_tally_on_ctrl_c(real_ctx: Context) -> None:
    def interrupt() -> None:
        raise KeyboardInterrupt

    class Interrupted(SteppedSpace):
        def _get_lint_steps(self) -> LintSteps:
            return super()._get_lint_steps().replace("check-a", run=interrupt)

    with real_ctx, pytest.raises(KeyboardInterrupt):
        Interrupted().lint()

    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("lint  1 passed, 1 failed, 1 skipped in ")
    assert first.endswith(" (interrupted)")
    assert rest == ["  ✗ check-a (exit 130)"]


def test_lint_shows_the_error_of_a_step_that_raises_and_keeps_going(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    def broken() -> None:
        raise RuntimeError("no [config] found")

    class Broken(SteppedSpace):
        def _get_lint_steps(self) -> LintSteps:
            return super()._get_lint_steps().replace("format-a", run=broken)

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        Broken().lint()

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert "RuntimeError: no [config] found" in strip_ansi(err)
    assert _ran(err) == ["check-a", "check-b"]


def test_lint_opens_a_group_per_step_in_github_actions(
    real_ctx: Context, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    with real_ctx:
        SteppedSpace().lint()

    lines = strip_ansi(capsys.readouterr().err).splitlines()
    assert [line for line in lines if line.startswith("::")] == [
        "::group::format-a",
        "::endgroup::",
        "::group::check-a",
        "::endgroup::",
        "::group::check-b",
        "::endgroup::",
    ]


def test_lint_cli_takes_the_selection_flags(real_ctx: Context) -> None:
    result = _invoke(
        SteppedSpace(),
        ["lint", "-s", "--include", "check-*", "--include", "slow-*", "--exclude", "check-b"],
        real_ctx,
    )

    assert result.exit_code == 0
    assert _ran(result.output) == ["check-a", "slow-check"]


def test_lint_cli_takes_tier_and_plan(real_ctx: Context) -> None:
    result = _invoke(SteppedSpace(), ["lint", "--tier", "slow", "--plan"], real_ctx)

    assert result.exit_code == 0
    assert [line.split() for line in result.output.splitlines()[1:]] == [
        ["format-a", "fast", "20", "FORMAT", "no"],
        ["check-a", "fast", "30", "CHECK", "no"],
        ["slow-check", "slow", "30", "CHECK", "yes"],
        ["check-b", "fast", "30", "CHECK", "no"],
    ]


def test_lint_cli_rejects_an_unknown_tier(real_ctx: Context) -> None:
    result = _invoke(SteppedSpace(), ["lint", "--tier", "medium"], real_ctx)

    assert result.exit_code == 2


@pytest.mark.parametrize(
    ("flags", "rows"),
    [
        ([], ["✗ format-a  exit 3", "✗ check-a   exit 1", "✓ check-b "]),
        (["--no-fail-fast"], ["✗ format-a  exit 3", "✗ check-a   exit 1", "✓ check-b "]),
        (["--fail-fast"], ["✗ format-a  exit 3"]),
    ],
)
def test_lint_cli_keeps_going_unless_fail_fast(
    flags: list[str], rows: list[str], real_ctx: Context
) -> None:
    result = _invoke(FailingSpace(), ["lint", *flags], real_ctx)

    assert result.exit_code == 1
    assert _rows(result.output) == rows


def test_lint_on_a_terminal_folds_a_pass_to_its_row_and_keeps_a_failure_under_the_gutter(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        ShellSpace().lint()

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert lines[0].rsplit("  ", 1)[0] == "✓ passes      "
    assert lines[1].rsplit("  ", 1)[0] == "✗ fails-longer  exit 3"
    assert [line.strip() for line in lines[2:4]] == [
        f"│ {MARKS.cmd} echo boom; exit 3",
        "│ boom",
    ]
    assert "fine" not in "".join(lines)


def test_lint_verbose_shows_every_step_in_full(tmp_path: Path, terminal: io.StringIO) -> None:
    with context(chdir=tmp_path, dry_run=False, verbosity=1), pytest.raises(typer.Exit):
        ShellSpace().lint()

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert "● passes" in lines
    assert f"{MARKS.cmd} echo fine" in lines
