import _thread
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from bake.ui.run.main import wait_interruptibly
from bake.ui.run.waiting import call_together


def interrupt_once_waiting(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    is_waiting = threading.Event()

    def wait(result: Callable[[float], object]) -> None:
        is_waiting.set()
        wait_interruptibly(result)

    def interrupt() -> None:
        assert is_waiting.wait(timeout=20)
        _thread.interrupt_main()

    # `bake.ui.run` is also a function, so a dotted path does not reach the module
    monkeypatch.setattr(sys.modules[call_together.__module__], "wait_interruptibly", wait)
    return interrupt


def wait_until(is_true: Callable[[], bool], *, timeout: float = 20) -> bool:
    deadline = time.monotonic() + timeout
    while not is_true():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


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
