import io
import signal
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import Context
from bake._typer_compat import ClickException
from bake.cli.common.context import context
from bake.manage.tool_pins import TOOL_PINS
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils._sigterm import sigterm_interrupts
from bake.utils.settings import bake_settings
from bakelib import BaseSpace, LintStep, LintSteps, PythonSpace, RustSpace
from tests.utils.cli import exit_code
from tests.utils.stepped import (
    SteppedSpace,
    commands_ran,
    echo,
    failing,
    invoke,
    lint_steps,
    padded_step_rows,
    plain_text,
)

FORMAT_FAILED = "✗ format-a  exit 3"


class FailingSpace(SteppedSpace):
    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .replace("format-a", run=failing(3))
            .replace("check-a", run=failing(1))
        )


class PlanSpace(SteppedSpace):
    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "pre": LintStep(echo(self, "pre"), tier="fast", at="pre-format", parallel=True),
                    "past-format": LintStep(echo(self, "past"), at="format", machine_lock="rustup"),
                    "anchor": LintStep(
                        echo(self, "anchor"),
                        tier="fast",
                        at="check",
                        after="check-b",
                        interactive=True,
                    ),
                }
            )
        )


class ShellSpace(BaseSpace):
    def _get_lint_steps(self, **_: object) -> LintSteps:
        return lint_steps(
            {
                "passes": LintStep(lambda: self.ctx.run("echo fine"), tier="fast", at="check"),
                "fails-longer": LintStep(
                    lambda: self.ctx.run("echo boom; exit 3"), tier="fast", at="check"
                ),
            }
        )


def _lint_ran(capsys: pytest.CaptureFixture, ctx: Context, **kwargs: Any) -> list[str]:
    with ctx:
        SteppedSpace().lint(**kwargs)
    return commands_ran(capsys.readouterr().err)


def test_lint_prints_a_row_per_step_in_phase_order_and_adds_a_passing_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        SteppedSpace().lint()

    err = capsys.readouterr().err
    assert commands_ran(err) == ["format-a", "check-a", "check-b"]
    assert padded_step_rows(err) == ["✓ format-a", "✓ check-a ", "✓ check-b "]
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert plain_text(entry).startswith("lint  3 passed, 1 not run  ")


def test_lint_keeps_going_after_a_failure_and_exits_1_with_the_failed_steps_in_the_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        FailingSpace().lint()

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert commands_ran(err) == ["check-b"]
    assert padded_step_rows(err) == [
        FORMAT_FAILED,
        "✗ check-a   exit 1",
        "✓ check-b ",
    ]
    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("lint  1 passed, 2 failed, 1 not run  ")
    assert rest == ["  ✗ format-a (exit 3)", "  ✗ check-a (exit 1)"]


