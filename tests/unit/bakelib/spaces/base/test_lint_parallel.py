import _thread
import importlib
import io
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
import typer
from rich.text import Text
from typer.testing import CliRunner

from bake import Context, console
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib import BaseSpace, LintStage, LintStep, LintSteps
from bakelib.spaces.base.steps import Steps

step_module = importlib.import_module("bake.ui.run.step")
step_batch_module = importlib.import_module("bake.ui.run.step_batch")

MEET_SECONDS = 5


@pytest.fixture
def real_ctx(tmp_path: Path) -> Context:
    return context(chdir=tmp_path, dry_run=False)


class _NoLive:
    def __init__(self, _frame: object) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> io.StringIO:
    # an interactive terminal, where steps fold to rows; capfd swallows the commands' own output
    _ = capfd
    buf = io.StringIO()
    tty = console.Console(
        file=buf, force_terminal=True, color_system="standard", width=100, legacy_windows=False
    )
    monkeypatch.setattr(console, "err", tty)
    monkeypatch.setattr(console.err, "is_interactive", True)
    monkeypatch.setattr(step_module, "_make_live", _NoLive)
    monkeypatch.setattr(step_batch_module, "_make_live", _NoLive)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return buf


def _space(steps: dict[str, LintStep]) -> BaseSpace:
    class Space(BaseSpace):
        def _get_lint_steps(self) -> LintSteps:
            return Steps(steps)

    return Space()


def _check(run: Callable[[], object], priority: int | None = None) -> LintStep:
    return LintStep(run, tier="fast", parallel=True, priority=priority)


def _alone(run: Callable[[], object], priority: int | None = None) -> LintStep:
    return LintStep(run, tier="fast", priority=priority)


def _meeting(parties: int) -> Callable[[], object]:
    # passes only while every other party is running too
    barrier = threading.Barrier(parties, timeout=MEET_SECONDS)
    return lambda: barrier.wait()


class _Timeline:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.most_at_once = 0
        self._running = 0
        self._lock = threading.Lock()

    def step(self, name: str, seconds: float = 0.05) -> Callable[[], None]:
        def run() -> None:
            with self._lock:
                self.events.append(f"{name} starts")
                self._running += 1
                self.most_at_once = max(self.most_at_once, self._running)
            time.sleep(seconds)
            with self._lock:
                self.events.append(f"{name} ends")
                self._running -= 1

        return run


def _fail(code: int) -> Callable[[], None]:
    def run() -> None:
        raise typer.Exit(code)

    return run


def _tally(ctx: Context) -> list[str]:
    [entry] = ctx.summary.entries
    return Text.from_markup(entry.message).plain.splitlines()


def _rows(text: str) -> list[str]:
    return [
        line.rsplit("  ", 1)[0]
        for line in strip_ansi(text).splitlines()
        if line.startswith(("✓", "✗"))
    ]


def test_lint_runs_neighbouring_parallel_steps_at_the_same_time(real_ctx: Context) -> None:
    meet = _meeting(2)
    with real_ctx:
        _space({"check-a": _check(meet), "check-b": _check(meet)}).lint(concurrency=2)

    assert _tally(real_ctx)[0].startswith("lint  2 passed in ")


def test_lint_concurrency_1_runs_parallel_steps_one_at_a_time(real_ctx: Context) -> None:
    timeline = _Timeline()
    steps = {name: _check(timeline.step(name)) for name in ("a", "b", "c")}
    with real_ctx:
        _space(steps).lint(concurrency=1)

    assert timeline.events == ["a starts", "a ends", "b starts", "b ends", "c starts", "c ends"]


def test_lint_concurrency_n_runs_at_most_n_steps_at_once(real_ctx: Context) -> None:
    timeline = _Timeline()
    steps = {name: _check(timeline.step(name, 0.2)) for name in ("a", "b", "c", "d", "e")}
    with real_ctx:
        _space(steps).lint(concurrency=2)

    assert timeline.most_at_once == 2
    assert _tally(real_ctx)[0].startswith("lint  5 passed in ")


@pytest.mark.parametrize(("cpus", "most_at_once"), [(3, 3), (1, 1), (8, 4)])
def test_lint_concurrency_0_runs_one_step_per_cpu_up_to_the_batch_size(
    cpus: int, most_at_once: int, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "process_cpu_count", lambda: cpus, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: cpus)
    monkeypatch.delenv("_BAKE_CONCURRENCY_BUDGET", raising=False)
    timeline = _Timeline()
    steps = {name: _check(timeline.step(name, 0.2)) for name in ("a", "b", "c", "d")}
    with real_ctx:
        _space(steps).lint()

    assert timeline.most_at_once == most_at_once


