import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Unpack

import pytest

from bake import Bakebook, Context, Step, SteppedOptions, Steps, stepped_command
from bake.ui.run import CliTask, ParallelCliTaskRunner, SequentialCliTaskRunner, main, run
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
        self, capture_output: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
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
                main._run_with_split("sleep 8 & echo", True, None, capture_output=capture_output)
        finally:
            second.cancel()

        assert time.monotonic() - started < 4
