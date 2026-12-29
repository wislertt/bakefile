import re
import subprocess
import sys
import threading
import time
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from bake import strip_ansi
from bake.ui import run
from bake.ui.run import workers
from bake.ui.run.batch import CliTask, CliTaskRunner, ParallelCliTaskRunner, SequentialCliTaskRunner
from bake.ui.run.step_batch import StepBatch
from bake.ui.run.waiting import Call, call_together
from tests.utils.interrupt import ctrl_c_once, wait_until

RUNNERS = pytest.mark.parametrize(
    ("runner_cls", "options"),
    [
        pytest.param(ParallelCliTaskRunner, {"max_workers": 2}, id="parallel"),
        pytest.param(SequentialCliTaskRunner, {"stream": False}, id="captured"),
    ],
)


def waits(started: Path, ended: Path, seconds: int = 15) -> list[str]:
    script = (
        f"import pathlib, time; pathlib.Path({str(started)!r}).touch(); "
        f"time.sleep({seconds}); pathlib.Path({str(ended)!r}).touch()"
    )
    return [sys.executable, "-c", script]


@pytest.mark.usefixtures("default_sigint")
@RUNNERS
def test_ctrl_c_ends_the_running_entries_starts_no_other_and_prints_nothing(
    runner_cls: type[CliTaskRunner],
    options: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    started, ended, second = tmp_path / "started", tmp_path / "ended", tmp_path / "second"
    tasks = [
        CliTask("first", waits(started, ended)),
        CliTask("other", waits(second, ended)),
        CliTask("third", waits(tmp_path / "third", ended)),
    ]
    needed = [started, second] if runner_cls is ParallelCliTaskRunner else [started]
    ctrl_c_once(lambda: all(path.exists() for path in needed))

    began = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        runner_cls(tasks, **options).run()

    assert time.monotonic() - began < 12
    assert sorted(tmp_path.iterdir()) == sorted(needed)
    printed = capsys.readouterr()
    assert strip_ansi(printed.out + printed.err) == ""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
@RUNNERS
@pytest.mark.slow
def test_a_second_ctrl_c_ends_an_entry_that_ignores_the_first(
    runner_cls: type[CliTaskRunner], options: dict[str, Any], tmp_path: Path
) -> None:
    pid = tmp_path / "pid"
    command = f"trap '' INT; echo $$ > '{pid}'; while :; do sleep 0.1; done"
    ctrl_c_once(lambda: pid.exists() and pid.read_text() != "", times=2)

    with pytest.raises(KeyboardInterrupt):
        runner_cls([CliTask("stubborn", command)], **options).run()

    # alone, the first one waits 3.5 s before its next step
    assert time.time() - pid.stat().st_mtime < 3
    found = subprocess.run(["ps", "-p", pid.read_text().strip()], capture_output=True, check=False)
    assert found.returncode == 1


@RUNNERS
def test_an_entry_that_cannot_start_gets_its_line_and_stops_no_other(
    runner_cls: type[CliTaskRunner], options: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    tasks = [CliTask("bad", ["no-such-cmd"]), CliTask("good", [sys.executable, "-c", ""])]
    runner = runner_cls(tasks, **options)

    with pytest.raises(FileNotFoundError):
        runner.run()

    lines = strip_ansi(capsys.readouterr().err).splitlines()
    assert [re.split(r"  +", line)[:2] for line in lines if line.startswith("✗")] == [
        ["✗ bad", "could not start"]
    ]
    assert [item.task.name for item in runner.completed] == ["good"]


@pytest.mark.usefixtures("default_sigint")
def test_ctrl_c_leaves_a_step_that_is_stuck_in_python_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(workers, "JOIN_LIMIT", 0.2)
    stuck, freed = threading.Event(), threading.Event()

    def in_step() -> None:
        with batch.step("stuck"):
            stuck.set()
            freed.wait(20)

    ctrl_c_once(stuck.is_set)
    batch = StepBatch(["stuck"])
    began = time.monotonic()
    try:
        with pytest.raises(KeyboardInterrupt):
            batch.run([in_step], 1)
        assert time.monotonic() - began < 7
    finally:
        freed.set()


@pytest.mark.usefixtures("default_sigint")
def test_ctrl_c_ends_calls_made_together_and_cancels_those_that_wait(tmp_path: Path) -> None:
    started, ended = tmp_path / "started", tmp_path / "ended"
    fetch = partial(run, waits(started, ended), echo=False, stream=False, capture_output=True)
    calls = [Call("first", "fetch", fetch), Call("second", "fetch", fetch)]
    ctrl_c_once(started.exists)

    with pytest.raises(KeyboardInterrupt):
        call_together(calls, max_workers=1)

    assert isinstance(calls[0].future.exception(timeout=0), KeyboardInterrupt)
    assert calls[1].future.cancelled()
    assert not ended.exists()


# POSIX terminals
if sys.platform != "win32":
    from tests.utils.terminal import on_an_unread_terminal

    # the redraws of these lines fill the terminal, so the program's own writes wait for ever
    CHATTY = f"while :; do echo {'x' * 60}; sleep 0.01; done"

    def ends_with(tmp_path: Path, number: str, body: str) -> str:
        caught = tmp_path / "caught"
        script = (
            "import os, signal, threading, time\nfrom pathlib import Path\n"
            "for name in ('CI', 'GITHUB_ACTIONS', 'NO_COLOR'): os.environ.pop(name, None)\n"
            "os.environ['TERM'] = 'xterm-256color'\n"
            "from bake.ui.run import run\n"
            "from bake.ui.run.batch import CliTask, ParallelCliTaskRunner\n"
            "from bake.ui.run.output import stuck_for\n"
            "from bake.ui.run.step import step\n"
            "from bake.ui.run.waiting import waiting\n"
            "from bake.utils._sigterm import sigterm_interrupts\n"
            "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
            f"os.chdir({str(tmp_path)!r})\n"
            "def wait_until_stuck():\n"
            # a terminal on Linux takes far more than these redraws
            "    limit = time.monotonic() + 3.5\n"
            "    while stuck_for() < 0.3 and time.monotonic() < limit: time.sleep(0.05)\n"
            "    Path('stuck').touch()\n"
            # longer than a stopped program waits for its last lines
            "    time.sleep(1.5)\n"
            "def stop():\n"
            "    wait_until_stuck()\n"
            f"    os.kill(os.getpid(), signal.{number})\n"
            "threading.Thread(target=stop).start()\n"
            "try:\n"
            f"    with sigterm_interrupts(): {body}\n"
            "except BaseException as error:\n"
            f"    Path({str(caught)!r}).write_text(type(error).__name__)\n"
        )
        with on_an_unread_terminal(script):
            assert wait_until(lambda: caught.exists() and caught.read_text() != "", timeout=30)
            return caught.read_text()

    ENDS = pytest.mark.parametrize(
        ("number", "error"), [("SIGINT", "KeyboardInterrupt"), ("SIGTERM", "SystemExit")]
    )

    FAILS_ONCE_STUCK = "until [ -e stuck ]; do sleep 0.05; done; exit 3"

    # an entry that fails there holds the lock its row prints under
    @ENDS
    @pytest.mark.parametrize("neighbour", ["sleep 60", FAILS_ONCE_STUCK])
    @pytest.mark.slow
    def test_a_parallel_batch_ends_while_the_terminal_takes_no_output(
        tmp_path: Path, number: str, error: str, neighbour: str
    ) -> None:
        tasks = f"[CliTask('chatty', {CHATTY!r}), CliTask('other', {neighbour!r})]"
        body = f"ParallelCliTaskRunner({tasks}).run()"
        assert ends_with(tmp_path, number, body) == error

    @ENDS
    @pytest.mark.parametrize("area", ["step('s', collapse=True)", "waiting('s')"])
    @pytest.mark.slow
    def test_a_step_ends_while_the_terminal_takes_no_output(
        tmp_path: Path, number: str, error: str, area: str
    ) -> None:
        options = f"capture_output=True, stream={'step' in area}, echo=False"
        body = f"\n        with {area}: run({CHATTY!r}, {options})"
        assert ends_with(tmp_path, number, body) == error

    @pytest.mark.parametrize(
        ("raises", "error"),
        [
            (f"run({CHATTY!r}, timeout=3, echo=False, collapse=True)", "TimeoutExpired"),
            ("wait_until_stuck(); raise ValueError", "ValueError"),
        ],
        ids=["timeout", "error"],
    )
    @pytest.mark.parametrize("area", ["step('s', collapse=True)", "waiting('s')"])
    @pytest.mark.slow
    def test_an_exception_does_not_wait_for_a_terminal_that_takes_no_output(
        tmp_path: Path, area: str, raises: str, error: str
    ) -> None:
        # nothing listens to SIGURG
        body = f"\n        with {area}: {raises}"
        assert ends_with(tmp_path, "SIGURG", body) == error