def test_lint_slow_adds_the_slow_tier(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    assert _lint_ran(capsys, real_ctx, slow=1) == ["format-a", "check-a", "slow-check", "check-b"]


def test_lint_all_tiers_runs_every_tier(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    assert _lint_ran(capsys, real_ctx, all_tiers=True) == [
        "format-a",
        "check-a",
        "slow-check",
        "check-b",
    ]


def test_lint_cli_takes_all_tiers_and_rejects_it_with_s(real_ctx: Context) -> None:
    every = invoke(SteppedSpace(), ["lint", "-a"], real_ctx)
    both = invoke(SteppedSpace(), ["lint", "--all-tiers", "-s"], real_ctx)

    assert every.exit_code == 0, every.output
    assert commands_ran(every.output) == ["format-a", "check-a", "slow-check", "check-b"]
    assert both.exit_code == 2
    assert commands_ran(both.output) == []


def test_lint_tier_runs_only_that_tier(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    assert _lint_ran(capsys, real_ctx, tier=["slow"]) == ["slow-check"]


def test_lint_include_keeps_the_matching_steps_whatever_their_tier(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _lint_ran(capsys, real_ctx, no_tiers=True, include=["check-a", "slow-check"]) == [
        "check-a",
        "slow-check",
    ]


def test_lint_exclude_drops_the_matching_steps(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _lint_ran(capsys, real_ctx, slow=1, exclude=["check-*", "format-a"]) == ["slow-check"]


EXISTING_STEPS = "Existing steps: check-a, format-a, slow-check, check-b."


@pytest.mark.parametrize("option", ["include", "exclude"])
def test_lint_cli_ends_with_one_error_line_for_a_name_that_matches_no_step(
    option: str, real_ctx: Context
) -> None:
    result = invoke(SteppedSpace(), ["lint", f"--{option}", "chekc-a"], real_ctx)

    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert strip_ansi(result.output).splitlines() == [
        f"{MARKS.fail} --{option} 'chekc-a' matches no step. "
        f"Did you mean 'check-a'? {EXISTING_STEPS}"
    ]
    assert real_ctx.summary.entries == ()


def test_lint_cli_ends_with_one_error_line_for_a_hook_that_names_no_step(
    real_ctx: Context,
) -> None:
    class Misspelt(SteppedSpace):
        def _get_lint_steps(self, **options: object):
            return super()._get_lint_steps(**options).remove("chekc-a")

    result = invoke(Misspelt(), ["lint"], real_ctx)

    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert strip_ansi(result.output).splitlines() == [
        f"{MARKS.fail} No step named 'chekc-a'. Did you mean 'check-a'? {EXISTING_STEPS}"
    ]


def test_lint_counts_no_skipped_step_when_it_keeps_going(real_ctx: Context) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        FailingSpace().lint(exclude=["check-b"])

    [entry] = real_ctx.summary.entries
    assert plain_text(entry).splitlines()[0].startswith("lint  0 passed, 2 failed, 1 not run  ")


def test_lint_fail_fast_stops_at_the_first_failure_and_counts_the_rest_as_skipped(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        FailingSpace().lint(fail_fast=True)

    assert exc_info.value.exit_code == 1
    assert padded_step_rows(capsys.readouterr().err) == [FORMAT_FAILED]
    [entry] = real_ctx.summary.entries
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("lint  0 passed, 1 failed, 2 skipped, 1 not run  ")
    assert rest == ["  ✗ format-a (exit 3)"]


def test_lint_plan_prints_every_step_in_run_order_and_runs_nothing(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        PlanSpace().lint(plan=True, exclude=["check-b"])

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "TIERS  \u25cf fast  \u25cb slow",
        "",
        "PHASE         STEP         TIER  WAITS FOR  LOCK    SELECTED",
        "pre-format    pre          fast  -          -       yes",
        "format        format-a     fast  -          -       yes",
        "              past-format  slow  -          rustup  no",
        "check         check-a      fast  -          -       yes",
        "              slow-check   slow  -          -       no",
        "              check-b      fast  -          -       no",
        "              anchor       fast  check-b    -       yes",
    ]
    assert captured.err == ""
    assert real_ctx.summary.entries == ()


@pytest.mark.usefixtures("log_console")
def test_lint_dry_run_prints_the_steps_and_adds_no_tally(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        SteppedSpace().lint()

    err = capsys.readouterr().err
    assert commands_ran(err) == ["format-a", "check-a", "check-b"]
    assert "● format-a" in strip_ansi(err)
    assert mock_ctx.summary.entries == ()


def test_lint_adds_an_interrupted_tally_on_ctrl_c(real_ctx: Context) -> None:
    def interrupt() -> None:
        raise KeyboardInterrupt

    class Interrupted(SteppedSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            return super()._get_lint_steps(**options).replace("check-a", run=interrupt)

    with real_ctx, pytest.raises(KeyboardInterrupt):
        Interrupted().lint()

    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("lint  1 passed, 1 failed, 1 skipped, 1 not run  ")
    assert first.endswith(" (interrupted)")
    assert rest == ["  ✗ check-a (exit 130)"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_lint_tally_shows_the_exit_code_of_a_sigterm(real_ctx: Context) -> None:
    class Terminated(SteppedSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            steps = super()._get_lint_steps(**options)
            return steps.replace("check-a", run=lambda: signal.raise_signal(signal.SIGTERM))

    with pytest.raises(SystemExit) as exc_info, sigterm_interrupts(), real_ctx:
        Terminated().lint()

    assert exc_info.value.code == 143
    [entry] = real_ctx.summary.entries
    assert plain_text(entry).splitlines()[1:] == ["  ✗ check-a (exit 143)"]


@pytest.mark.parametrize("name", ["format-a", "check-a"])
def test_lint_counts_a_step_that_calls_sys_exit_as_failed_and_keeps_going(
    real_ctx: Context, capsys: pytest.CaptureFixture, name: str
) -> None:
    def exits() -> None:
        sys.exit(4)

    class Exits(SteppedSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            return super()._get_lint_steps(**options).replace(name, run=exits)

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        Exits().lint()

    assert exc_info.value.exit_code == 1
    assert f"{name} (exit 4)" in plain_text(real_ctx.summary.entries[0])
    assert len(commands_ran(capsys.readouterr().err)) == 2


def test_lint_shows_the_error_of_a_step_that_raises_and_keeps_going(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    def broken() -> None:
        raise RuntimeError("no [config] found")

    class Broken(SteppedSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            return super()._get_lint_steps(**options).replace("format-a", run=broken)

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        Broken().lint()

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert "RuntimeError: no [config] found" in strip_ansi(err)
    assert commands_ran(err) == ["check-a", "check-b"]


def test_lint_on_a_terminal_shows_the_error_of_a_step_that_raises_under_its_row(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    def broken() -> None:
        raise RuntimeError("no [config] found")

    class Broken(SteppedSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            return super()._get_lint_steps(**options).replace("format-a", run=broken)

    with real_ctx, pytest.raises(typer.Exit):
        Broken().lint()

    lines = strip_ansi(terminal.getvalue()).splitlines()
    at = next(i for i, line in enumerate(lines) if line.startswith(f"{MARKS.fail} format-a"))
    under = [line.strip() for line in lines[at + 1 :] if line.strip().startswith(MARKS.gutter)]
    assert under[0] == f"{MARKS.gutter} Traceback (most recent call last):"
    assert f"{MARKS.gutter} RuntimeError: no [config] found" in under


def test_lint_shows_a_click_error_of_a_step_without_a_traceback(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    def broken() -> None:
        raise ClickException("no [config] found")

    class Broken(SteppedSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            return super()._get_lint_steps(**options).replace("format-a", run=broken)

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        Broken().lint()

    assert exc_info.value.exit_code == 1
    err = strip_ansi(capsys.readouterr().err)
    assert f"  {MARKS.gutter} Error: no [config] found" in err.splitlines()
    assert "Traceback" not in err


def test_ctrl_c_at_a_prompt_inside_a_step_stops_the_later_steps_without_a_traceback(
    real_ctx: Context, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    class CtrlC(io.StringIO):
        def readline(self, *_: object) -> str:
            raise KeyboardInterrupt

    class Asking(SteppedSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            steps = super()._get_lint_steps(**options)
            return steps.replace("format-a", run=lambda: typer.prompt("Name"), interactive=True)

    monkeypatch.setattr(sys, "stdin", CtrlC())
    with real_ctx, pytest.raises(KeyboardInterrupt):
        Asking().lint()

    err = strip_ansi(capsys.readouterr().err)
    assert commands_ran(err) == []
    assert "Traceback" not in err
    [entry] = real_ctx.summary.entries
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("lint  0 passed, 1 failed, 2 skipped, 1 not run  ")
    assert first.endswith(" (interrupted)")
    assert rest == ["  ✗ format-a (exit 130)"]


def _abort_from_an_error() -> None:
    raise typer.Abort() from ValueError("fake-reason")


@pytest.mark.parametrize(
    ("ask", "stdin", "reason"),
    [
        (lambda: typer.prompt("Name"), "", "Abort"),
        (lambda: typer.confirm("Sure?", abort=True), "n\n", "Abort"),
        (_abort_from_an_error, "", "ValueError: fake-reason"),
    ],
    ids=["closed-stdin", "declined", "from-an-error"],
)
def test_an_abort_that_is_not_ctrl_c_shows_its_reason(
    real_ctx: Context,
    capsys: pytest.CaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    ask: Callable[[], object],
    stdin: str,
    reason: str,
) -> None:
    class Asking(SteppedSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            steps = super()._get_lint_steps(**options)
            return steps.replace("format-a", run=ask, interactive=True)

    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        Asking().lint()

    assert exc_info.value.exit_code == 1
    err = strip_ansi(capsys.readouterr().err)
    assert f"{MARKS.fail} format-a  exit 1" in err
    assert "Traceback" in err
    assert reason in err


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
    result = invoke(
        SteppedSpace(),
        ["lint", "-n", "--include", "check-*", "--include", "slow-*", "--exclude", "check-b"],
        real_ctx,
    )

    assert result.exit_code == 0
    assert commands_ran(result.output) == ["check-a", "slow-check"]


def test_lint_cli_takes_tier_and_plan(real_ctx: Context) -> None:
    result = invoke(SteppedSpace(), ["lint", "--tier", "slow", "--plan"], real_ctx)

    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert lines[0] == "TIERS  \u25cb fast  \u25cf slow"
    assert [line.split() for line in lines[3:]] == [
        ["format", "format-a", "fast", "-", "no"],
        ["check", "check-a", "fast", "-", "no"],
        ["slow-check", "slow", "-", "yes"],
        ["check-b", "fast", "-", "no"],
    ]


def test_lint_cli_rejects_an_unknown_tier(real_ctx: Context) -> None:
    result = invoke(SteppedSpace(), ["lint", "--tier", "medium"], real_ctx)

    assert result.exit_code == 2


@pytest.mark.parametrize(
    ("flags", "rows"),
    [
        ([], [FORMAT_FAILED, "✗ check-a   exit 1", "✓ check-b "]),
        (["--no-fail-fast"], [FORMAT_FAILED, "✗ check-a   exit 1", "✓ check-b "]),
        (["--fail-fast"], [FORMAT_FAILED]),
    ],
)
def test_lint_cli_keeps_going_unless_fail_fast(
    flags: list[str], rows: list[str], real_ctx: Context
) -> None:
    result = invoke(FailingSpace(), ["lint", *flags], real_ctx)

    assert result.exit_code == 1
    assert padded_step_rows(result.output) == rows


def test_lint_on_a_terminal_folds_a_pass_to_its_row_and_keeps_a_failure_under_the_gutter(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        ShellSpace().lint()

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert lines[0] == "check"
    assert lines[1].rsplit("  ", 1)[0] == "✓ passes      "
    assert lines[2].rsplit("  ", 1)[0] == "✗ fails-longer  exit 3"
    assert [line.strip() for line in lines[3:5]] == [
        f"│ {MARKS.cmd} echo boom; exit 3",
        "│ boom",
    ]
    assert "fine" not in "".join(lines)


def test_lint_verbose_shows_every_step_in_full(real_ctx: Context, terminal: io.StringIO) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        ShellSpace().lint(verbose=True)

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert "● passes" in lines
    assert f"{MARKS.cmd} echo fine" in lines


class ParallelShellSpace(BaseSpace):
    def _get_lint_steps(self, **_: object) -> LintSteps:
        return lint_steps(
            {
                name: LintStep(
                    lambda name=name: self.ctx.run(f"echo {name}-said"),
                    tier="fast",
                    at="check",
                    parallel=True,
                )
                for name in ("one", "two")
            }
        )


def test_lint_verbose_unfolds_a_parallel_batch(real_ctx: Context, terminal: io.StringIO) -> None:
    with real_ctx:
        ParallelShellSpace().lint(verbose=True, concurrency=2)

    text = strip_ansi(terminal.getvalue())
    assert f"{MARKS.cmd} echo one-said" in text
    assert f"{MARKS.cmd} echo two-said" in text


def test_global_verbosity_alone_keeps_passing_steps_folded(
    tmp_path: Path, terminal: io.StringIO
) -> None:
    with context(chdir=tmp_path, dry_run=False, verbosity=3), pytest.raises(typer.Exit):
        ShellSpace().lint()

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert lines[0] == "check"
    assert lines[1].rsplit("  ", 1)[0] == "✓ passes      "
    assert "fine" not in "".join(lines)


def test_lint_cli_takes_verbose(real_ctx: Context) -> None:
    result = invoke(ShellSpace(), ["lint", "-v", "--exclude", "fails-longer"], real_ctx)

    assert result.exit_code == 0
    assert f"{MARKS.cmd} echo fine" in strip_ansi(result.output)


OXFMT_FILES = '"**/*.{js,jsx,ts,tsx,css,json,json5,yaml,yml,md,mdx}" "!**/.mise/locks/**"'
OXFMT = f"oxfmt --no-error-on-unmatched-pattern {OXFMT_FILES}"
SORT_MISE = "uv run toml-sort --sort-inline-arrays --sort-table-keys"
SORT_PYPROJECT = "uv run toml-sort --sort-inline-arrays --sort-first=project,dependency-groups"
RUFF = f"uv tool run ruff@{TOOL_PINS['ruff']}"
FORMATTERS = pytest.mark.parametrize(
    ("space", "step", "check_cmd", "fix"),
    [
        (BaseSpace, "uv-lock", "uv lock --check", "uv lock"),
        (BaseSpace, "oxfmt", f"{OXFMT} --check", OXFMT),
        (
            BaseSpace,
            "toml-sort-mise",
            f"{SORT_MISE} --check .mise.toml mise.toml",
            f"{SORT_MISE} --in-place .mise.toml mise.toml",
        ),
        (
            PythonSpace,
            "toml-sort-pyproject",
            f"{SORT_PYPROJECT} --check pyproject.toml",
            f"{SORT_PYPROJECT} --in-place pyproject.toml",
        ),
        (PythonSpace, "ruff-format", f"{RUFF} format --check .", f"{RUFF} format ."),
        (
            PythonSpace,
            "ruff-check",
            f"{RUFF} check --no-fix --no-fix-only --extend-select ERA001 .",
            f"{RUFF} check --fix-only --extend-select ERA001 .",
        ),
        (RustSpace, "cargo-sort", "cargo sort --check --check-format", "cargo sort"),
        (RustSpace, "cargo-fmt", "cargo +nightly fmt -- --check", "cargo +nightly fmt"),
    ],
    ids=lambda value: value if isinstance(value, str) and " " not in value else "",
)


AFTER_A_FIX = "If files changed, run `bake lint` again. Fix by hand what the tool could not fix."


@FORMATTERS
@pytest.mark.parametrize(
    ("check_code", "fix_code", "row"),
    [(0, 0, "✓ {step} "), (1, 0, "✗ {step} exit 1 "), (1, 2, "✗ {step} exit 2 ")],
    ids=["clean", "fixed", "fix-fails"],
)
def test_a_format_step_fixes_and_fails_only_when_its_check_finds_something(
    space: type[BaseSpace],
    step: str,
    check_cmd: str,
    fix: str,
    check_code: int,
    fix_code: int,
    row: str,
    real_ctx: Context,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.chdir(tmp_path)
    for name in (".mise.toml", "mise.toml", "pyproject.toml", "uv.lock"):
        (tmp_path / name).write_text("", encoding="utf-8")
    ran: list[str] = []

    def run(
        _: Context, cmd: str | list[str], *, check: bool = True, **__: object
    ) -> subprocess.CompletedProcess[str]:
        ran.append(cmd if isinstance(cmd, str) else " ".join(cmd))
        code = check_code if ran[-1] == check_cmd else fix_code
        if check and code:
            raise typer.Exit(code)
        return subprocess.CompletedProcess(args=cmd, returncode=code, stdout="", stderr="")

    monkeypatch.setattr(Context, "run", run)

    with real_ctx:
        code = exit_code(lambda: space().lint(no_tiers=True, include=[step]))

    assert code == check_code
    assert ran == ([check_cmd, fix] if check_code else [check_cmd])
    output = " ".join(strip_ansi(capsys.readouterr().err).split())
    assert row.format(step=step) in output
    assert (AFTER_A_FIX in output) is bool(check_code)
