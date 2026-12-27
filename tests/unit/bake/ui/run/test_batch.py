import _thread
import contextlib
import importlib
import io
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from functools import partial
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import Mock

import pytest
import typer
from rich.console import Console

from bake import strip_ansi
from bake.ui.look import UNICODE_MARKS
from bake.ui.run.batch import (
    CliTask,
    CliTaskRunner,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    spawn_env,
)
from bake.ui.run.display import BatchDisplay, Entry, EntryStarted
from bake.ui.run.step_batch import StepBatch
from tests.utils.interrupt import (
    SecondCtrlC,
    lose_a_signal_once_released,
    sigterm_bake_while_it_runs,
    wait_until,
)

# Import the module (not the re-exported classes) so monkeypatch can patch its globals.
rc = importlib.import_module("bake.ui.run.batch")
main_module = importlib.import_module("bake.ui.run.main")
step_batch_module = importlib.import_module("bake.ui.run.step_batch")

Outputs = dict[str, tuple[list[str], int]]
TIME = r"\d+\.\ds"


@pytest.fixture(autouse=True)
def non_interactive_err(monkeypatch: pytest.MonkeyPatch) -> None:
    # bake test sets FORCE_COLOR, which makes console.err interactive and starts the live redraw
    monkeypatch.setattr(rc.console.err, "is_interactive", False)


def fake_commands(monkeypatch: pytest.MonkeyPatch, outputs: Outputs | None = None) -> list[dict]:
    # Hands the runner each output line while the command "runs", then its exit code.
    calls: list[dict] = []

    def _run_lines(cmd, *, on_line, cwd=None, env=None, **_):
        calls.append({"cmd": cmd, "cwd": cwd, "env": env})
        lines, code = (outputs or {}).get(cmd[0], ([], 0))
        for line in lines:
            on_line(line)
        return code

    monkeypatch.setattr(rc, "run_lines", _run_lines)
    return calls


def fake_sequential_run(
    monkeypatch: pytest.MonkeyPatch, failing: set[str] | None = None
) -> list[dict]:
    calls: list[dict] = []

    def _run(cmd, **kwargs):
        calls.append({"cmd": cmd, **kwargs})
        return subprocess.CompletedProcess(cmd, int(cmd[0] in (failing or set())), None, None)

    monkeypatch.setattr(rc, "run", _run)
    return calls


def task(name: str) -> CliTask:
    return CliTask(name=name, command=[name])


def printed(capsys: pytest.CaptureFixture) -> list[str]:
    captured = capsys.readouterr()
    return strip_ansi(captured.out + captured.err).splitlines()


class _NoLive:
    frames: ClassVar[list[object]] = []

    def __init__(self, frame: object) -> None:
        type(self).frames.append(frame)

    def start(self) -> None: ...

    def stop(self) -> None: ...


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    # a terminal, as a person sees a parallel run; the redraw itself is not drawn
    buf = io.StringIO()
    monkeypatch.setattr(rc.console, "err", _terminal(buf, no_color=True))
    monkeypatch.setattr(_NoLive, "frames", [])
    monkeypatch.setattr(step_batch_module, "_make_live", _NoLive)
    return buf


def shown(buf: io.StringIO) -> list[str]:
    return strip_ansi(buf.getvalue()).splitlines()


def kill_with(monkeypatch: pytest.MonkeyPatch, kill: object) -> None:
    monkeypatch.setattr(rc, "_kill_process_tree", kill)
    monkeypatch.setattr(main_module, "_kill_process_tree", kill)
    monkeypatch.setattr(step_batch_module, "_kill_process_tree", kill)


