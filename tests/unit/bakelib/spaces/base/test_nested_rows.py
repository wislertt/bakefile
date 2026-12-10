import importlib
import io
from typing import ClassVar

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run.batch import CliTask, ParallelCliTaskRunner, SequentialCliTaskRunner
from bake.ui.run.step import StepWindow, current_step
from bakelib import BaseSpace, LintStep, LintSteps
from tests.utils.stepped import lint_steps

batch_module = importlib.import_module("bake.ui.run.batch")

LONG = "examples/python-package"


class NestingSpace(BaseSpace):
    sequential: ClassVar[bool] = False
    window: ClassVar[StepWindow | None] = None

    def _nest(self) -> None:
        step = current_step()
        assert step is not None
        type(self).window = step.window if isinstance(step.window, StepWindow) else None
        tasks = [CliTask(LONG, ["first"]), CliTask("b", ["second"])]
        if self.sequential:
            SequentialCliTaskRunner(tasks, show_summary=False).run()
        else:
            ParallelCliTaskRunner(tasks, max_workers=1, show_summary=False).run()

    def _get_lint_steps(self, **_: object) -> LintSteps:
        return lint_steps(
            {
                "short": LintStep(lambda: None, tier="fast", at="check"),
                "nests": LintStep(self._nest, tier="fast", at="check"),
                "after": LintStep(lambda: None, tier="fast", at="check"),
            }
        )


@pytest.fixture
def frames(monkeypatch: pytest.MonkeyPatch) -> tuple[NestingSpace, list[list[str]]]:
    monkeypatch.setattr(NestingSpace, "sequential", False)
    monkeypatch.setattr(NestingSpace, "window", None)
    space = NestingSpace()
    seen: list[list[str]] = []

    def run_lines(cmd: list[str], **_: object) -> int:
        if cmd == ["second"] and space.window is not None:
            seen.append([line.plain for line in space.window.frame(100, 40)])
        return 0

    monkeypatch.setattr(batch_module, "run_lines", run_lines)
    return space, seen


def _rows(text: str) -> list[str]:
    return [line for line in strip_ansi(text).splitlines() if line.strip()]


def test_on_a_terminal_the_step_row_prints_above_its_nested_rows(
    real_ctx: Context, terminal: io.StringIO, frames: tuple[NestingSpace, list[list[str]]]
) -> None:
    space, _ = frames

    with real_ctx:
        space.lint()

    rows = _rows(terminal.getvalue())
    assert [row.split()[:2] for row in rows] == [
        ["check"],
        [MARKS.ok, "short"],
        [MARKS.ok, "nests"],
        [MARKS.ok, LONG],
        [MARKS.ok, "b"],
        [MARKS.ok, "after"],
    ]
    assert rows[3].startswith("  ") and rows[4].startswith("  ")


def test_a_nested_row_wider_than_the_plan_moves_the_time_of_its_step_and_the_rows_after(
    real_ctx: Context, terminal: io.StringIO, frames: tuple[NestingSpace, list[list[str]]]
) -> None:
    space, _ = frames

    with real_ctx:
        space.lint()

    phase, short, *rest = _rows(terminal.getvalue())
    assert phase == "check"
    # a row printed before the wider one cannot move
    assert len(short) == len(f"{MARKS.ok} short  0.0s")
    assert {len(row) for row in rest} == {len(f"  {MARKS.ok} {LONG}  0.0s")}


def test_while_it_runs_the_finished_nested_rows_show_under_the_step_row(
    real_ctx: Context, terminal: io.StringIO, frames: tuple[NestingSpace, list[list[str]]]
) -> None:
    _ = terminal
    space, seen = frames

    with real_ctx:
        space.lint()

    [frame] = seen
    assert [line.split()[1] for line in frame] == ["nests", LONG, "b"]
    assert frame[1].lstrip().startswith(MARKS.ok)


def test_a_sequential_batch_in_a_step_row_runs_captured_under_it(
    real_ctx: Context,
    terminal: io.StringIO,
    frames: tuple[NestingSpace, list[list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    space, seen = frames
    monkeypatch.setattr(NestingSpace, "sequential", True)

    with real_ctx:
        space.lint()

    phase, *rows = _rows(terminal.getvalue())
    assert phase == "check"
    assert [row.split()[1] for row in rows] == [
        "short",
        "nests",
        LONG,
        "b",
        "after",
    ]
    assert len(seen) == 1


def test_in_a_log_the_step_and_the_rows_after_line_up_with_a_wider_nested_row(
    real_ctx: Context,
    capsys: pytest.CaptureFixture,
    frames: tuple[NestingSpace, list[list[str]]],
) -> None:
    space, _ = frames

    with real_ctx:
        space.lint()

    rows = [row for row in _rows(capsys.readouterr().err) if MARKS.ok in row]
    by_name = {row.split()[1]: row for row in rows}
    width = len(f"  {MARKS.ok} {LONG}  0.0s")
    assert {len(by_name[name]) for name in ("nests", LONG, "b", "after")} == {width}


def test_a_failed_nested_row_keeps_its_output_under_the_step_row(
    real_ctx: Context, terminal: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    def run_lines(cmd: list[str], *, on_line, **_: object) -> int:
        if cmd == ["first"]:
            on_line("why it failed")
            return 2
        return 0

    monkeypatch.setattr(batch_module, "run_lines", run_lines)

    with real_ctx, pytest.raises(typer.Exit):
        NestingSpace().lint()

    rows = _rows(terminal.getvalue())
    assert [row.split()[:2] for row in rows[:5]] == [
        ["check"],
        [MARKS.ok, "short"],
        [MARKS.fail, "nests"],
        [MARKS.fail, LONG],
        [MARKS.gutter, "why"],
    ]
    assert rows[4].endswith("why it failed")


class DeclaringSpace(NestingSpace):
    def _get_lint_steps(self, **options: object) -> LintSteps:
        return super()._get_lint_steps(**options).replace("nests", nested_rows=(LONG, "b"))


def test_a_step_that_names_its_nested_rows_lines_up_every_row_of_the_run(
    real_ctx: Context, terminal: io.StringIO, frames: tuple[NestingSpace, list[list[str]]]
) -> None:
    _ = frames

    with real_ctx:
        DeclaringSpace().lint()

    phase, *rows = _rows(terminal.getvalue())
    assert phase == "check"
    assert [row.split()[1] for row in rows] == ["short", "nests", LONG, "b", "after"]
    assert {len(row) for row in rows} == {len(f"  {MARKS.ok} {LONG}  0.0s")}