@pytest.mark.parametrize(("concurrency", "most_at_once"), [(0, 2), (3, 3)])
def test_lint_concurrency_0_is_capped_by_the_budget_foreach_gave_and_an_explicit_one_is_not(
    concurrency: int, most_at_once: int, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "process_cpu_count", lambda: 8, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    monkeypatch.setenv("_BAKE_CONCURRENCY_BUDGET", "2")
    timeline = _Timeline()
    steps = {name: _check(timeline.step(name, 0.2)) for name in ("a", "b", "c", "d")}
    with real_ctx:
        _space(steps).lint(concurrency=concurrency)

    assert timeline.most_at_once == most_at_once


def test_lint_runs_a_step_that_is_not_parallel_alone_between_its_parallel_neighbours(
    real_ctx: Context,
) -> None:
    timeline = _Timeline()
    meet_before, meet_after = _meeting(2), _meeting(2)
    steps = {
        "before-a": _check(lambda: (meet_before(), timeline.step("before-a")())),
        "before-b": _check(lambda: (meet_before(), timeline.step("before-b")())),
        "barrier": _alone(timeline.step("barrier")),
        "after-a": _check(lambda: (timeline.step("after-a")(), meet_after())),
        "after-b": _check(lambda: (timeline.step("after-b")(), meet_after())),
    }
    with real_ctx:
        _space(steps).lint(concurrency=4)

    assert timeline.events[4:6] == ["barrier starts", "barrier ends"]
    assert {event.split()[0] for event in timeline.events[:4]} == {"before-a", "before-b"}
    assert _tally(real_ctx)[0].startswith("lint  5 passed in ")


def test_lint_runs_parallel_steps_of_two_priorities_one_priority_after_the_other(
    real_ctx: Context,
) -> None:
    timeline = _Timeline()
    steps = {
        "late": _check(timeline.step("late")),
        "early": _check(timeline.step("early"), priority=LintStage.CHECK - 5),
    }
    with real_ctx:
        _space(steps).lint(concurrency=4)

    assert timeline.events == ["early starts", "early ends", "late starts", "late ends"]


def test_lint_runs_parallel_steps_with_one_machine_lock_one_at_a_time(real_ctx: Context) -> None:
    timeline = _Timeline()
    steps = {
        name: LintStep(timeline.step(name, 0.2), tier="fast", parallel=True, machine_lock="tool")
        for name in ("a", "b")
    }
    with real_ctx:
        _space(steps).lint(concurrency=2)

    assert timeline.most_at_once == 1
    assert _tally(real_ctx)[0].startswith("lint  2 passed in ")


def test_lint_gives_a_step_on_a_worker_thread_the_command_context(real_ctx: Context) -> None:
    seen: list[Context] = []
    meet = _meeting(2)

    class Space(BaseSpace):
        def _get_lint_steps(self) -> LintSteps:
            see = _check(lambda: (meet(), seen.append(self.ctx)))
            return Steps({"check-a": see, "check-b": see})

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
        "later-stage": _alone(timeline.step("later-stage"), priority=LintStage.CHECK + 5),
    }
    with real_ctx, pytest.raises(typer.Exit):
        _space(steps).lint(concurrency=2, fail_fast=True)

    assert timeline.events == ["slow starts", "slow ends"]
    first, *rest = _tally(real_ctx)
    assert first.startswith("lint  1 passed, 1 failed, 2 skipped in ")
    assert rest == ["  ✗ fails (exit 3)"]


def test_lint_keeps_going_in_a_batch_and_lists_the_failed_steps_in_plan_order(
    real_ctx: Context,
) -> None:
    steps = {
        "fails-late": _check(lambda: (time.sleep(0.1), _fail(3)())),
        "passes": _check(lambda: None),
        "fails-early": _check(_fail(2)),
    }
    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        _space(steps).lint(concurrency=3)

    assert exc_info.value.exit_code == 1
    first, *rest = _tally(real_ctx)
    assert first.startswith("lint  1 passed, 2 failed in ")
    assert rest == ["  ✗ fails-late (exit 3)", "  ✗ fails-early (exit 2)"]


