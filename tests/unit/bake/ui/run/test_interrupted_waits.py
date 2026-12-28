import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any, Unpack
from unittest import mock

import pytest

from bake import Bakebook, Context, Step, SteppedOptions, Steps, stepped_command
from bake.ui.run import CliTask, ParallelCliTaskRunner, SequentialCliTaskRunner, main, run
from bake.ui.run.splitter import OutputSplitter
from bake.ui.run.waiting import Call, call_together
from bake.utils._sigterm import SIGTERM_EXIT_CODE, InterruptOnce, sigterm_interrupts
from tests.utils.errors import all_an_error_holds
from tests.utils.relay import run_on_a_pty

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
    pytest.param(lambda: run_on_a_pty(SLEEP), id="pty"),
    pytest.param(
        lambda: run(SLEEP, stream=True, capture_output=True, echo=False), id="shown-capture"
    ),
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
SPLIT = {
    "pty": run_on_a_pty,
    "split-pipe": lambda cmd: main._run_with_split(cmd, True, None, capture_output=False),
    "shown-capture": lambda cmd: main._run_with_split(cmd, True, None, capture_output=True),
}
every_split = pytest.mark.parametrize("split", SPLIT.values(), ids=SPLIT)

every_look = pytest.mark.parametrize(
    "look",
    [{"capture_output": True}, {"capture_output": True, "stream": True}, {}],
    ids=["quiet", "shown", "live"],
)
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

    def test_sigterm_ends_the_wait_for_an_interactive_command(
        self, signal_soon: Callable[[signal.Signals], None]
    ) -> None:
        started = time.monotonic()

        with pytest.raises(SystemExit) as raised, sigterm_interrupts():
            signal_soon(signal.SIGTERM)
            run(SLEEP, interactive=True, echo=False)

        assert raised.value.code == SIGTERM_EXIT_CODE
        assert time.monotonic() - started < 4

    @pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
    def test_a_signal_does_not_cut_short_the_call_it_arrives_in(
        self, signum: signal.Signals, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        communicate = subprocess.Popen.communicate
        went_on: list[bool] = []

        def signalled(proc: subprocess.Popen[bytes], *args: Any, **kwargs: Any) -> object:
            if not went_on:
                signal.raise_signal(signum)
                went_on.append(True)
            return communicate(proc, *args, **kwargs)

        monkeypatch.setattr(subprocess.Popen, "communicate", signalled)

        with pytest.raises((KeyboardInterrupt, SystemExit)), sigterm_interrupts():
            run(SLEEP, stream=False, capture_output=True, echo=False)

        assert went_on == [True]

    @every_signal
    @every_look
    @pytest.mark.parametrize("redact", [False, True])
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

    @every_signal
    @every_look
    def test_a_redacted_command_stays_hidden_when_the_signal_comes_after_its_timeout(
        self, look: dict[str, Any], signum: signal.Signals, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        kill_process_tree = main._kill_process_tree

        def signalled(proc: subprocess.Popen[bytes], once: InterruptOnce | None = None) -> None:
            signal.raise_signal(signum)
            kill_process_tree(proc, once)

        monkeypatch.setattr(main, "_kill_process_tree", signalled)

        with pytest.raises((KeyboardInterrupt, SystemExit)) as raised, sigterm_interrupts():
            run(SLEEP, echo=False, redact=True, timeout=0.2, **look)

        assert "sleep" not in all_an_error_holds(raised.value)

    @every_split
    def test_a_second_ctrl_c_ends_the_wait_for_a_helper_that_holds_the_output(
        self, split: Callable[[str], object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        helper = tmp_path / "helper"
        threads = set(threading.enumerate())
        wait_no_reap = main._wait_no_reap
        second = threading.Timer(1, lambda: os.kill(os.getpid(), signal.SIGINT))

        def interrupt_after_exit(
            proc: subprocess.Popen[bytes], timeout: float | None, once: InterruptOnce
        ) -> None:
            wait_no_reap(proc, timeout, once)
            signal.raise_signal(signal.SIGINT)
            second.start()

        monkeypatch.setattr(main, "_wait_no_reap", interrupt_after_exit)
        started = time.monotonic()

        try:
            with pytest.raises(KeyboardInterrupt):
                split(f"sleep 8 & echo $! > '{helper}'")
            elapsed = time.monotonic() - started
        finally:
            second.cancel()
            os.kill(int(helper.read_text()), signal.SIGKILL)
            # a reader left running takes the data of a later test that patches `os.read`
            for reader in set(threading.enumerate()) - threads:
                reader.join(timeout=20)

        assert elapsed < 4

    @pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
    @every_split
    def test_a_signal_ends_the_write_of_the_last_newline_to_a_stalled_terminal(
        self,
        split: Callable[[str], object],
        signum: signal.Signals,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        still_stalled: list[bool] = []

        def write(data: bytes) -> None:
            if data == b"\n":
                signal.raise_signal(signum)
                # a real stalled write starts again here, and nothing ends it
                still_stalled.append(True)

        stdout = mock.Mock(**{"fileno.side_effect": OSError, "buffer.write.side_effect": write})
        monkeypatch.setattr(sys, "stdout", stdout)

        with pytest.raises((KeyboardInterrupt, SystemExit)), sigterm_interrupts():
            split("printf x")

        assert still_stalled == []

    def test_ctrl_c_ends_the_rescue_of_output_that_a_helper_keeps_writing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stop = tmp_path / "stop"
        rescue_pending = OutputSplitter.rescue_pending
        finalize = OutputSplitter.finalize

        def interrupt_then_rescue(*args: Any) -> None:
            signal.raise_signal(signal.SIGINT)
            rescue_pending(*args)

        def stop_then_finalize(*args: Any) -> None:
            stop.touch()
            finalize(*args)

        monkeypatch.setattr(OutputSplitter, "rescue_pending", interrupt_then_rescue)
        monkeypatch.setattr(OutputSplitter, "finalize", stop_then_finalize)
        writer = (
            "import os, time\n"
            "for _ in range(1500):\n"
            f'    if os.path.exists("{stop}"): break\n'
            "    print(flush=True); time.sleep(0.002)"
        )
        started = time.monotonic()

        with pytest.raises(KeyboardInterrupt):
            run_on_a_pty(f"'{sys.executable}' -c '{writer}' & sleep 0.3")

        assert time.monotonic() - started < 2


def _keeps_waiting(wait: Callable[[], None], error: Exception) -> Callable[[float], None]:
    def wait_a_slice(_seconds: float) -> None:
        wait()
        raise error

    return wait_a_slice


class TestASignalRecordedDuringAWait:
    @pytest.fixture
    def once(self) -> InterruptOnce:
        return InterruptOnce()

    @pytest.fixture
    def signal_on_second_pass(self, once: InterruptOnce) -> Callable[[], None]:
        passes = 0

        def on_pass() -> None:
            nonlocal passes
            passes += 1
            if passes == 2:
                once.interrupt(KeyboardInterrupt)
            assert passes < 4, "the wait went on after the signal"

        return on_pass

    def test_wait_interruptibly(
        self, once: InterruptOnce, signal_on_second_pass: Callable[[], None]
    ) -> None:
        with pytest.raises(KeyboardInterrupt):
            main.wait_interruptibly(_keeps_waiting(signal_on_second_pass, TimeoutError()), once)

    def test_wait_in_slices(
        self, once: InterruptOnce, signal_on_second_pass: Callable[[], None]
    ) -> None:
        still_running = subprocess.TimeoutExpired("sleep", 0.1)

        with pytest.raises(KeyboardInterrupt):
            main._wait_in_slices(_keeps_waiting(signal_on_second_pass, still_running), None, once)

    def test_wait_in_slices_ends_a_real_timeout_with_its_full_value(
        self, once: InterruptOnce
    ) -> None:
        def wait(seconds: float) -> None:
            time.sleep(seconds)
            raise subprocess.TimeoutExpired("sleep", seconds, output=b"out", stderr=b"err")

        with pytest.raises(subprocess.TimeoutExpired) as raised:
            main._wait_in_slices(wait, 0.25, once)

        error = raised.value
        assert error.args == ("sleep", 0.25)
        assert (error.timeout, error.output, error.stderr) == (0.25, b"out", b"err")

    def test_join(self, once: InterruptOnce, signal_on_second_pass: Callable[[], None]) -> None:
        thread = mock.Mock(spec=threading.Thread)
        thread.join.side_effect = lambda _seconds: signal_on_second_pass()

        with pytest.raises(KeyboardInterrupt):
            main._join(thread, once)

    def test_wait_no_reap(
        self,
        once: InterruptOnce,
        signal_on_second_pass: Callable[[], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        proc = mock.Mock(spec=subprocess.Popen, pid=1)
        proc.poll.side_effect = signal_on_second_pass
        monkeypatch.setattr(main, "_process_is_exiting", lambda _pid: proc.poll())

        with pytest.raises(KeyboardInterrupt):
            main._wait_no_reap(proc, None, once)

    @pytest.mark.parametrize("busy", [False, True], ids=["output", "reader-busy"])
    def test_rescue_pending(
        self,
        busy: bool,
        once: InterruptOnce,
        signal_on_second_pass: Callable[[], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        splitter = OutputSplitter(stream=False)
        lock = mock.MagicMock()

        def locked() -> bool:
            signal_on_second_pass()
            return busy

        lock.locked.side_effect = locked
        monkeypatch.setattr(splitter, "_fd_lock", lambda _fd: lock)
        monkeypatch.setattr(splitter, "_try_select_read", lambda _fd, _timeout: (True, True))
        monkeypatch.setattr(splitter, "_handle_data", lambda *_: True)

        with Path(os.devnull).open("rb") as pipe, pytest.raises(KeyboardInterrupt):
            splitter.rescue_pending([pipe.fileno()], [(None, [], "stdout")], once)
