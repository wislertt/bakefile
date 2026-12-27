import _thread
import os
import signal
import subprocess
import sys
import threading
import time
import weakref
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from bake.ui.run.main import wait_interruptibly
from bake.ui.run.waiting import call_together
from bake.utils._sigterm import InterruptOnce


def interrupt_once_waiting(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    is_waiting = threading.Event()

    def wait(result: Callable[[float], object], once: InterruptOnce) -> None:
        is_waiting.set()
        wait_interruptibly(result, once)

    def interrupt() -> None:
        assert is_waiting.wait(timeout=20)
        _thread.interrupt_main()

    # `bake.ui.run` is also a function, so a dotted path does not reach the module
    monkeypatch.setattr(sys.modules[call_together.__module__], "wait_interruptibly", wait)
    return interrupt


class _Node:
    pass


def drop_signal(signum: signal.Signals) -> None:
    # Python ignores an exception raised in a weakref callback
    node = _Node()
    ref = weakref.ref(node, lambda _: signal.raise_signal(signum))
    del node
    assert ref() is None


def drop_first_signal(monkeypatch: pytest.MonkeyPatch, signum: signal.Signals) -> None:
    release = InterruptOnce.release

    def release_then_drop(once: InterruptOnce) -> None:
        release(once)
        if threading.current_thread() is threading.main_thread():
            drop_signal(signum)

    monkeypatch.setattr(InterruptOnce, "release", release_then_drop)


def wait_until(is_true: Callable[[], bool], *, timeout: float = 20) -> bool:
    deadline = time.monotonic() + timeout
    while not is_true():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


class SecondCtrlC:
    # sends the first Ctrl-C while `module` waits for its commands, the second a few events later
    def __init__(self, monkeypatch: pytest.MonkeyPatch, module: ModuleType, commands: int) -> None:
        self._commands = commands
        self._started: list[subprocess.Popen[bytes]] = []
        self._events_left = 0
        monkeypatch.setattr(module, "wait_interruptibly", self._interrupt)

    def started(self, proc: subprocess.Popen[bytes]) -> None:
        self._started.append(proc)

    def _interrupt(self, _wait: object, _once: object) -> None:
        assert wait_until(lambda: len(self._started) == self._commands)
        try:
            signal.raise_signal(signal.SIGINT)
        finally:
            sys.setprofile(self._signal_again)

    def _signal_again(self, _frame: object, _event: str, _arg: object) -> None:
        self._events_left -= 1
        if self._events_left == 0:
            signal.raise_signal(signal.SIGINT)

    def check(self, run: Callable[[], object]) -> None:
        for events_before_second in range(1, 62, 5):
            self._events_left = events_before_second
            self._started.clear()
            try:
                with pytest.raises(KeyboardInterrupt):
                    run()
            finally:
                sys.setprofile(None)
                returncodes = [proc.returncode for proc in self._started]
                for proc in self._started:
                    proc.kill()
                    proc.wait()

            assert self._events_left <= 0
            expected = [-signal.SIGTERM] * self._commands
            assert returncodes == expected, events_before_second


def _has_ended(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def sigterm_bake_while_it_runs(body: str, tmp_path: Path) -> tuple[int, list[bool]]:
    return signal_bake_while_it_runs(signal.SIGTERM, body, tmp_path)


def signal_bake_while_it_runs(
    signum: signal.Signals, body: str, tmp_path: Path
) -> tuple[int, list[bool]]:
    # `body` runs COMMAND, which writes its own pid and its helper's, then waits
    pids = tmp_path / "pids"
    command = f"sleep 30 & echo $$ $! > {pids}.new; mv {pids}.new {pids}; wait"
    script = (
        "from bake.ui import run\n"
        "from bake.utils._sigterm import sigterm_interrupts\n"
        f"COMMAND = ['sh', '-c', {command!r}]\n"
        "with sigterm_interrupts():\n"
        f"    {body}\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", script],
        env={**os.environ, "TTY_INTERACTIVE": "1"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        assert wait_until(pids.exists)
        proc.send_signal(signum)
        code = proc.wait(timeout=20)
    finally:
        proc.kill()
        proc.wait()
    started = [int(pid) for pid in pids.read_text().split()]
    ended = [wait_until(lambda pid=pid: _has_ended(pid), timeout=2) for pid in started]
    for pid, has_ended in zip(started, ended, strict=True):
        if not has_ended:
            os.kill(pid, signal.SIGKILL)
    return code, ended
