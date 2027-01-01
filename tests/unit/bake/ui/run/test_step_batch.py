import importlib
import io
import re
import signal
import sys
import time
from contextlib import nullcontext
from functools import partial
from pathlib import Path

import pytest
import typer

from bake.ui import console, run
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import RunError, workers
from bake.ui.run.batch import CliTask, ParallelCliTaskRunner
from bake.ui.run.step import Window, current_step
from bake.ui.run.step_batch import StepBatch
from bake.utils.settings import bake_settings
from tests.utils.interrupt import sigterm_bake_while_it_runs, wait_until

step_module = importlib.import_module("bake.ui.run.step")
step_batch_module = importlib.import_module("bake.ui.run.step_batch")
TIME = r"\d+\.\ds"
_SLEEP_THEN_SAY_SLEPT = [sys.executable, "-c", "import time; time.sleep(30); print('slept')"]


class _NoLive:
    def __init__(self, _frame: object) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


@pytest.fixture
def err(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> io.StringIO:
    # the commands' own output goes to the real fds, which capfd swallows
    _ = capfd
    buf = io.StringIO()
    tty = console.Console(
        file=buf,
        force_terminal=True,
        force_interactive=False,
        color_system="standard",
        no_color=False,
        width=100,
        legacy_windows=False,
    )
    monkeypatch.setattr(console, "err", tty)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return buf


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch, err: io.StringIO) -> io.StringIO:
    monkeypatch.setattr(console.err, "is_interactive", True)
    monkeypatch.setattr(step_module, "_make_live", _NoLive)
    monkeypatch.setattr(step_batch_module, "_make_live", _NoLive)
    return err


def current_step_window() -> Window:
    row = current_step()
    assert row is not None and row.window is not None
    return row.window


def _lines(buf: io.StringIO) -> list[str]:
    return strip_ansi(buf.getvalue()).splitlines()


def _run_together(batch: StepBatch, commands: dict[str, str]) -> None:
    def work(name: str, command: str) -> None:
        fails = pytest.raises(RunError) if "exit" in command else nullcontext()
        with fails, batch.step(name):
            run(command)

    batch.run([partial(work, *item) for item in commands.items()], len(commands))


