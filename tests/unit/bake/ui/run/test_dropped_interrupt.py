import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Unpack
from unittest import mock

import pytest

from bake import Bakebook, Context, Step, SteppedOptions, Steps, stepped_command
from bake.ui.run import CliTask, ParallelCliTaskRunner, SequentialCliTaskRunner, main, run
from bake.ui.run.splitter import OutputSplitter
from bake.ui.run.waiting import Call, call_together
from bake.utils._sigterm import SIGTERM_EXIT_CODE, InterruptOnce, sigterm_interrupts
from tests.utils.interrupt import drop_first_signal, drop_signal

SLEEP = ["sleep", "8"]
TASKS = [CliTask("a", SLEEP), CliTask("b", SLEEP)]


class Sleeping(Bakebook):
    @stepped_command(help="Sleep twice at once")
    def rest(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_rest_steps()

    def _get_rest_steps(self) -> Steps[Step]:
        def sleep() -> None:
            self.ctx.run(SLEEP)

        return Steps({"a": Step(sleep, parallel=True), "b": Step(sleep, parallel=True)})


def _call_together() -> None:
    call_together([Call("a", "sleep", lambda: run(SLEEP, echo=False))], max_workers=1)


WAITS = [
    pytest.param(lambda: run(SLEEP, capture_output=True, echo=False), id="pty"),
    pytest.param(
        lambda: main._run_with_split(SLEEP, False, None, capture_output=False), id="split-pipe"
    ),
    pytest.param(lambda: run(SLEEP, capture_output=False, echo=False), id="inherited"),
    pytest.param(lambda: run(SLEEP, stream=False, capture_output=True, echo=False), id="unsplit"),
    pytest.param(
        lambda: main._run_collapsed(SLEEP, False, None, True, on_line=lambda _: None),
        id="collapsed",
    ),
    pytest.param(lambda: ParallelCliTaskRunner(TASKS).run(), id="parallel-batch"),
    pytest.param(
        lambda: SequentialCliTaskRunner(TASKS, stream=False).run(), id="captured-sequential-batch"
    ),
    pytest.param(_call_together, id="call-together"),
    pytest.param(lambda: Sleeping().rest(concurrency=2), id="parallel-steps"),
]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
class TestASignalPythonDrops:
    @pytest.mark.parametrize("wait", WAITS)
    def test_ctrl_c_still_ends_the_wait(
        self, wait: Callable[[], object], real_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        drop_first_signal(monkeypatch, signal.SIGINT)
        started = time.monotonic()

        with real_ctx, pytest.raises(KeyboardInterrupt):
            wait()

        assert time.monotonic() - started < 4

    @pytest.mark.parametrize(
        "wait",
        [*WAITS, pytest.param(lambda: run(SLEEP, interactive=True, echo=False), id="interactive")],
    )
    def test_sigterm_still_ends_the_wait(
        self, wait: Callable[[], object], real_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        drop_first_signal(monkeypatch, signal.SIGTERM)
        started = time.monotonic()

        with real_ctx, pytest.raises(SystemExit) as raised, sigterm_interrupts():
            wait()

        assert raised.value.code == SIGTERM_EXIT_CODE
        assert time.monotonic() - started < 4

    @pytest.mark.parametrize(
        "capture_output", [pytest.param(True, id="pty"), pytest.param(False, id="split-pipe")]
    )
    def test_a_second_ctrl_c_ends_the_wait_for_a_helper_that_holds_the_output(
        self, capture_output: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        helper = tmp_path / "helper"
        threads = set(threading.enumerate())
        wait_no_reap = main._wait_no_reap
        second = threading.Timer(1, lambda: os.kill(os.getpid(), signal.SIGINT))

        def drop_first_after_exit(
            proc: subprocess.Popen[bytes], timeout: float | None, once: InterruptOnce
        ) -> None:
            wait_no_reap(proc, timeout, once)
            drop_signal(signal.SIGINT)
            second.start()

        monkeypatch.setattr(main, "_wait_no_reap", drop_first_after_exit)
        started = time.monotonic()

        try:
            with pytest.raises(KeyboardInterrupt):
                main._run_with_split(
                    f"sleep 8 & echo $! > '{helper}'", True, None, capture_output=capture_output
                )
            elapsed = time.monotonic() - started
        finally:
            second.cancel()
            os.kill(int(helper.read_text()), signal.SIGKILL)
            # a reader left running takes the data of a later test that patches `os.read`
            for reader in set(threading.enumerate()) - threads:
                reader.join(timeout=20)

        assert elapsed < 4

    def test_ctrl_c_ends_the_rescue_of_output_that_a_helper_keeps_writing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stop = tmp_path / "stop"
        rescue_pending = OutputSplitter.rescue_pending
        finalize = OutputSplitter.finalize

        def drop_then_rescue(*args: Any) -> None:
            drop_signal(signal.SIGINT)
            rescue_pending(*args)

        def stop_then_finalize(*args: Any) -> None:
            stop.touch()
            finalize(*args)

        monkeypatch.setattr(OutputSplitter, "rescue_pending", drop_then_rescue)
        monkeypatch.setattr(OutputSplitter, "finalize", stop_then_finalize)
        writer = (
            "import os, time\n"
            "for _ in range(1500):\n"
            f'    if os.path.exists("{stop}"): break\n'
            "    print(flush=True); time.sleep(0.002)"
        )
        started = time.monotonic()

        with pytest.raises(KeyboardInterrupt):
            run(f"'{sys.executable}' -c '{writer}' & sleep 0.3", capture_output=True, echo=False)

        assert time.monotonic() - started < 2


def _keeps_waiting(wait: Callable[[], None], error: Exception) -> Callable[[float], None]:
    def wait_a_slice(_seconds: float) -> None:
        wait()
        raise error

    return wait_a_slice


class TestASignalDroppedOnceTheWaitHasStarted:
    @pytest.fixture
    def once(self) -> InterruptOnce:
        once = InterruptOnce()
        once.release()
        return once

    @pytest.fixture
    def drop_on_second_pass(self, once: InterruptOnce) -> Callable[[], None]:
        passes = 0

        def on_pass() -> None:
            nonlocal passes
            passes += 1
            if passes == 2:
                with contextlib.suppress(KeyboardInterrupt):
                    once.interrupt(KeyboardInterrupt)
            assert passes < 4, "the wait went on after the signal"

        return on_pass

    def test_wait_interruptibly(
        self, once: InterruptOnce, drop_on_second_pass: Callable[[], None]
    ) -> None:
        with pytest.raises(KeyboardInterrupt):
            main.wait_interruptibly(_keeps_waiting(drop_on_second_pass, TimeoutError()), once)

    def test_wait_in_slices(
        self, once: InterruptOnce, drop_on_second_pass: Callable[[], None]
    ) -> None:
        still_running = subprocess.TimeoutExpired("sleep", 0.1)

        with pytest.raises(KeyboardInterrupt):
            main._wait_in_slices(_keeps_waiting(drop_on_second_pass, still_running), None, once)

    def test_join(self, once: InterruptOnce, drop_on_second_pass: Callable[[], None]) -> None:
        thread = mock.Mock(spec=threading.Thread)
        thread.join.side_effect = lambda _seconds: drop_on_second_pass()

        with pytest.raises(KeyboardInterrupt):
            main._join(thread, once)

    def test_wait_no_reap(
        self,
        once: InterruptOnce,
        drop_on_second_pass: Callable[[], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        proc = mock.Mock(spec=subprocess.Popen, pid=1)
        proc.poll.side_effect = drop_on_second_pass
        monkeypatch.setattr(main, "_process_is_exiting", lambda _pid: proc.poll())

        with pytest.raises(KeyboardInterrupt):
            main._wait_no_reap(proc, None, once)

    @pytest.mark.parametrize("busy", [False, True], ids=["output", "reader-busy"])
    def test_rescue_pending(
        self,
        busy: bool,
        once: InterruptOnce,
        drop_on_second_pass: Callable[[], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        splitter = OutputSplitter(stream=False)
        lock = mock.Mock()

        def acquire(timeout: float) -> bool:
            _ = timeout
            drop_on_second_pass()
            return not busy

        lock.acquire.side_effect = acquire
        monkeypatch.setattr(splitter, "_fd_lock", lambda _fd: lock)
        monkeypatch.setattr(splitter, "_try_select_read", lambda _fd, _timeout: (True, True))
        monkeypatch.setattr(splitter, "_handle_data", lambda *_: True)

        with Path(os.devnull).open("rb") as pipe, pytest.raises(KeyboardInterrupt):
            splitter.rescue_pending([pipe.fileno()], [(None, [], "stdout")], once)