def worker_counts(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    counts: list[int] = []
    start_workers = rc._start_workers

    def _start_workers(count: int, *args: Any) -> None:
        counts.append(count)
        start_workers(count, *args)

    monkeypatch.setattr(rc, "_start_workers", _start_workers)
    return counts


def test_a_task_cancelled_before_a_worker_picks_it_up_never_runs() -> None:
    ran: list[str] = []
    futures: list[Future[None]] = [Future(), Future()]
    assert futures[0].cancel()

    # one worker takes the tasks in order, so it has passed the cancelled one when b ends
    rc._start_workers(1, lambda _, t: ran.append(t.name), [task("a"), task("b")], futures)
    futures[1].result(timeout=30)

    assert ran == ["b"]


class TestParallelResultLines:
    def test_passing_entries_print_one_result_line_each(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        fake_commands(monkeypatch, {"alpha": (["hidden"], 0)})

        ParallelCliTaskRunner([task("alpha"), task("b")], max_workers=1).run()

        lines = shown(live)
        assert re.fullmatch(rf"✓ alpha  {TIME}", lines[0])
        assert re.fullmatch(rf"✓ b      {TIME}", lines[1])
        assert "hidden" not in "\n".join(lines)

    def test_inside_a_step_the_rows_sit_under_it_and_line_up_with_its_row(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch)

        with rc.console.step("outer", name_width=12):
            ParallelCliTaskRunner([task("alpha"), task("b")], max_workers=1).run()

        rows = [line for line in printed(capsys) if "✓" in line]
        assert re.fullmatch(rf"  ✓ alpha       {TIME}", rows[0])
        assert re.fullmatch(rf"  ✓ b           {TIME}", rows[1])
        assert re.fullmatch(rf"✓ outer         {TIME}", rows[-1])

    def test_inside_a_collapsing_step_each_running_row_shows_its_latest_lines(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        frames: list[list[str]] = []
        windows: list[rc.StepWindow] = []

        def _run_lines(_cmd, *, on_line, **_):
            for line in ["one", "two", "three", "four"]:
                on_line(line)
            frames.append([line.plain for line in windows[0].frame(80, 24)])
            return 0

        monkeypatch.setattr(rc, "run_lines", _run_lines)
        monkeypatch.setattr(rc.console, "err", _terminal(io.StringIO(), no_color=False))

        with rc.console.step("outer", collapse=True):
            row = rc.current_step()
            assert row is not None and isinstance(row.window, rc.StepWindow)
            windows.append(row.window)
            ParallelCliTaskRunner([task("a")], show_summary=False).run()

        assert frames[0][-3:] == ["  │ two", "  │ three", "  │ four"]

    def test_on_a_terminal_each_running_row_shows_its_latest_lines_as_a_parallel_step_does(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        _ = live
        frames: list[list[str]] = []

        def _run_lines(_cmd, *, on_line, **_):
            for line in ["one", "two", "three", "four"]:
                on_line(line)
            out = io.StringIO()
            _terminal(out, no_color=True).print(_NoLive.frames[0])
            frames.append(out.getvalue().splitlines())
            return 0

        monkeypatch.setattr(rc, "run_lines", _run_lines)

        ParallelCliTaskRunner([task("a")], show_summary=False).run()

        assert frames[0][-3:] == ["  │ two", "  │ three", "  │ four"]

    def test_failed_entry_prints_its_output_under_a_gutter_in_written_order(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        fake_commands(monkeypatch, {"boom": (["out", "err from stderr", "out again"], 3)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("boom")]).run()

        lines = shown(live)
        assert re.fullmatch(rf"✗ boom  exit 3  {TIME}", lines[0])
        assert lines[1:4] == ["  │ out", "  │ err from stderr", "  │ out again"]

    def test_failure_output_comes_right_after_its_line_before_later_entries(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        fake_commands(monkeypatch, {"a": (["first"], 1)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("a"), task("b")], max_workers=1).run()

        lines = shown(live)
        assert lines[0].startswith("✗ a")
        assert lines[1] == "  │ first"
        assert lines[2].startswith("✓ b")

    def test_progress_line_shows_its_last_state(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        fake_commands(monkeypatch, {"a": (["10%\r50%\r100%"], 1)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("a")]).run()

        assert "  │ 100%" in shown(live)

    def test_prints_only_result_lines_and_summary(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        fake_commands(monkeypatch)

        ParallelCliTaskRunner([task("a")]).run()

        lines = shown(live)
        assert re.fullmatch(rf"✓ a  {TIME}", lines[0])
        assert len(lines) == 3  # result, blank, summary

    def test_show_fail_output_false_keeps_a_failure_to_one_line(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        fake_commands(monkeypatch, {"boom": (["out blob"], 3)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("boom")], show_fail_output=False).run()

        assert "out blob" not in "\n".join(shown(live))

    def test_show_fail_output_false_keeps_a_failure_to_one_line_off_a_terminal(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"boom": (["out blob"], 3), "ok": (["from ok"], 0)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("boom"), task("ok")], show_fail_output=False).run()

        lines = printed(capsys)
        assert "out blob" not in "\n".join(lines)
        assert "from ok" in "\n".join(lines)

    def test_show_success_output_prints_each_entry_whole_in_order_as_verbose_steps_do(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        fake_commands(monkeypatch, {"ok": (["out blob"], 0), "b": (["from b"], 0)})

        ParallelCliTaskRunner([task("ok"), task("b")], show_success_output=True).run()

        lines = shown(live)
        assert lines[:3] == ["● ok", "out blob", lines[2]]
        assert re.fullmatch(rf"✓ ok  {TIME}", lines[2])
        assert lines[3:5] == ["● b", "from b"]

    def test_off_a_terminal_each_entry_prints_whole_in_order_as_parallel_steps_do(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"a": (["from a"], 0), "b": (["from b"], 1)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("a"), task("b")], show_summary=False).run()

        lines = printed(capsys)
        assert [lines[0], lines[1], lines[3], lines[4]] == ["● a", "from a", "● b", "from b"]
        assert re.fullmatch(rf"✓ a  {TIME}", lines[2])
        assert re.fullmatch(rf"✗ b  exit 1  {TIME}", lines[5])

    def test_inside_a_parallel_step_each_entry_prints_whole_in_that_step(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"a": (["from a"], 0), "b": (["from b"], 1)})

        with pytest.raises(typer.Exit), StepBatch(["examples"]) as batch, batch.step("examples"):
            ParallelCliTaskRunner([task("a"), task("b")], show_summary=False).run()

        lines = printed(capsys)
        assert lines[:3] == ["● examples", "● a", "from a"]
        assert lines[4:6] == ["● b", "from b"]
        assert re.fullmatch(rf"✗ examples  exit 1  {TIME}", lines[-1])


class TestParallelSummary:
    def test_all_pass_prints_one_summary_line(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch)

        assert ParallelCliTaskRunner([task("a"), task("b")]).run() is None

        lines = printed(capsys)
        assert lines[-2] == ""
        assert re.fullmatch(rf"✓ 2 passed  {TIME}", lines[-1])

    def test_lists_only_failed_names_with_exit_codes(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"b": ([], 2), "c": ([], 5)})

        with pytest.raises(typer.Exit) as exc:
            ParallelCliTaskRunner([task("a"), task("b"), task("c")], max_workers=1).run()

        assert exc.value.exit_code == 1
        lines = printed(capsys)
        assert re.fullmatch(rf"✗ 1 passed, 2 failed  {TIME}", lines[-3])
        assert lines[-2:] == ["  ✗ b (exit 2)", "  ✗ c (exit 5)"]

    def test_show_summary_false_drops_it_and_still_exits_1(
        self, monkeypatch: pytest.MonkeyPatch, live: io.StringIO
    ) -> None:
        fake_commands(monkeypatch, {"boom": ([], 1)})

        with pytest.raises(typer.Exit) as exc:
            ParallelCliTaskRunner([task("boom")], show_summary=False).run()

        assert exc.value.exit_code == 1
        lines = shown(live)
        assert len(lines) == 1
        assert lines[0].startswith("✗ boom")

    def test_entries_sharing_a_name_are_counted_apart(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"b": ([], 2)})
        tasks = [CliTask("dup", ["a"]), CliTask("dup", ["b"]), CliTask("dup", ["c"])]

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner(tasks, max_workers=1).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"✗ 2 passed, 1 failed  {TIME}", lines[-2])
        assert lines[-1] == "  ✗ dup (exit 2)"


class TestParallelFailFast:
    def test_fail_fast_starts_no_task_after_a_failure_and_counts_the_rest_not_run(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        calls = fake_commands(monkeypatch, {"a": ([], 1)})
        runner = ParallelCliTaskRunner(
            [task("a"), task("b"), task("c")], max_workers=1, fail_fast=True
        )

        with pytest.raises(typer.Exit):
            runner.run()

        assert [c["cmd"] for c in calls] == [["a"]]
        *_, tally, failed, second, third = printed(capsys)
        assert re.fullmatch(rf"✗ 0 passed, 1 failed, 2 skipped  {TIME}", tally)
        assert [failed, second, third] == [
            "  ✗ a (exit 1)",
            "  - b (not started)",
            "  - c (not started)",
        ]

    def test_without_fail_fast_runs_every_task(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_commands(monkeypatch, {"a": ([], 1), "b": ([], 1)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("a"), task("b")], max_workers=1).run()

        assert sorted(c["cmd"][0] for c in calls) == ["a", "b"]


class TestSkippedTask:
    @pytest.mark.parametrize(
        "make",
        [
            lambda tasks: ParallelCliTaskRunner(tasks, max_workers=1),
            lambda tasks: SequentialCliTaskRunner(tasks, stream=False),
            lambda tasks: SequentialCliTaskRunner(tasks),
        ],
        ids=["parallel", "sequential-captured", "sequential-streamed"],
    )
    def test_never_starts_and_shows_its_reason_on_its_row_and_counts_as_skipped(
        self, make, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        captured = fake_commands(monkeypatch)
        streamed = fake_sequential_run(monkeypatch)
        tasks = [task("a"), CliTask("bb", ["bb"], skip="no Env d1"), task("c")]

        make(tasks).run()

        assert sorted(c["cmd"][0] for c in [*captured, *streamed]) == ["a", "c"]
        lines = printed(capsys)
        assert any(re.fullmatch(rf"- bb  skipped \(no Env d1\)  {TIME}", line) for line in lines)
        assert re.fullmatch(rf"✓ 2 passed, 1 skipped  {TIME}", lines[-1])

    @pytest.mark.parametrize(
        "make",
        [
            lambda tasks: SequentialCliTaskRunner(tasks, stream=False),
            lambda tasks: SequentialCliTaskRunner(tasks),
        ],
        ids=["sequential-captured", "sequential-streamed"],
    )
    def test_one_at_a_time_its_row_keeps_its_declared_place(
        self, make, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch)
        fake_sequential_run(monkeypatch)
        tasks = [
            CliTask("s1", ["s1"], skip="no Env d1"),
            task("a"),
            CliTask("s2", ["s2"], skip="no Env d1"),
            task("c"),
            CliTask("s3", ["s3"], skip="no Env d1"),
        ]

        make(tasks).run()

        rows = [line.split()[1] for line in printed(capsys)[:-1] if line[:1] in ("-", "✓")]
        assert rows == ["s1", "a", "s2", "c", "s3"]

    def test_one_at_a_time_after_a_fail_fast_stop_it_still_shows_its_reason(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"a": ([], 1)})
        tasks = [task("a"), task("b"), CliTask("cc", ["cc"], skip="no Env d1")]

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner(tasks, stream=False, fail_fast=True).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"- cc  skipped \(no Env d1\)  {TIME}", lines[1])
        assert re.fullmatch(rf"✗ 0 passed, 1 failed, 2 skipped  {TIME}", lines[-3])
        assert lines[-2:] == ["  ✗ a (exit 1)", "  - b (not started)"]

    def test_dry_run_shows_it_as_skipped_in_its_declared_place(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch)
        tasks = [
            CliTask("a", ["bake", "lint"]),
            CliTask("bb", ["bb"], skip="no Env d1"),
            CliTask("c", ["bake", "lint"]),
        ]

        ParallelCliTaskRunner(tasks, dry_run=True).run()

        lines = printed(capsys)
        assert lines[0] == "● a   $ bake lint"
        assert re.fullmatch(rf"- bb  skipped \(no Env d1\)  {TIME}", lines[1])
        assert lines[2] == "● c   $ bake lint"
        assert len(lines) == 3


class TestParallelRun:
    def test_forwards_cwd_and_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_commands(monkeypatch)

        ParallelCliTaskRunner(
            [CliTask(name="t", command=["c"], cwd="d", env={"VIRTUAL_ENV": ""})]
        ).run()

        assert calls == [{"cmd": ["c"], "cwd": "d", "env": {"VIRTUAL_ENV": ""}}]

    def test_completed_in_input_order(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake_commands(monkeypatch)
        runner = ParallelCliTaskRunner([task(f"t{i}") for i in range(3)])

        runner.run()
        runner.run()

        assert [c.task.name for c in runner.completed] == ["t0", "t1", "t2"]

    def test_empty_batch_passes(self, capsys: pytest.CaptureFixture) -> None:
        ParallelCliTaskRunner([]).run()

        assert re.fullmatch(rf"✓ 0 passed  {TIME}", printed(capsys)[-1])

    def test_default_max_workers_clamped_to_task_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_commands(monkeypatch)
        counts = worker_counts(monkeypatch)

        ParallelCliTaskRunner([task("a"), task("b")]).run()

        assert counts == [2]

    def test_explicit_max_workers_clamped_to_task_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_commands(monkeypatch)
        counts = worker_counts(monkeypatch)

        ParallelCliTaskRunner([task("a"), task("b"), task("c")], max_workers=10).run()

        assert counts == [3]


@pytest.mark.skipif(sys.platform == "win32", reason="SIGINT to self is POSIX only")
@pytest.mark.usefixtures("default_sigint")
class TestParallelCtrlC:
    def test_kills_running_entries_and_returns_at_once(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        killed = threading.Event()
        child = Mock()
        kill_with(monkeypatch, lambda proc: proc is child and killed.set())

        def _run_lines(_cmd, *, on_line, on_start, **_):
            on_start(child)
            on_line("working")
            os.kill(os.getpid(), signal.SIGINT)
            killed.wait(5)
            return -15

        monkeypatch.setattr(rc, "run_lines", _run_lines)
        start = time.monotonic()

        with pytest.raises(KeyboardInterrupt):
            ParallelCliTaskRunner([task("a")]).run()

        assert killed.is_set()
        assert time.monotonic() - start < 2
        assert printed(capsys) == []

    def test_entry_that_starts_after_the_interrupt_is_killed_and_prints_nothing(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        first, late = Mock(), Mock()
        first_killed, late_killed, late_done = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        late_running = threading.Event()
        kills = {id(first): first_killed, id(late): late_killed}
        kill_with(monkeypatch, lambda proc: kills[id(proc)].set())

        def _run_lines(cmd, *, on_line, on_start, **_):
            if cmd == ["a"]:
                on_start(first)
                late_running.wait(5)  # b must be past its stop check before the interrupt
                os.kill(os.getpid(), signal.SIGINT)
                first_killed.wait(5)
            else:
                late_running.set()
                first_killed.wait(5)
                on_start(late)
                on_line("too late")
                late_done.set()
            return -15

        monkeypatch.setattr(rc, "run_lines", _run_lines)

        with pytest.raises(KeyboardInterrupt):
            ParallelCliTaskRunner([task("a"), task("b")], max_workers=2).run()

        assert late_killed.wait(5)
        assert late_done.wait(5)
        assert printed(capsys) == []

    @pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
    @pytest.mark.parametrize(
        "runner",
        [
            pytest.param(ParallelCliTaskRunner, id="parallel"),
            pytest.param(partial(SequentialCliTaskRunner, stream=False), id="sequential"),
        ],
    )
    def test_an_interrupt_python_drops_still_kills_the_running_entries(
        self, runner: Callable[..., CliTaskRunner], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lose_a_signal_once_released(monkeypatch, signal.SIGINT)
        start = time.monotonic()

        with pytest.raises(KeyboardInterrupt):
            runner([CliTask("a", ["sleep", "20"])]).run()

        assert time.monotonic() - start < 10


def _terminal(buf: io.StringIO, *, no_color: bool) -> Console:
    return Console(
        file=buf,
        force_terminal=True,
        force_interactive=True,
        color_system="truecolor",
        no_color=no_color,
        width=80,
        height=24,
    )


class TestParallelLiveArea:
    def test_interactive_run_draws_a_live_area_and_keeps_only_result_lines(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        buf = io.StringIO()
        monkeypatch.setattr(rc.console, "err", _terminal(buf, no_color=False))
        fake_commands(monkeypatch, {"alpha": (["working"], 0)})

        ParallelCliTaskRunner([task("alpha")]).run()

        out = buf.getvalue()
        assert "\x1b[?25l" in out  # Live hid the cursor while it drew
        assert re.search(rf"✓ alpha  {TIME}", strip_ansi(out))

    @pytest.mark.parametrize("no_color", [False, True])
    def test_frame_shows_running_entries_styled_only_with_colour(self, no_color: bool) -> None:
        display = BatchDisplay([Entry("alpha", "bake lint")], marks=UNICODE_MARKS)
        display.apply(EntryStarted(0, at=0.0))
        buf = io.StringIO()

        _terminal(buf, no_color=no_color).print(
            rc.LiveFrame(display, threading.Lock(), lambda: 1.5)
        )

        out = buf.getvalue()
        assert "alpha  $ bake lint" in strip_ansi(out)
        assert strip_ansi(out).rstrip().endswith("1.5s")
        assert ("\x1b[" in out) is not no_color


class TestSequentialCaptured:
    def test_runs_in_order_one_at_a_time_without_streaming(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = fake_commands(monkeypatch)
        streamed = fake_sequential_run(monkeypatch)

        SequentialCliTaskRunner([task(f"t{i}") for i in range(5)], stream=False).run()

        assert [c["cmd"] for c in calls] == [[f"t{i}"] for i in range(5)]
        assert streamed == []

    def test_prints_result_lines_only_and_failed_output_under_a_gutter(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"a": (["hidden"], 0), "b": (["out", "err"], 3)})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b")], stream=False, show_summary=False).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"✓ a  {TIME}", lines[0])
        assert re.fullmatch(rf"✗ b  exit 3  {TIME}", lines[1])
        assert lines[2:] == ["  │ out", "  │ err"]

    def test_show_success_output_prints_a_passing_entry_output(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"ok": (["out blob"], 0)})

        SequentialCliTaskRunner(
            [task("ok")], stream=False, show_success_output=True, show_summary=False
        ).run()

        assert printed(capsys)[1:] == ["  │ out blob"]

    def test_show_fail_output_false_keeps_a_failure_to_its_line(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"b": (["out"], 1)})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner(
                [task("b")], stream=False, show_fail_output=False, show_summary=False
            ).run()

        assert len(printed(capsys)) == 1

    def test_fail_fast_skips_the_rest(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        calls = fake_commands(monkeypatch, {"a": ([], 1)})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b")], stream=False, fail_fast=True).run()

        assert [c["cmd"] for c in calls] == [["a"]]
        assert "1 skipped" in "\n".join(printed(capsys))

    def test_empty_batch_passes(self) -> None:
        SequentialCliTaskRunner([], stream=False).run()

    def test_inside_a_parallel_step_rows_and_summary_print_in_that_step(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"b": (["from b"], 1)})

        with pytest.raises(typer.Exit), StepBatch(["examples"]) as batch, batch.step("examples"):
            SequentialCliTaskRunner([task("a"), task("b")], stream=False).run()

        lines = printed(capsys)
        assert lines[0] == "● examples"
        assert re.fullmatch(rf"  ✓ a       {TIME}", lines[1])
        assert re.fullmatch(rf"  ✗ b       exit 1  {TIME}", lines[2])
        assert lines[3] == "  │ from b"
        assert re.fullmatch(rf"✗ 1 passed, 1 failed  {TIME}", lines[5])
        assert re.fullmatch(rf"✗ examples  exit 1  {TIME}", lines[-1])

    @pytest.mark.usefixtures("default_sigint")
    def test_ctrl_c_kills_the_entry_and_a_process_it_starts_late_and_prints_nothing(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        first, late = object(), object()
        first_killed, late_killed, late_done = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        kills = {id(first): first_killed, id(late): late_killed}
        kill_with(monkeypatch, lambda proc: kills[id(proc)].set())

        def _run_lines(_cmd, *, on_line, on_start, **_):
            on_start(first)
            # unlike os.kill, this works on Windows without ending the process
            _thread.interrupt_main()
            first_killed.wait(5)
            on_start(late)
            on_line("too late")
            late_done.set()
            return -15

        monkeypatch.setattr(rc, "run_lines", _run_lines)

        with pytest.raises(KeyboardInterrupt):
            SequentialCliTaskRunner([task("a"), task("b")], stream=False).run()

        assert late_killed.wait(5)
        assert late_done.wait(5)
        assert printed(capsys) == []

    def test_ctrl_c_in_a_parallel_step_ends_the_running_entry_and_starts_no_other(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        running, second = tmp_path / "running", tmp_path / "second"
        procs: list[subprocess.Popen[bytes]] = []
        raised: list[BaseException] = []

        def _run_lines(cmd, *, on_start, **kwargs):
            def recorded(proc: subprocess.Popen[bytes]) -> None:
                procs.append(proc)
                on_start(proc)

            return main_module.run_lines(cmd, on_start=recorded, **kwargs)

        monkeypatch.setattr(rc, "run_lines", _run_lines)
        wait = f"import pathlib, time; pathlib.Path({str(running)!r}).touch(); time.sleep(15)"
        touch = f"import pathlib; pathlib.Path({str(second)!r}).touch()"
        runner_tasks = [
            CliTask("first", [sys.executable, "-c", wait]),
            CliTask("second", [sys.executable, "-c", touch]),
        ]

        def in_step(batch: StepBatch) -> None:
            with batch.step("outer"):
                try:
                    SequentialCliTaskRunner(runner_tasks, stream=False).run()
                except KeyboardInterrupt as exc:
                    raised.append(exc)

        with pytest.raises(KeyboardInterrupt), StepBatch(["outer"]) as batch:
            worker = threading.Thread(target=in_step, args=(batch,))
            worker.start()
            deadline = time.monotonic() + 10
            while not running.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            raise KeyboardInterrupt
        worker.join(timeout=10)

        assert running.exists()
        assert not worker.is_alive()
        assert len(raised) == 1
        assert [proc.poll() is not None for proc in procs] == [True]
        assert not second.exists()
        assert printed(capsys) == []

    @pytest.mark.parametrize("flag", ["show_fail_output", "show_success_output"])
    def test_output_flags_need_stream_false(self, flag: str) -> None:
        with pytest.raises(ValueError, match="stream=False"):
            SequentialCliTaskRunner([task("a")], **{flag: True})


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(
    ("runner_cls", "options"),
    [
        pytest.param(ParallelCliTaskRunner, {}, id="parallel"),
        pytest.param(SequentialCliTaskRunner, {"stream": False}, id="captured"),
    ],
)
def test_a_second_ctrl_c_at_any_point_after_the_first_cannot_skip_the_kill(
    runner_cls: type[CliTaskRunner], options: dict[str, bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    count = 2 if runner_cls is ParallelCliTaskRunner else 1
    interrupts = SecondCtrlC(monkeypatch, rc, count)

    def _run_lines(cmd, *, on_start, **kwargs):
        def started(proc: subprocess.Popen[bytes]) -> None:
            on_start(proc)
            interrupts.started(proc)

        return main_module.run_lines(cmd, on_start=started, **kwargs)

    monkeypatch.setattr(rc, "run_lines", _run_lines)
    tasks = [CliTask(str(index), ["sleep", "20"]) for index in range(count)]

    interrupts.check(lambda: runner_cls(tasks, **options).run())


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(
    ("live_is", "ctrl_c", "raises"),
    [
        ("running", False, FileNotFoundError),
        ("starting", False, FileNotFoundError),
        ("running", True, KeyboardInterrupt),
    ],
)
def test_a_command_that_cannot_start_ends_the_others_before_the_run_raises(
    live_is: str, ctrl_c: bool, raises: type[BaseException], monkeypatch: pytest.MonkeyPatch
) -> None:
    procs: list[subprocess.Popen[bytes]] = []
    started, registered = threading.Event(), threading.Event()
    kill_all = step_batch_module._kill_all

    def _kill_all(running: list[subprocess.Popen[bytes]]) -> None:
        if ctrl_c:
            signal.raise_signal(signal.SIGINT)
        kill_all(running)

    def _run_lines(cmd, *, on_start, **kwargs):
        row = step_batch_module.current_step()
        assert row is not None
        window = row.window
        assert window is not None

        def on_started(proc: subprocess.Popen[bytes]) -> None:
            procs.append(proc)
            started.set()
            if live_is == "starting":
                wait_until(lambda: window.interrupted, timeout=5)
            on_start(proc)
            registered.set()

        if cmd == ["no-such-cmd"]:
            assert (started if live_is == "starting" else registered).wait(timeout=20)
        return main_module.run_lines(cmd, on_start=on_started, **kwargs)

    monkeypatch.setattr(step_batch_module, "_kill_all", _kill_all)
    monkeypatch.setattr(rc, "run_lines", _run_lines)
    tasks = [CliTask("bad", ["no-such-cmd"]), CliTask("live", ["sleep", "20"])]

    try:
        with pytest.raises(raises):
            ParallelCliTaskRunner(tasks, max_workers=2).run()
        returncodes = [proc.returncode for proc in procs]
    finally:
        for proc in procs:
            proc.kill()
            proc.wait()

    assert returncodes == [-signal.SIGTERM]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_a_helper_that_holds_the_output_delays_neither_the_error_nor_the_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready = tmp_path / "ready"
    procs: list[subprocess.Popen[bytes]] = []

    def _run_lines(cmd, *, on_start, **kwargs):
        def on_started(proc: subprocess.Popen[bytes]) -> None:
            procs.append(proc)
            on_start(proc)

        if cmd == ["no-such-cmd"]:
            wait_until(ready.exists, timeout=5)
        return main_module.run_lines(cmd, on_start=on_started, **kwargs)

    monkeypatch.setattr(rc, "run_lines", _run_lines)
    helper = f"(trap '' TERM; touch '{ready}'; exec sleep 3) & wait"
    tasks = [CliTask("bad", ["no-such-cmd"]), CliTask("live", ["sh", "-c", helper])]
    threads = set(threading.enumerate())

    try:
        started = time.monotonic()
        with pytest.raises(FileNotFoundError):
            ParallelCliTaskRunner(tasks, max_workers=2).run()
        seconds = time.monotonic() - started
        joined_at_exit = [t for t in set(threading.enumerate()) - threads if not t.daemon]
    finally:
        for proc in procs:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)

    assert seconds < 1.9
    assert joined_at_exit == []


@pytest.mark.parametrize("error", [OSError, KeyboardInterrupt])
def test_the_kill_of_a_command_still_starting_may_outlast_the_wait_limit(
    error: type[BaseException], monkeypatch: pytest.MonkeyPatch
) -> None:
    starting, killed = threading.Event(), threading.Event()

    def _kill(_proc: object) -> None:
        time.sleep(0.5)
        killed.set()

    def _run_lines(cmd, *, on_start, **_):
        row = step_batch_module.current_step()
        assert row is not None and row.window is not None
        window = row.window
        if cmd == ["bad"]:
            starting.wait(5)
            raise error  # NOSONAR raising an exception class is valid
        starting.set()
        wait_until(lambda: window.interrupted, timeout=5)
        on_start(Mock())
        return -15

    monkeypatch.setattr(step_batch_module, "_WAIT_LIMIT", 0.2)
    kill_with(monkeypatch, _kill)
    monkeypatch.setattr(rc, "run_lines", _run_lines)

    with pytest.raises(error):
        ParallelCliTaskRunner([task("bad"), task("late")], max_workers=2).run()

    assert killed.is_set()


class TestDryRun:
    @pytest.mark.parametrize("runner_cls", [ParallelCliTaskRunner, SequentialCliTaskRunner])
    def test_prints_one_start_line_per_entry_and_no_summary(
        self,
        runner_cls: type[CliTaskRunner],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ) -> None:
        calls = fake_commands(monkeypatch)
        calls += fake_sequential_run(monkeypatch)
        tasks = [CliTask("examples/a", ["bake", "lint"]), CliTask("b", "bake test -x")]

        assert runner_cls(tasks, dry_run=True).run() is None

        assert calls == []
        assert printed(capsys) == ["● examples/a  $ bake lint", "● b           $ bake test -x"]


class TestSequential:
    def test_runs_in_order_streaming_raw_output(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_sequential_run(monkeypatch)

        SequentialCliTaskRunner(
            [CliTask(name=f"t{i}", command=[f"cmd{i}"], cwd=f"cwd{i}") for i in range(3)]
        ).run()

        assert [c["cmd"] for c in calls] == [["cmd0"], ["cmd1"], ["cmd2"]]
        assert [c["cwd"] for c in calls] == ["cwd0", "cwd1", "cwd2"]
        assert all(c["stream"] and not c["capture_output"] and not c["check"] for c in calls)

    def test_forwards_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_sequential_run(monkeypatch)

        SequentialCliTaskRunner([CliTask(name="t", command=["c"], env={"VIRTUAL_ENV": ""})]).run()

        assert calls[0]["env"] == {"VIRTUAL_ENV": ""}

    def test_frames_each_entry_with_a_start_line_and_a_result_line(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        calls = fake_sequential_run(monkeypatch)
        tasks = [CliTask("examples/a", ["a", "lint"]), CliTask("b", "b test -x")]

        SequentialCliTaskRunner(tasks, show_summary=False).run()

        lines = printed(capsys)
        assert lines[0] == "● examples/a  $ a lint"
        assert re.fullmatch(rf"✓ examples/a  {TIME}", lines[1])
        assert lines[2] == "● b           $ b test -x"
        assert re.fullmatch(rf"✓ b           {TIME}", lines[3])
        assert len(lines) == 4
        assert all(c["echo"] is False for c in calls)

    def test_failed_entry_gets_an_exit_code_and_no_replayed_output(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"b"})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("b")], show_summary=False).run()

        lines = printed(capsys)
        assert lines[0] == "● b  $ b"
        assert re.fullmatch(rf"✗ b  exit 1  {TIME}", lines[1])
        assert len(lines) == 2

    def test_prints_no_old_status_lines(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"b"})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b")]).run()

        out = "\n".join(printed(capsys))
        assert not any(old in out for old in ("[START]", "[SUCCESS]", "[ERROR]", "Running", "─"))

    def test_takes_the_new_summary(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"b"})

        with pytest.raises(typer.Exit) as exc:
            SequentialCliTaskRunner([task("a"), task("b")]).run()

        assert exc.value.exit_code == 1
        lines = printed(capsys)
        assert re.fullmatch(rf"✗ 1 passed, 1 failed  {TIME}", lines[-2])
        assert lines[-1] == "  ✗ b (exit 1)"

    def test_entries_sharing_a_name_are_counted_apart(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"b"})
        tasks = [CliTask("dup", ["a"]), CliTask("dup", ["b"]), CliTask("dup", ["c"])]

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner(tasks).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"✗ 2 passed, 1 failed  {TIME}", lines[-2])
        assert lines[-1] == "  ✗ dup (exit 1)"

    def test_fail_fast_starts_no_task_after_a_failure(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        calls = fake_sequential_run(monkeypatch, failing={"b"})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b"), task("c")], fail_fast=True).run()

        assert [c["cmd"] for c in calls] == [["a"], ["b"]]
        assert "1 passed, 1 failed, 1 skipped" in "\n".join(printed(capsys))

    def test_without_fail_fast_runs_every_task(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_sequential_run(monkeypatch, failing={"a", "b"})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b")]).run()

        assert [c["cmd"] for c in calls] == [["a"], ["b"]]

    def test_show_summary_false_still_exits_1(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"boom"})

        with pytest.raises(typer.Exit) as exc:
            SequentialCliTaskRunner([task("boom")], show_summary=False).run()

        assert exc.value.exit_code == 1
        assert "1 failed" not in "\n".join(printed(capsys))


def fake_relayed(monkeypatch: pytest.MonkeyPatch, outputs: dict[str, tuple[bool, int]]) -> list:
    # Each command maps to (prints output, exit code); bake sees only the first output.
    calls: list[dict] = []

    def _run_relayed(cmd, *, on_first_output, cwd=None, env=None):
        calls.append({"cmd": cmd, "cwd": cwd, "env": env})
        prints, code = outputs.get(cmd[0], (False, 0))
        if prints:
            on_first_output()
            rc.console.err.file.write("raw output\n")
        return code

    monkeypatch.setattr(rc, "run_relayed", _run_relayed)
    monkeypatch.setattr(rc, "_can_spin", lambda: True)
    return calls


class TestSequentialSpinner:
    def _run(self, monkeypatch: pytest.MonkeyPatch, tasks: list[CliTask]) -> str:
        buf = io.StringIO()
        monkeypatch.setattr(rc.console, "err", _terminal(buf, no_color=False))
        with contextlib.suppress(typer.Exit):
            SequentialCliTaskRunner(tasks, show_summary=False).run()
        return buf.getvalue()

    def test_quiet_entry_ends_as_one_result_line(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake_relayed(monkeypatch, {"a": (False, 0)})

        out = self._run(monkeypatch, [task("a")])

        assert "\x1b[?25l" in out  # the spinner was drawn
        assert "●" not in out
        assert re.search(rf"✓ a  {TIME}", strip_ansi(out))

    def test_spinner_is_erased_before_the_name_and_raw_output(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_relayed(monkeypatch, {"b": (True, 2)})

        out = self._run(monkeypatch, [CliTask("examples/b", ["b", "test"])])

        assert out.index("\x1b[?25h") < out.index("●") < out.index("raw output")
        assert "\r● examples/b\nraw output" in strip_ansi(out)
        assert re.search(rf"raw output\n✗ examples/b  exit 2  {TIME}", strip_ansi(out))

    def test_forwards_cwd_and_env_and_keeps_order(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_relayed(monkeypatch, {})
        tasks = [CliTask(f"t{i}", [f"c{i}"], cwd=f"d{i}", env={"K": str(i)}) for i in range(2)]

        self._run(monkeypatch, tasks)

        assert calls == [
            {"cmd": ["c0"], "cwd": "d0", "env": {"K": "0"}},
            {"cmd": ["c1"], "cwd": "d1", "env": {"K": "1"}},
        ]

    @pytest.mark.parametrize(
        ("platform", "interactive", "tty", "expected"),
        [
            ("darwin", True, True, True),
            ("win32", True, True, False),
            ("darwin", False, True, False),
            ("darwin", True, False, False),
        ],
    )
    def test_spins_only_on_an_interactive_posix_terminal(
        self,
        monkeypatch: pytest.MonkeyPatch,
        platform: str,
        interactive: bool,
        tty: bool,
        expected: bool,
    ) -> None:
        monkeypatch.setattr(sys, "platform", platform)
        monkeypatch.setattr(rc.console.err, "is_interactive", interactive)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: tty)

        assert rc._can_spin() is expected


class TestCliTaskRunnerBase:
    def test_base_run_tasks_raises_not_implemented(self) -> None:
        with pytest.raises(NotImplementedError):
            CliTaskRunner([task("a")]).run()


class TestSpawnEnv:
    def test_no_args_removes_virtual_env_only(self) -> None:
        assert spawn_env() == {"VIRTUAL_ENV": None}

    def test_removes_virtual_env_by_default(self) -> None:
        assert spawn_env("some/dir") == {"VIRTUAL_ENV": None}

    def test_child_env_has_no_virtual_env_when_the_parent_has_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("VIRTUAL_ENV", "/parent/.venv")

        assert "VIRTUAL_ENV" not in main_module._prepare_subprocess_env(spawn_env())

    def test_no_path_key_when_not_prepend(self) -> None:
        assert "PATH" not in spawn_env("proj")

    def test_prepend_venv_prepends_child_bin(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rc.sys, "platform", "linux")
        monkeypatch.setattr(rc.os, "pathsep", ":")
        monkeypatch.setenv("PATH", "/usr/bin:/bin")
        env = spawn_env("proj", prepend_venv=True)

        venv_bin = os.path.join(os.path.abspath("proj"), ".venv", "bin")
        assert env["PATH"] == f"{venv_bin}:/usr/bin:/bin"

    def test_prepend_venv_on_windows_prepends_child_scripts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rc.sys, "platform", "win32")
        monkeypatch.setattr(rc.os, "pathsep", ";")
        monkeypatch.setenv("PATH", r"C:\Windows;C:\Tools")
        env = spawn_env("proj", prepend_venv=True)

        venv_scripts = os.path.join(os.path.abspath("proj"), ".venv", "Scripts")
        assert env["PATH"] == rf"{venv_scripts};C:\Windows;C:\Tools"

    def test_prepend_venv_with_none_cwd_uses_getcwd(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("PATH", "/usr/bin")
        monkeypatch.chdir(tmp_path)
        path = spawn_env(prepend_venv=True)["PATH"]

        assert path is not None
        assert path.startswith(str(tmp_path / ".venv"))

    def test_prepend_venv_resolves_relative_cwd_to_absolute(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", "/usr/bin")
        path = spawn_env(tmp_path, prepend_venv=True)["PATH"]

        assert path is not None
        assert path.startswith(str(tmp_path / ".venv"))
        assert os.path.isabs(path.split(os.pathsep)[0])


class TestSequentialCollapse:
    def _run(self, monkeypatch: pytest.MonkeyPatch, tasks: list[CliTask]) -> str:
        buf = io.StringIO()
        monkeypatch.setattr(rc.console, "err", _terminal(buf, no_color=False))
        with contextlib.suppress(typer.Exit):
            SequentialCliTaskRunner(tasks, collapse=True).run()
        return strip_ansi(buf.getvalue())

    def test_pass_leaves_one_result_line_and_failure_its_output(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = fake_commands(monkeypatch, {"a": (["hidden"], 0), "b": (["out", "boom"], 3)})
        streamed = fake_sequential_run(monkeypatch)

        out = self._run(monkeypatch, [task("a"), task("b")])

        assert [c["cmd"] for c in calls] == [["a"], ["b"]]
        assert streamed == []
        assert "hidden" not in out
        assert "●" not in out
        lines = [line for line in out.replace("\r", "").splitlines() if line]
        assert re.fullmatch(rf"✓ a  {TIME}", lines[0])
        assert re.fullmatch(rf"✗ b  exit 3  {TIME}", lines[1])
        assert lines[2:4] == ["  │ out", "  │ boom"]
        assert lines[4].startswith("✗ 1 passed, 1 failed  ")

    def test_window_shows_the_entry_output_while_it_runs(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        frames: list[list[str]] = []

        def _run_lines(_cmd, *, on_line, **_):
            on_line("step 1")
            display = runner._display
            frames.append([line.plain for line in display.frame(80, 24, 1.0)])
            return 0

        monkeypatch.setattr(rc, "run_lines", _run_lines)
        monkeypatch.setattr(rc.console, "err", _terminal(io.StringIO(), no_color=False))
        runner = SequentialCliTaskRunner([task("a")], collapse=True, show_summary=False)

        runner.run()

        assert frames[0][1:] == ["  │ step 1"]

    def test_without_an_interactive_terminal_streams_as_usual(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        calls = fake_commands(monkeypatch)
        streamed = fake_sequential_run(monkeypatch)

        SequentialCliTaskRunner([task("a")], collapse=True, show_summary=False).run()

        assert calls == []
        assert [c["cmd"] for c in streamed] == [["a"]]
        assert printed(capsys)[0] == "● a  $ a"

    def test_needs_stream(self) -> None:
        with pytest.raises(ValueError, match="stream=True"):
            SequentialCliTaskRunner([task("a")], stream=False, collapse=True)


class TestGitHubActions:
    @pytest.fixture(autouse=True)
    def gha(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rc.bake_settings, "github_actions", True)
        monkeypatch.setattr(rc.bake_settings, "bake_nested", False)

    def test_each_entry_folds_into_a_group_before_its_result_line_as_a_step_does(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"boom": (["out", "::error::broke"], 3)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("ok"), task("boom")], show_summary=False).run()

        lines = printed(capsys)
        boom = lines.index("::group::boom")
        assert lines[boom + 1 : boom + 4] == ["out", "::error::broke", "::endgroup::"]
        assert re.fullmatch(rf"✗ boom  exit 3  {TIME}", lines[boom + 4])
        assert lines.count("::group::boom") == 1
        assert lines[0] == "::group::ok"

    def test_captured_sequential_folds_a_failed_entry_output_into_a_group(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"a": (["hidden"], 0), "b": (["from b"], 1)})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b")], stream=False, show_summary=False).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"✓ a  {TIME}", lines[0])
        assert lines[1:4] == ["::group::b", "from b", "::endgroup::"]
        assert re.fullmatch(rf"✗ b  exit 1  {TIME}", lines[4])

    def test_nested_bake_opens_no_group(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.setattr(rc.bake_settings, "bake_nested", True)
        fake_commands(monkeypatch, {"boom": (["out"], 3)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("boom")], show_summary=False).run()

        lines = printed(capsys)
        assert lines[:2] == ["● boom", "out"]
        assert re.fullmatch(rf"✗ boom  exit 3  {TIME}", lines[2])
        assert not any(line.startswith("::") for line in lines)

    def test_rows_inside_a_parallel_step_print_inside_its_group(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch)

        with StepBatch(["examples"]) as batch, batch.step("examples"):
            ParallelCliTaskRunner([task("a"), task("b")], show_summary=False).run()

        lines = printed(capsys)
        assert lines[0] == "::group::examples"
        assert [line.split()[:2] for line in lines[1:5]] == [
            ["●", "a"],
            ["✓", "a"],
            ["●", "b"],
            ["✓", "b"],
        ]
        assert lines[5] == "::endgroup::"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_sigterm_kills_the_commands_of_a_parallel_batch(tmp_path: Path) -> None:
    body = (
        "from bake.ui.run.batch import CliTask, ParallelCliTaskRunner\n"
        "    ParallelCliTaskRunner([CliTask('one', COMMAND)]).run()"
    )

    code, ended = sigterm_bake_while_it_runs(body, tmp_path)

    assert (code, ended) == (143, [True, True])