class TestStepBatch:
    def test_collapsed_batch_prints_a_padded_row_per_step_and_hides_passing_output(
        self, live: io.StringIO
    ) -> None:
        _run_together(
            StepBatch(["a", "b"], collapse=True, name_width=6),
            {"a": "echo from-a", "b": "echo from-b"},
        )

        lines = sorted(_lines(live))
        assert re.fullmatch(rf"{MARKS.ok} a       {TIME}", lines[0])
        assert re.fullmatch(rf"{MARKS.ok} b       {TIME}", lines[1])
        assert len(lines) == 2

    def test_while_steps_run_together_each_row_shows_its_latest_lines_under_it(
        self, live: io.StringIO, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = live
        frames: list[object] = []
        monkeypatch.setattr(
            step_batch_module, "_make_live", lambda frame: frames.append(frame) or _NoLive(frame)
        )
        screen = io.StringIO()
        seen: list[str] = []

        def in_a() -> None:
            with batch.step("a"):
                window = current_step_window()
                for number in range(5):
                    window.wrote(f"a line {number}")
                with batch.step("b"):
                    current_step_window().wrote("b line")
                    console.Console(file=screen, width=80, height=24).print(frames[0])
                    seen.extend(screen.getvalue().splitlines())

        batch = StepBatch(["a", "b"], collapse=True)
        batch.run([in_a], 1)

        assert [line.split()[1:] for line in seen] == [
            ["a", "0.0s"],
            ["a", "line", "2"],
            ["a", "line", "3"],
            ["a", "line", "4"],
            ["b", "0.0s"],
            ["b", "line"],
        ]

    def test_collapsed_batch_keeps_a_failed_step_record_under_the_gutter(
        self, live: io.StringIO
    ) -> None:
        _run_together(
            StepBatch(["a", "b"], collapse=True),
            {"a": "true; echo boom; exit 3", "b": "echo from-b"},
        )

        lines = _lines(live)
        at = next(i for i, line in enumerate(lines) if line.startswith(f"{MARKS.fail} a"))
        assert re.fullmatch(rf"{MARKS.fail} a  exit 3  {TIME}", lines[at])
        assert lines[at + 1 : at + 3] == [
            f"  {MARKS.gutter} {MARKS.cmd} true; echo boom; exit 3",
            f"  {MARKS.gutter} boom",
        ]
        assert "from-b" not in live.getvalue()

    def test_batch_without_a_live_area_prints_each_step_as_a_block_in_the_given_order(
        self, err: io.StringIO
    ) -> None:
        _run_together(
            StepBatch(["a", "b"], collapse=True),
            {"b": "echo from-b", "a": "sleep 0.2; echo from-a"},
        )

        lines = _lines(err)
        assert lines[:3] == [f"{MARKS.start} a", f"{MARKS.cmd} sleep 0.2; echo from-a", "from-a"]
        # the step's row reports the command that passed
        assert re.fullmatch(rf"{MARKS.ok} a  {TIME}", lines[3])
        assert lines[4:7] == [f"{MARKS.start} b", f"{MARKS.cmd} echo from-b", "from-b"]
        assert re.fullmatch(rf"{MARKS.ok} b  {TIME}", lines[7])

    def test_batch_leaves_no_trace_of_a_quiet_command_that_may_fail(self, err: io.StringIO) -> None:
        def work(name: str) -> None:
            with batch.step(name):
                run("exit 1", check=False, echo=False, capture_output=True, stream=False)

        batch = StepBatch(["a", "b"], collapse=True)
        batch.run([partial(work, "a"), partial(work, "b")], 2)

        lines = _lines(err)
        assert lines[0] == f"{MARKS.start} a"
        assert re.fullmatch(rf"{MARKS.ok} a  {TIME}", lines[1])
        assert lines[2] == f"{MARKS.start} b"
        assert re.fullmatch(rf"{MARKS.ok} b  {TIME}", lines[3])
        assert len(lines) == 4

    def test_verbose_batch_leaves_a_passing_command_without_a_result_line(
        self, err: io.StringIO
    ) -> None:
        _run_together(
            StepBatch(["a", "b"], collapse=False), {"a": "echo from-a", "b": "echo from-b"}
        )

        lines = _lines(err)
        assert lines[:3] == [f"{MARKS.start} a", f"{MARKS.cmd} echo from-a", "from-a"]
        assert re.fullmatch(rf"{MARKS.ok} a  {TIME}", lines[3])
        assert lines[4:7] == [f"{MARKS.start} b", f"{MARKS.cmd} echo from-b", "from-b"]
        assert re.fullmatch(rf"{MARKS.ok} b  {TIME}", lines[7])
        assert len(lines) == 8

    def test_verbose_batch_on_a_terminal_leaves_a_passing_command_without_a_result_line(
        self, live: io.StringIO
    ) -> None:
        _run_together(StepBatch(["a"], collapse=False), {"a": "echo from-a"})

        lines = _lines(live)
        assert lines[:3] == [f"{MARKS.start} a", f"{MARKS.cmd} echo from-a", "from-a"]
        assert re.fullmatch(rf"{MARKS.ok} a  {TIME}", lines[3])
        assert len(lines) == 4

    def test_batch_inside_a_collapsing_step_keeps_its_rows_under_that_step(
        self, live: io.StringIO
    ) -> None:
        with pytest.raises(typer.Exit), console.step("Outer", collapse=True):
            _run_together(StepBatch(["a", "b"], collapse=True), {"a": "echo from-a", "b": "exit 3"})
            raise typer.Exit(1)

        lines = _lines(live)
        assert re.fullmatch(rf"{MARKS.fail} Outer  exit 1  {TIME}", lines[0])
        # rows keep the order they end in, which the threads decide
        rows = sorted(
            line for line in lines[1:] if line.startswith((f"  {MARKS.ok}", f"  {MARKS.fail}"))
        )
        assert re.fullmatch(rf"  {MARKS.ok} a  {TIME}", rows[0])
        assert re.fullmatch(rf"  {MARKS.fail} b  exit 3  {TIME}", rows[1])
        assert lines[lines.index(rows[1]) + 1] == f"  │ {MARKS.cmd} exit 3"
        assert "from-a" not in live.getvalue()

    def test_batch_inside_a_collapsing_step_starts_no_live_area_of_its_own(
        self, live: io.StringIO, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = live
        frames: list[object] = []
        monkeypatch.setattr(
            step_batch_module, "_make_live", lambda frame: frames.append(frame) or _NoLive(frame)
        )

        with console.step("Outer", collapse=True):
            _run_together(
                StepBatch(["a", "b"], collapse=True), {"a": "echo from-a", "b": "echo from-b"}
            )

        assert frames == []

    def test_interactive_command_in_a_batch_step_is_an_error(self, live: io.StringIO) -> None:
        _ = live

        def ask() -> None:
            with batch.step("a"):
                run("true", interactive=True)

        batch = StepBatch(["a"], collapse=True)
        with pytest.raises(RuntimeError, match="interactive command cannot run in a parallel step"):
            batch.run([ask], 1)

    def test_a_command_started_after_ctrl_c_never_runs_and_its_step_prints_nothing(
        self, err: io.StringIO, tmp_path: Path
    ) -> None:
        started = tmp_path / "started"

        def late_step() -> None:
            with batch.step("late"):
                signal.raise_signal(signal.SIGINT)
                wait_until(lambda: batch.interrupted)
                run([sys.executable, "-c", f"open({str(started)!r}, 'w')"], check=False)

        batch = StepBatch(["late"], collapse=True)
        with pytest.raises(KeyboardInterrupt):
            batch.run([late_step], 1)

        assert not started.exists()
        assert "late" not in _lines(err)

    @pytest.mark.usefixtures("err")
    def test_a_parallel_run_inside_a_step_does_not_pass_after_ctrl_c(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(workers, "JOIN_LIMIT", 20.0)
        raised: list[BaseException] = []

        def late_tasks() -> None:
            with batch.step("outer"):
                signal.raise_signal(signal.SIGINT)
                wait_until(lambda: batch.interrupted)
                with pytest.raises(KeyboardInterrupt) as stopped:
                    ParallelCliTaskRunner([CliTask("late", _SLEEP_THEN_SAY_SLEPT)]).run()
                raised.append(stopped.value)

        batch = StepBatch(["outer"], collapse=True)
        with pytest.raises(KeyboardInterrupt):
            batch.run([late_tasks], 1)

        assert len(raised) == 1

    @pytest.mark.usefixtures("err")
    @pytest.mark.parametrize("levels", [1, pytest.param(2, marks=pytest.mark.slow), 3])
    def test_ctrl_c_ends_a_command_in_nested_parallel_steps(
        self, tmp_path: Path, levels: int
    ) -> None:
        running, slept = tmp_path / "running", tmp_path / "slept"
        script = (
            f"import pathlib, time; pathlib.Path({str(running)!r}).touch(); time.sleep(10); "
            f"pathlib.Path({str(slept)!r}).touch()"
        )

        def in_step(batch: StepBatch, inner_levels: int) -> None:
            with batch.step("row"):
                if inner_levels == 0:
                    run([sys.executable, "-c", script], check=False)
                    return
                inner = StepBatch(["row"], collapse=True)
                inner.run([partial(in_step, inner, inner_levels - 1)], 1)

        def ctrl_c() -> None:
            wait_until(running.exists)
            signal.raise_signal(signal.SIGINT)

        batch = StepBatch(["row"], collapse=True)
        started = time.monotonic()
        with pytest.raises(KeyboardInterrupt):
            batch.run([partial(in_step, batch, levels - 1), ctrl_c], 2)

        assert running.exists()
        assert time.monotonic() - started < 9
        assert not slept.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.slow
def test_sigterm_kills_the_commands_of_a_step_batch(tmp_path: Path) -> None:
    body = (
        "from bake.ui.run.step_batch import StepBatch\n"
        "    batch = StepBatch(['one'], collapse=True)\n"
        "    def work():\n"
        "        with batch.step('one'):\n"
        "            run(COMMAND, check=False)\n"
        "    batch.run([work], 1)"
    )

    code, ended = sigterm_bake_while_it_runs(body, tmp_path)

    assert (code, ended) == (143, [True, True])
