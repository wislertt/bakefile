import _thread
import io
import os
import signal
import sys
import threading
import time
from collections.abc import Callable

import pytest
import typer
from rich.text import Text
from typer.testing import CliRunner

from bake import Context, console
from bake.steps.steps import StepFunction
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils._sigterm import sigterm_interrupts
from bake.utils.settings import ENV__BAKE_CONCURRENCY_BUDGET, bake_settings
from bakelib import BaseSpace, LintStep, LintSteps
from tests.utils.stepped import (
    failing,
    lint_steps,
    padded_step_rows,
)

MEET_SECONDS = 5


def _space(steps: dict[str, LintStep]) -> BaseSpace:
    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return lint_steps(steps)

    return Space()


def _check(run: StepFunction, at: str = "check") -> LintStep:
    return LintStep(run, tier="fast", at=at, parallel=True)


def _alone(run: StepFunction, at: str = "check") -> LintStep:
    return LintStep(run, tier="fast", at=at)


def _meeting(parties: int) -> StepFunction:
    # passes only while every other party is running too
    barrier = threading.Barrier(parties, timeout=MEET_SECONDS)

    def meet() -> None:
        barrier.wait()

    return meet


def _in_turn(*runs: Callable[[], object]) -> StepFunction:
    def run() -> None:
        for each in runs:
            each()

    return run


class _Timeline:
    def __init__(self, peak: int = 1) -> None:
        self.events: list[str] = []
        self.most_at_once = 0
        self._peak = peak
        self._peaked = False
        self._running = 0
        self._lock = threading.Condition()

    def step(self, name: str, seconds: float = 0.05) -> Callable[[], None]:
        def run() -> None:
            with self._lock:
                self.events.append(f"{name} starts")
                self._running += 1
                self.most_at_once = max(self.most_at_once, self._running)
                self._peaked = self._peaked or self._running >= self._peak
                self._lock.notify_all()
                # a sleep alone may not overlap the steps on a slow runner
                self._lock.wait_for(lambda: self._peaked, timeout=MEET_SECONDS)
            time.sleep(seconds)
            with self._lock:
                self.events.append(f"{name} ends")
                self._running -= 1

        return run


def _tally(ctx: Context) -> list[str]:
    [entry] = ctx.summary.entries
    return Text.from_markup(entry.message).plain.splitlines()


def test_lint_runs_neighbouring_parallel_steps_at_the_same_time(real_ctx: Context) -> None:
    meet = _meeting(2)
    with real_ctx:
        _space({"check-a": _check(meet), "check-b": _check(meet)}).lint(concurrency=2)

    assert _tally(real_ctx)[0].startswith("lint  2 passed  ")


def test_lint_concurrency_1_runs_parallel_steps_one_at_a_time(real_ctx: Context) -> None:
    timeline = _Timeline()
    steps = {name: _check(timeline.step(name)) for name in ("a", "b", "c")}
    with real_ctx:
        _space(steps).lint(concurrency=1)

    assert timeline.events == ["a starts", "a ends", "b starts", "b ends", "c starts", "c ends"]


@pytest.mark.parametrize("seconds", [0.05, pytest.param(0.2, marks=pytest.mark.slow)])
def test_lint_concurrency_n_runs_at_most_n_steps_at_once(seconds: float, real_ctx: Context) -> None:
    timeline = _Timeline(peak=2)
    steps = {name: _check(timeline.step(name, seconds)) for name in ("a", "b", "c", "d", "e")}
    with real_ctx:
        _space(steps).lint(concurrency=2)

    assert timeline.most_at_once == 2
    assert _tally(real_ctx)[0].startswith("lint  5 passed  ")


@pytest.mark.parametrize(("cpus", "most_at_once"), [(3, 3), (1, 1), (8, 4)])
def test_lint_concurrency_0_runs_one_step_per_cpu_up_to_the_batch_size(
    cpus: int, most_at_once: int, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "process_cpu_count", lambda: cpus, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: cpus)
    monkeypatch.delenv(ENV__BAKE_CONCURRENCY_BUDGET, raising=False)
    timeline = _Timeline(peak=most_at_once)
    steps = {name: _check(timeline.step(name)) for name in ("a", "b", "c", "d")}
    with real_ctx:
        _space(steps).lint()

    assert timeline.most_at_once == most_at_once


