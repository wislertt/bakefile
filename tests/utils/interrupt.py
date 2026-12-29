import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from bake.ui.run.stopping import ONE_ASK, recorder

# seconds after which a stopped command gets each further signal, in the order of `stopping.py`
QUICK_STOPS = {"TERM_AT": 0.5, "UNSEEN_TERM_AT": 0.4, "TERM_AGAIN_AT": 0.75, "KILL_AT": 1.0}
# the same for a test's own script
STOP_QUICKLY = f"from bake.ui.run import stopping\nvars(stopping).update({QUICK_STOPS})\n"


def wait_until(is_true: Callable[[], bool], *, timeout: float = 20) -> bool:
    deadline = time.monotonic() + timeout
    while not is_true():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


def ctrl_c_once(is_ready: Callable[[], bool], times: int = 1) -> None:
    def press() -> None:
        wait_until(is_ready)
        for left in reversed(range(times)):
            pressed = time.monotonic()
            signal.raise_signal(signal.SIGINT)
            if left:
                # a busy main thread notes it late, and two notes within ONE_ASK count as one
                wait_until(lambda since=pressed: bool(recorder.heard_since(since)))
                time.sleep(ONE_ASK + 0.05)

    threading.Thread(target=press, daemon=True).start()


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
        f"{STOP_QUICKLY}from bake.ui import run\n"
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