def test_lint_batch_on_a_terminal_is_a_row_per_step_with_a_failure_under_the_gutter(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    class Space(BaseSpace):
        def _get_lint_steps(self) -> LintSteps:
            return Steps(
                {
                    "passes": _check(lambda: self.ctx.run("echo fine")),
                    "fails-longer": _check(lambda: self.ctx.run("echo boom; exit 3")),
                    "alone": _alone(lambda: self.ctx.run("echo alone"), priority=40),
                }
            )

    with real_ctx, pytest.raises(typer.Exit):
        Space().lint(concurrency=2)

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert sorted(_rows(terminal.getvalue())) == sorted(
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
    real_ctx: Context, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # FORCE_COLOR, which bake sets for the commands it runs, makes the console interactive
    monkeypatch.setattr(console.err, "is_interactive", False)

    class Space(BaseSpace):
        def _get_lint_steps(self) -> LintSteps:
            return Steps(
                {
                    "slow": _check(lambda: self.ctx.run("sleep 0.3; echo from-slow")),
                    "quick": _check(lambda: self.ctx.run("echo from-quick")),
                }
            )

    with real_ctx:
        Space().lint(concurrency=2)

    lines = [line for line in strip_ansi(capfd.readouterr().err).splitlines() if line]
    assert [line.rsplit("  ", 1)[0] if line[0] in "✓✗" else line for line in lines] == [
        "● slow",
        f"{MARKS.cmd} sleep 0.3; echo from-slow",
        "from-slow",
        "✓ sleep 0.3; echo from-slow",
        "✓ slow ",
        "● quick",
        f"{MARKS.cmd} echo from-quick",
        "from-quick",
        "✓ echo from-quick",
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
        "│ failing info",
    ]
    assert max(lines.index("! passing warning"), lines.index("✗ passing error")) < next(
        i for i, line in enumerate(lines) if line.startswith("✓ passes")
    )


def test_lint_dry_run_prints_parallel_steps_in_plan_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class Space(BaseSpace):
        def _get_lint_steps(self) -> LintSteps:
            return Steps(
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


def test_lint_ctrl_c_in_a_batch_ends_its_commands_and_adds_an_interrupted_tally(
    real_ctx: Context, capfd: pytest.CaptureFixture[str]
) -> None:
    _ = capfd
    both_run = _meeting(2)

    class Space(BaseSpace):
        def _get_lint_steps(self) -> LintSteps:
            def interrupt() -> None:
                both_run()
                _thread.interrupt_main()
                self.ctx.run("sleep 30")

            def sleep() -> None:
                both_run()
                self.ctx.run("sleep 30")

            return Steps(
                {
                    "interrupts": _check(interrupt),
                    "sleeps": _check(sleep),
                    "after": _alone(lambda: None, priority=LintStage.CHECK + 5),
                }
            )

    t0 = time.monotonic()
    with real_ctx, pytest.raises(KeyboardInterrupt):
        Space().lint(concurrency=2)

    assert time.monotonic() - t0 < 10
    first, *rest = _tally(real_ctx)
    assert first.startswith("lint  0 passed, 2 failed, 1 skipped in ")
    assert first.endswith(" (interrupted)")
    assert rest == ["  ✗ interrupts (exit 130)", "  ✗ sleeps (exit 130)"]


def test_lint_cli_takes_concurrency_and_plans_the_same_order_with_it(real_ctx: Context) -> None:
    timeline = _Timeline()
    space = _space(
        {
            "check-a": _check(timeline.step("check-a")),
            "format": _alone(timeline.step("format"), priority=LintStage.FORMAT),
            "check-b": _check(timeline.step("check-b")),
        }
    )

    plain = CliRunner().invoke(space._app, ["lint", "--plan"], obj=real_ctx.obj)
    serial = CliRunner().invoke(space._app, ["lint", "--plan", "-c", "1"], obj=real_ctx.obj)
    ran = CliRunner().invoke(space._app, ["lint", "--concurrency", "1"], obj=real_ctx.obj)

    assert plain.exit_code == serial.exit_code == ran.exit_code == 0
    assert plain.output == serial.output
    assert [line.split()[0] for line in plain.output.splitlines()[1:]] == [
        "format",
        "check-a",
        "check-b",
    ]
    assert timeline.events[::2] == ["format starts", "check-a starts", "check-b starts"]


def test_lint_cli_rejects_a_negative_concurrency(real_ctx: Context) -> None:
    result = CliRunner().invoke(_space({})._app, ["lint", "-c", "-1"], obj=real_ctx.obj)

    assert result.exit_code == 2