@pytest.mark.parametrize(("concurrency", "most_at_once"), [(0, 2), (3, 3)])
def test_lint_concurrency_0_is_capped_by_the_budget_foreach_gave_and_an_explicit_one_is_not(
    concurrency: int, most_at_once: int, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "process_cpu_count", lambda: 8, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    monkeypatch.setenv(ENV__BAKE_CONCURRENCY_BUDGET, "2")
    timeline = _Timeline(peak=most_at_once)
    steps = {name: _check(timeline.step(name)) for name in ("a", "b", "c", "d")}
    with real_ctx:
        _space(steps).lint(concurrency=concurrency)

    assert timeline.most_at_once == most_at_once


def test_lint_runs_a_step_that_is_not_parallel_alone_between_its_parallel_neighbours(
    real_ctx: Context,
) -> None:
    timeline = _Timeline()
    meet_before, meet_after = _meeting(2), _meeting(2)
    steps = {
        "before-a": _check(_in_turn(meet_before, timeline.step("before-a"))),
        "before-b": _check(_in_turn(meet_before, timeline.step("before-b"))),
        "barrier": _alone(timeline.step("barrier")),
        "after-a": _check(_in_turn(timeline.step("after-a"), meet_after)),
        "after-b": _check(_in_turn(timeline.step("after-b"), meet_after)),
    }
    with real_ctx:
        _space(steps).lint(concurrency=4)

    assert timeline.events[4:6] == ["barrier starts", "barrier ends"]
    assert {event.split()[0] for event in timeline.events[:4]} == {"before-a", "before-b"}
    assert _tally(real_ctx)[0].startswith("lint  5 passed  ")


def test_lint_runs_parallel_steps_of_two_phases_one_phase_after_the_other(
    real_ctx: Context,
) -> None:
    timeline = _Timeline()
    steps = {
        "late": _check(timeline.step("late")),
        "early": _check(timeline.step("early"), at="format"),
    }
    with real_ctx:
        _space(steps).lint(concurrency=4)

    assert timeline.events == ["early starts", "early ends", "late starts", "late ends"]


def test_lint_runs_parallel_steps_with_one_machine_lock_one_at_a_time(real_ctx: Context) -> None:
    timeline = _Timeline()
    steps = {
        name: LintStep(
            timeline.step(name, 0.2), tier="fast", at="check", parallel=True, machine_lock="tool"
        )
        for name in ("a", "b")
    }
    with real_ctx:
        _space(steps).lint(concurrency=2)

    assert timeline.most_at_once == 1
    assert _tally(real_ctx)[0].startswith("lint  2 passed  ")


def test_lint_gives_a_step_on_a_worker_thread_the_command_context(real_ctx: Context) -> None:
    seen: list[Context] = []
    meet = _meeting(2)

    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            see = _check(_in_turn(meet, lambda: seen.append(self.ctx)))
            return lint_steps({"check-a": see, "check-b": see})

    with real_ctx:
        Space().lint(concurrency=2)

    assert seen == [real_ctx, real_ctx]


def test_lint_fail_fast_lets_the_running_steps_of_a_batch_finish_and_starts_no_new_step(
    real_ctx: Context,
) -> None:
    slow_started = threading.Event()
    timeline = _Timeline()

    def fail_once_the_other_runs() -> None:
        assert slow_started.wait(MEET_SECONDS)
        raise typer.Exit(3)

    def slow() -> None:
        slow_started.set()
        timeline.step("slow", 0.2)()

    steps = {
        "fails": _check(fail_once_the_other_runs),
        "slow": _check(slow),
        "never": _check(timeline.step("never")),
        "after-the-batch": _alone(timeline.step("after-the-batch")),
    }
    with real_ctx, pytest.raises(typer.Exit):
        _space(steps).lint(concurrency=2, fail_fast=True)

    assert timeline.events == ["slow starts", "slow ends"]
    first, *rest = _tally(real_ctx)
    assert first.startswith("lint  1 passed, 1 failed, 2 skipped  ")
    assert rest == ["  ✗ fails (exit 3)"]


def test_lint_fail_fast_one_at_a_time_skips_the_rest_of_the_batch(real_ctx: Context) -> None:
    timeline = _Timeline()
    steps = {
        "fails": _check(failing(3)),
        "never": _check(timeline.step("never")),
        "never-either": _check(timeline.step("never-either")),
    }
    with real_ctx, pytest.raises(typer.Exit):
        _space(steps).lint(concurrency=1, fail_fast=True)

    assert timeline.events == []
    first, *rest = _tally(real_ctx)
    assert first.startswith("lint  0 passed, 1 failed, 2 skipped  ")
    assert rest == ["  ✗ fails (exit 3)"]


def test_lint_keeps_going_in_a_batch_and_lists_the_failed_steps_in_plan_order(
    real_ctx: Context,
) -> None:
    steps = {
        "fails-late": _check(_in_turn(lambda: time.sleep(0.1), failing(3))),
        "passes": _check(lambda: None),
        "fails-early": _check(failing(2)),
    }
    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        _space(steps).lint(concurrency=3)

    assert exc_info.value.exit_code == 1
    first, *rest = _tally(real_ctx)
    assert first.startswith("lint  1 passed, 2 failed  ")
    assert rest == ["  ✗ fails-late (exit 3)", "  ✗ fails-early (exit 2)"]


def test_lint_batch_on_a_terminal_is_a_row_per_step_with_a_failure_under_the_gutter(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return lint_steps(
                {
                    "passes": _check(lambda: self.ctx.run("echo fine")),
                    "fails-longer": _check(lambda: self.ctx.run("echo boom; exit 3")),
                    "alone": _alone(lambda: self.ctx.run("echo alone")),
                }
            )

    with real_ctx, pytest.raises(typer.Exit):
        Space().lint(concurrency=2)

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert sorted(padded_step_rows(terminal.getvalue())) == sorted(
        ["✓ passes      ", "✗ fails-longer  exit 3", "✓ alone       "]
    )
    failed_at = next(i for i, line in enumerate(lines) if line.startswith("✗ fails-longer"))
    assert [line.strip().rsplit("  ", 1)[0] for line in lines[failed_at + 1 : failed_at + 4]] == [
        f"│ {MARKS.cmd} echo boom; exit 3",
        "│ boom",
        "│ ✗ echo boom; exit 3  exit 3",
    ]
    assert "fine" not in "".join(lines)


def test_lint_batch_in_a_log_prints_each_step_whole_and_in_plan_order(
    real_ctx: Context, capfd: pytest.CaptureFixture[str]
) -> None:
    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return lint_steps(
                {
                    "slow": _check(lambda: self.ctx.run("sleep 0.3; echo from-slow")),
                    "quick": _check(lambda: self.ctx.run("echo from-quick")),
                }
            )

    with real_ctx:
        Space().lint(concurrency=2)

    lines = [line for line in strip_ansi(capfd.readouterr().err).splitlines() if line]
    assert [line.rsplit("  ", 1)[0] if line[0] in "✓✗" else line for line in lines] == [
        "check",
        "● slow",
        f"{MARKS.cmd} sleep 0.3; echo from-slow",
        "from-slow",
        # the step's row reports the commands that passed
        "✓ slow ",
        "● quick",
        f"{MARKS.cmd} echo from-quick",
        "from-quick",
        "✓ quick",
    ]


def test_lint_batch_opens_a_group_per_step_in_github_actions(
    real_ctx: Context, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    meet = _meeting(2)
    with real_ctx:
        _space({"check-a": _check(meet), "check-b": _check(meet)}).lint(concurrency=2)

    lines = strip_ansi(capsys.readouterr().err).splitlines()
    assert [line for line in lines if line.startswith("::")] == [
        "::group::check-a",
        "::endgroup::",
        "::group::check-b",
        "::endgroup::",
    ]


@pytest.mark.parametrize("make_step", [_alone, _check], ids=["alone", "in-a-batch"])
def test_lint_keeps_success_and_info_in_the_row_and_prints_warning_and_error_loose(
    make_step: Callable[..., LintStep], real_ctx: Context, terminal: io.StringIO
) -> None:
    def talk(fate: str, code: int) -> Callable[[], None]:
        def run() -> None:
            console.success(f"{fate} success")
            console.info(f"{fate} info")
            console.warning(f"{fate} warning")
            console.error(f"{fate} error")
            if code:
                raise typer.Exit(code)

        return run

    steps = {"passes": make_step(talk("passing", 0)), "fails": make_step(talk("failing", 1))}
    with real_ctx, pytest.raises(typer.Exit):
        _space(steps).lint(concurrency=2)

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert "passing success" not in "\n".join(lines)
    assert "passing info" not in "\n".join(lines)
    for loose in ("! passing warning", "✗ passing error", "! failing warning", "✗ failing error"):
        assert loose in lines
    failed_at = next(i for i, line in enumerate(lines) if line.startswith("✗ fails "))
    assert [line.strip() for line in lines[failed_at + 1 : failed_at + 3]] == [
        "│ ✓ failing success",
        "│ ● failing info",
    ]
    assert max(lines.index("! passing warning"), lines.index("✗ passing error")) < next(
        i for i, line in enumerate(lines) if line.startswith("✓ passes")
    )


@pytest.mark.usefixtures("log_console")
def test_lint_dry_run_prints_parallel_steps_in_plan_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return lint_steps(
                {
                    name: _check(lambda name=name: self.ctx.run(f"echo {name}"))
                    for name in ("a", "b", "c")
                }
            )

    with mock_ctx:
        Space().lint(concurrency=3)

    echo = f"{MARKS.cmd} echo "
    lines = strip_ansi(capsys.readouterr().err).splitlines()
    assert [line for line in lines if line.startswith((echo, "●"))] == [
        "● a",
        f"{echo}a",
        "● b",
        f"{echo}b",
        "● c",
        f"{echo}c",
    ]


@pytest.mark.usefixtures("default_sigint")
def test_lint_ctrl_c_in_a_batch_ends_its_commands_and_adds_an_interrupted_tally(
    real_ctx: Context, capfd: pytest.CaptureFixture[str]
) -> None:
    _ = capfd
    both_run = _meeting(2)

    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            def interrupt() -> None:
                both_run()
                _thread.interrupt_main()
                self.ctx.run("sleep 30")

            def sleep() -> None:
                both_run()
                self.ctx.run("sleep 30")

            return lint_steps(
                {
                    "interrupts": _check(interrupt),
                    "sleeps": _check(sleep),
                    "after": _alone(lambda: None),
                }
            )

    t0 = time.monotonic()
    with real_ctx, pytest.raises(KeyboardInterrupt):
        Space().lint(concurrency=2)

    assert time.monotonic() - t0 < 10
    first, *rest = _tally(real_ctx)
    assert first.startswith("lint  0 passed, 2 failed, 1 skipped  ")
    assert first.endswith(" (interrupted)")
    assert rest == ["  ✗ interrupts (exit 130)", "  ✗ sleeps (exit 130)"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_lint_sigterm_in_a_batch_shows_its_exit_code_for_each_running_step(
    real_ctx: Context, capfd: pytest.CaptureFixture[str]
) -> None:
    _ = capfd
    both_run = _meeting(2)

    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            def terminate() -> None:
                both_run()
                os.kill(os.getpid(), signal.SIGTERM)
                self.ctx.run("sleep 30")

            def sleep() -> None:
                both_run()
                self.ctx.run("sleep 30")

            return lint_steps({"terminates": _check(terminate), "sleeps": _check(sleep)})

    with pytest.raises(SystemExit) as exc_info, sigterm_interrupts(), real_ctx:
        Space().lint(concurrency=2)

    assert exc_info.value.code == 143
    _, *rest = _tally(real_ctx)
    assert rest == ["  ✗ terminates (exit 143)", "  ✗ sleeps (exit 143)"]


def test_lint_cli_takes_concurrency_and_plans_the_same_order_with_it(real_ctx: Context) -> None:
    timeline = _Timeline()
    space = _space(
        {
            "check-a": _check(timeline.step("check-a")),
            "format": _alone(timeline.step("format"), at="format"),
            "check-b": _check(timeline.step("check-b")),
        }
    )

    plain = CliRunner().invoke(space._app, ["lint", "--plan"], obj=real_ctx.obj)
    serial = CliRunner().invoke(space._app, ["lint", "--plan", "-c", "1"], obj=real_ctx.obj)
    ran = CliRunner().invoke(space._app, ["lint", "--concurrency", "1"], obj=real_ctx.obj)

    assert plain.exit_code == serial.exit_code == ran.exit_code == 0
    assert plain.output == serial.output
    assert [line.split()[-4] for line in plain.output.splitlines()[3:]] == [
        "format",
        "check-a",
        "check-b",
    ]
    assert timeline.events[::2] == ["format starts", "check-a starts", "check-b starts"]


def test_lint_cli_rejects_a_negative_concurrency(real_ctx: Context) -> None:
    result = CliRunner().invoke(_space({})._app, ["lint", "-c", "-1"], obj=real_ctx.obj)

    assert result.exit_code == 2
