import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Generator
from pathlib import Path
from types import FrameType
from typing import Any, Unpack

import pytest

from bake import Bakebook, Context, Step, SteppedOptions, Steps, stepped_command
from bake.ui.run import CliTask, ParallelCliTaskRunner, SequentialCliTaskRunner, core, main, run
from bake.ui.run.waiting import Call, call_together
from bake.utils._sigterm import SIGTERM_EXIT_CODE, sigterm_interrupts
from tests.utils.errors import all_an_error_holds
from tests.utils.relay import run_collapsed

SLEEP = ["sleep", "8"]
ECHO = [sys.executable, "-c", "print(1)"]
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
    pytest.param(
        lambda: run(SLEEP, stream=True, capture_output=True, echo=False), id="shown-capture"
    ),
    pytest.param(lambda: run(SLEEP, capture_output=False, echo=False), id="inherited"),
    pytest.param(lambda: run(SLEEP, stream=False, capture_output=True, echo=False), id="unsplit"),
    pytest.param(lambda: run_collapsed(SLEEP), id="collapsed"),
    pytest.param(lambda: main.run_lines(SLEEP, on_line=print), id="run-lines"),
    pytest.param(lambda: ParallelCliTaskRunner(TASKS).run(), id="parallel-batch"),
    pytest.param(
        lambda: SequentialCliTaskRunner(TASKS, stream=False).run(), id="captured-sequential-batch"
    ),
    pytest.param(_call_together, id="call-together"),
    pytest.param(lambda: Sleeping().rest(concurrency=2), id="parallel-steps"),
]
every_signal = pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])


@pytest.fixture
def signal_soon() -> Generator[Callable[[signal.Signals], None]]:
    timers: list[threading.Timer] = []

    def send(signum: signal.Signals) -> None:
        timers.append(threading.Timer(0.5, os.kill, (os.getpid(), signum)))
        timers[-1].start()

    yield send
    for timer in timers:
        timer.cancel()
        timer.join()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
class TestASignalDuringARun:
    @pytest.mark.parametrize("wait", WAITS)
    @pytest.mark.slow
    def test_ctrl_c_ends_the_wait(
        self,
        wait: Callable[[], object],
        real_ctx: Context,
        signal_soon: Callable[[signal.Signals], None],
    ) -> None:
        started = time.monotonic()

        with real_ctx, pytest.raises(KeyboardInterrupt):
            signal_soon(signal.SIGINT)
            wait()

        assert time.monotonic() - started < 4

    @pytest.mark.slow
    def test_sigterm_ends_the_wait_for_an_interactive_command(
        self, signal_soon: Callable[[signal.Signals], None]
    ) -> None:
        started = time.monotonic()

        with pytest.raises(SystemExit) as raised, sigterm_interrupts():
            signal_soon(signal.SIGTERM)
            run(SLEEP, interactive=True, echo=False)

        assert raised.value.code == SIGTERM_EXIT_CODE
        assert time.monotonic() - started < 4

    @every_signal
    @pytest.mark.parametrize(
        ("look", "redact"),
        [
            ({"capture_output": True}, False),
            ({"capture_output": True, "stream": True}, False),
            ({}, False),
            ({"capture_output": True}, True),
            ({}, True),
        ],
        ids=["quiet", "shown", "live", "redacted-quiet", "redacted-live"],
    )
    @pytest.mark.slow
    def test_no_error_in_the_chain_names_the_command(
        self,
        look: dict[str, Any],
        redact: bool,
        signum: signal.Signals,
        signal_soon: Callable[[signal.Signals], None],
    ) -> None:
        with pytest.raises((KeyboardInterrupt, SystemExit)) as raised, sigterm_interrupts():
            signal_soon(signum)
            run(SLEEP, echo=False, redact=redact, **look)

        assert "sleep" not in all_an_error_holds(raised.value)

    @pytest.mark.parametrize(
        ("look", "signum"),
        [
            pytest.param({"capture_output": True}, signal.SIGINT, id="quiet-SIGINT"),
            pytest.param({}, signal.SIGTERM, id="live-SIGTERM"),
            pytest.param(
                {"capture_output": True}, signal.SIGTERM, id="quiet-SIGTERM", marks=pytest.mark.slow
            ),
            pytest.param({}, signal.SIGINT, id="live-SIGINT", marks=pytest.mark.slow),
        ],
    )
    def test_a_redacted_command_stays_hidden_when_the_signal_comes_after_its_timeout(
        self, look: dict[str, Any], signum: signal.Signals, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stop = core.stop

        def signalled(*args: Any) -> None:
            os.kill(os.getpid(), signum)
            stop(*args)

        monkeypatch.setattr(core, "stop", signalled)

        with pytest.raises((KeyboardInterrupt, SystemExit)) as raised, sigterm_interrupts():
            run(SLEEP, echo=False, redact=True, timeout=0.2, **look)

        assert "sleep" not in all_an_error_holds(raised.value)

    @pytest.mark.usefixtures("quick_stops")
    @pytest.mark.parametrize("stream", [False, True], ids=["quiet", "shown"])
    @pytest.mark.slow
    def test_ctrl_c_ends_a_capture_whose_helper_holds_the_output(
        self,
        stream: bool,
        tmp_path: Path,
        signal_soon: Callable[[signal.Signals], None],
    ) -> None:
        helper = tmp_path / "helper"
        started = time.monotonic()

        with pytest.raises(KeyboardInterrupt):
            signal_soon(signal.SIGINT)
            run(f"sleep 30 & echo $! > '{helper}'", capture_output=True, stream=stream, echo=False)

        # a helper may ignore the SIGINT, and the SIGTERM comes later
        assert time.monotonic() - started < 15
        with pytest.raises(ProcessLookupError):
            os.kill(int(helper.read_text()), 0)


# Python drops the exception of a Ctrl-C that lands in a weak reference's callback
@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(
    "call",
    [
        pytest.param(lambda: run(ECHO, capture_output=True, input="hi", echo=False), id="capture"),
        pytest.param(lambda: ParallelCliTaskRunner([CliTask("a", ECHO)]).run(), id="batch"),
    ],
)
@pytest.mark.slow
def test_no_ctrl_c_is_lost_in_the_clean_up_after_a_run(call: Callable[[], object]) -> None:
    lost_in: list[str] = []

    def look(frame: FrameType, event: str, _: object) -> None:
        is_callback = event == "call" and "weakref" in frame.f_code.co_filename.lower()
        if is_callback and signal.getsignal(signal.SIGINT) is signal.default_int_handler:
            lost_in.append(frame.f_code.co_name)

    sys.setprofile(look)
    try:
        call()
    finally:
        sys.setprofile(None)

    assert "_remove" not in lost_in
