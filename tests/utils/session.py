import contextlib
import fcntl
import os
import pty
import select
import signal
import struct
import subprocess
import sys
import termios
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import Any, Self

LEADER = Path(__file__).with_name("session_leader.py")


def processes(mark: str) -> dict[int, str]:
    # every process whose arguments hold the mark, without the ones that only wait to be reaped
    # -ww: the readline of a system Python sets COLUMNS, and `ps` cuts its lines there
    listed = subprocess.run(
        ["ps", "-A", "-ww", "-o", "pid=,stat=,args="], capture_output=True, text=True, check=True
    ).stdout
    rows = (line.split(None, 2) for line in listed.splitlines())
    return {
        int(row[0]): row[2]
        for row in rows
        if len(row) == 3 and row[1][0] != "Z" and mark in row[2] and LEADER.name not in row[2]
    }


def left_running(find: Callable[[], dict[int, str]], *, within: float = 3) -> dict[int, str]:
    # a killed process needs a moment to go; one that was not stopped sleeps far longer than this
    end = time.monotonic() + within
    while (found := find()) and time.monotonic() < end:
        time.sleep(0.05)
    return found


def kill(pids: Iterable[int]) -> None:
    for pid in pids:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


class Session:
    # a program on a terminal of its own, as a shell starts it; `pipes` take its stdout or stderr
    def __init__(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str],
        cwd: Path,
        pipes: Sequence[str] = (),
        reads: bool = True,
    ) -> None:
        self.reads = reads
        self.text = {"tty": bytearray(), "out": bytearray(), "err": bytearray()}
        self.code: int | None = None
        self.terminal, self._follower = pty.openpty()
        fcntl.ioctl(self._follower, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 160, 0, 0))
        self._open = {self.terminal: "tty"}
        ends = {"out": self._follower, "err": self._follower}
        for name in pipes:
            reader, ends[name] = os.pipe()
            self._open[reader] = name
        self._told, tell = os.pipe()
        self.settings_before = self.settings()
        self._leader = subprocess.Popen(
            [sys.executable, "-S", "-E", str(LEADER), str(tell), *argv],
            stdin=self._follower,
            stdout=ends["out"],
            stderr=ends["err"],
            env=dict(env),
            cwd=cwd,
            pass_fds=[tell],
            start_new_session=True,
        )
        for descriptor in (tell, *(ends[name] for name in pipes)):
            os.close(descriptor)
        self.pid = self._next_number()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def settings(self) -> list[Any]:
        settings = termios.tcgetattr(self._follower)
        # set by the kernel itself when a program turns ICANON on again
        settings[3] &= ~getattr(termios, "PENDIN", 0)
        return settings

    def _next_number(self) -> int:
        line = b""
        while not line.endswith(b"\n"):
            got = os.read(self._told, 1)
            assert got, "the program did not start"
            line += got
        return int(line)

    def _pump(self, seconds: float) -> None:
        if not self.reads:
            time.sleep(seconds)
            return
        for descriptor in select.select(list(self._open), [], [], seconds)[0]:
            try:
                got = os.read(descriptor, 65536)
            except OSError:
                got = b""
            self.text[self._open[descriptor]] += got
            if not got:
                del self._open[descriptor]
                if descriptor != self.terminal:
                    os.close(descriptor)

    def until(self, is_true: Callable[[], object], *, timeout: float) -> bool:
        end = time.monotonic() + timeout
        while not is_true():
            if time.monotonic() > end:
                return False
            self._pump(0.004)
        return True

    def ended(self) -> bool:
        if self.code is None and select.select([self._told], [], [], 0)[0]:
            self.code = self._next_number()
        return self.code is not None

    def end(self, *, timeout: float = 60) -> int:
        assert self.until(self.ended, timeout=timeout), f"still runs: {self.shown()}"
        self.read_the_rest()
        assert self.code is not None
        return self.code

    def read_the_rest(self) -> None:
        self.reads = True
        self.until(lambda: False, timeout=0.05)

    def press_ctrl_c(self) -> None:
        os.write(self.terminal, b"\x03")

    def signal_group(self, number: int) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self.pid, number)

    def signal(self, number: int) -> None:
        if not self.ended():
            os.kill(self.pid, number)

    def shown(self) -> str:
        parts = (f"--- {name}\n{bytes(text[-3000:])!r}" for name, text in self.text.items() if text)
        return "\n".join(parts)

    def close(self) -> None:
        if not self.ended():
            self.signal_group(signal.SIGKILL)
        # before the wait: macOS keeps a dying session leader until its terminal is read or gone
        self._leader.kill()
        for descriptor in {*self._open, self.terminal, self._follower, self._told}:
            os.close(descriptor)
        self._leader.wait()
