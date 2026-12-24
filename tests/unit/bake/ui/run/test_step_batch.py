import importlib
import io
import re
import subprocess
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path

import pytest
import typer

from bake.ui import console, run
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run.batch import CliTask, ParallelCliTaskRunner
from bake.ui.run.main import run_relayed
from bake.ui.run.step import Window, current_step
from bake.ui.run.step_batch import StepBatch
from tests.utils.interrupt import sigterm_bake_while_it_runs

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
    monkeypatch.setattr(step_module.bake_settings, "github_actions", False)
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


def _run_each_on_a_thread(batch: StepBatch, commands: dict[str, str]) -> None:
    def work(name: str, command: str) -> None:
        fails = pytest.raises(typer.Exit) if "exit" in command else nullcontext()
        with fails, batch.step(name):
            run(command)

    threads = [threading.Thread(target=work, args=item) for item in commands.items()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


class TestStepBatch:
    def test_collapsed_batch_prints_a_padded_row_per_step_and_hides_passing_output(
        self, live: io.StringIO
    ) -> None:
        with StepBatch(["a", "b"], collapse=True, name_width=6) as batch:
            _run_each_on_a_thread(batch, {"a": "echo from-a", "b": "echo from-b"})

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

        with StepBatch(["a", "b"], collapse=True) as batch, batch.step("a"):
            window = current_step_window()
            for number in range(5):
                window.wrote(f"a line {number}")
            with batch.step("b"):
                current_step_window().wrote("b line")
                console.Console(file=screen, width=80, height=24).print(frames[0])
                seen = screen.getvalue().splitlines()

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
        with StepBatch(["a", "b"], collapse=True) as batch:
            _run_each_on_a_thread(batch, {"a": "true; echo boom; exit 3", "b": "echo from-b"})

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
        with StepBatch(["a", "b"], collapse=True) as batch:
            _run_each_on_a_thread(batch, {"b": "echo from-b", "a": "sleep 0.2; echo from-a"})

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

        with StepBatch(["a", "b"], collapse=True) as batch:
            threads = [threading.Thread(target=work, args=(name,)) for name in ("a", "b")]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        lines = _lines(err)
        assert lines[0] == f"{MARKS.start} a"
        assert re.fullmatch(rf"{MARKS.ok} a  {TIME}", lines[1])
        assert lines[2] == f"{MARKS.start} b"
        assert re.fullmatch(rf"{MARKS.ok} b  {TIME}", lines[3])
        assert len(lines) == 4

    def test_verbose_batch_leaves_a_passing_command_without_a_result_line(
        self, err: io.StringIO
    ) -> None:
        with StepBatch(["a", "b"], collapse=False) as batch:
            _run_each_on_a_thread(batch, {"a": "echo from-a", "b": "echo from-b"})

        lines = _lines(err)
        assert lines[:3] == [f"{MARKS.start} a", f"{MARKS.cmd} echo from-a", "from-a"]
        assert re.fullmatch(rf"{MARKS.ok} a  {TIME}", lines[3])
        assert lines[4:7] == [f"{MARKS.start} b", f"{MARKS.cmd} echo from-b", "from-b"]
        assert re.fullmatch(rf"{MARKS.ok} b  {TIME}", lines[7])
        assert len(lines) == 8

    def test_verbose_batch_on_a_terminal_leaves_a_passing_command_without_a_result_line(
        self, live: io.StringIO
    ) -> None:
        with StepBatch(["a"], collapse=False) as batch:
            _run_each_on_a_thread(batch, {"a": "echo from-a"})

        lines = _lines(live)
        assert lines[:3] == [f"{MARKS.start} a", f"{MARKS.cmd} echo from-a", "from-a"]
        assert re.fullmatch(rf"{MARKS.ok} a  {TIME}", lines[3])
        assert len(lines) == 4

    def test_batch_inside_a_collapsing_step_keeps_its_rows_under_that_step(
        self, live: io.StringIO
    ) -> None:
        with pytest.raises(typer.Exit), console.step("Outer", collapse=True):
            with StepBatch(["a", "b"], collapse=True) as batch:
                _run_each_on_a_thread(batch, {"a": "echo from-a", "b": "exit 3"})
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

        with (
            console.step("Outer", collapse=True),
            StepBatch(["a", "b"], collapse=True) as batch,
        ):
            _run_each_on_a_thread(batch, {"a": "echo from-a", "b": "echo from-b"})

        assert frames == []

    def test_interactive_command_in_a_batch_step_is_an_error(self, live: io.StringIO) -> None:
        _ = live
        with (
            StepBatch(["a"], collapse=True) as batch,
            pytest.raises(RuntimeError, match="interactive command cannot run in a parallel step"),
            batch.step("a"),
        ):
            run("true", interactive=True)

    def test_a_command_started_after_ctrl_c_is_killed_and_its_step_prints_nothing(
        self, err: io.StringIO
    ) -> None:
        interrupted = threading.Event()
        exit_codes: list[int] = []

        def late_step(batch: StepBatch) -> None:
            with batch.step("late"):
                assert interrupted.wait(5)
                # no shell: on Windows a kill right after start can miss a shell's child
                exit_codes.append(run(_SLEEP_THEN_SAY_SLEPT, check=False).returncode)

        with pytest.raises(KeyboardInterrupt), StepBatch(["late"], collapse=True) as batch:
            worker = threading.Thread(target=late_step, args=(batch,))
            worker.start()
            raise KeyboardInterrupt
        started = time.monotonic()
        interrupted.set()
        worker.join(timeout=10)

        assert time.monotonic() - started < 5
        assert exit_codes and exit_codes[0] != 0
        assert "slept" not in err.getvalue()
        assert "late" not in _lines(err)

    @pytest.mark.usefixtures("err")
    def test_a_parallel_run_inside_a_step_does_not_pass_after_ctrl_c(self) -> None:
        interrupted = threading.Event()
        raised: list[BaseException] = []

        def late_tasks(batch: StepBatch) -> None:
            with batch.step("outer"):
                assert interrupted.wait(5)
                with pytest.raises(KeyboardInterrupt) as stopped:
                    ParallelCliTaskRunner([CliTask("late", _SLEEP_THEN_SAY_SLEPT)]).run()
                raised.append(stopped.value)

        with pytest.raises(KeyboardInterrupt), StepBatch(["outer"], collapse=True) as batch:
            worker = threading.Thread(target=late_tasks, args=(batch,))
            worker.start()
            raise KeyboardInterrupt
        interrupted.set()
        worker.join(timeout=20)

        assert len(raised) == 1

    @pytest.mark.usefixtures("err")
    @pytest.mark.parametrize("levels", [2, 3])
    def test_ctrl_c_kills_a_command_already_running_in_nested_parallel_steps(
        self, tmp_path: Path, levels: int
    ) -> None:
        running = tmp_path / "running"
        script = f"import pathlib, time; pathlib.Path({str(running)!r}).touch(); time.sleep(10)"
        exit_codes: list[int] = []

        def in_step(batch: StepBatch, inner_levels: int) -> None:
            with batch.step("row"):
                if inner_levels == 0:
                    exit_codes.append(run([sys.executable, "-c", script], check=False).returncode)
                    return
                with StepBatch(["row"], collapse=True) as inner:
                    worker = threading.Thread(target=in_step, args=(inner, inner_levels - 1))
                    worker.start()
                    worker.join()

        with pytest.raises(KeyboardInterrupt), StepBatch(["row"], collapse=True) as batch:
            outermost = threading.Thread(target=in_step, args=(batch, levels - 1))
            outermost.start()
            deadline = time.monotonic() + 30
            while not running.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            raise KeyboardInterrupt
        outermost.join(timeout=30)

        assert running.exists()
        assert len(exit_codes) == 1
        assert exit_codes[0] != 0

    @pytest.mark.usefixtures("err")
    def test_ctrl_c_kills_a_relayed_command_in_a_parallel_step(self, tmp_path: Path) -> None:
        running = tmp_path / "running"
        script = f"import pathlib, time; pathlib.Path({str(running)!r}).touch(); time.sleep(10)"
        exit_codes: list[int] = []

        def in_step(batch: StepBatch) -> None:
            with batch.step("row"):
                command = [sys.executable, "-c", script]
                exit_codes.append(run_relayed(command, on_first_output=lambda: None))

        with pytest.raises(KeyboardInterrupt), StepBatch(["row"], collapse=True) as batch:
            worker = threading.Thread(target=in_step, args=(batch,))
            worker.start()
            deadline = time.monotonic() + 30
            while not running.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            raise KeyboardInterrupt
        worker.join(timeout=30)

        assert running.exists()
        assert len(exit_codes) == 1
        assert exit_codes[0] != 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_sigterm_kills_the_commands_of_a_step_batch(tmp_path: Path) -> None:
    body = (
        "import threading\n"
        "    from bake.ui.run.step_batch import StepBatch\n"
        "    def work(batch):\n"
        "        with batch.step('one'):\n"
        "            run(COMMAND, check=False)\n"
        "    with StepBatch(['one'], collapse=True) as batch:\n"
        "        worker = threading.Thread(target=work, args=(batch,))\n"
        "        worker.start()\n"
        "        worker.join()"
    )

    code, ended = sigterm_bake_while_it_runs(body, tmp_path)

    assert (code, ended) == (143, [True, True])


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX sleep")
def test_commands_bake_may_not_signal_share_one_wait_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(step_batch_module, "_kill_all", lambda _procs: None)
    procs = [subprocess.Popen(["sleep", "3"]) for _ in range(2)]

    try:
        started = time.monotonic()
        with pytest.raises(KeyboardInterrupt), StepBatch(["a", "b"]) as batch:
            for name, proc in zip(["a", "b"], procs, strict=True):
                with batch.step(name):
                    current_step_window().process_started(proc)
            raise KeyboardInterrupt
        seconds = time.monotonic() - started
    finally:
        for proc in procs:
            proc.kill()
            proc.wait()

    assert seconds < 1.8
