import os
import pty
import subprocess
import sys
import threading
from collections.abc import Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path

from tests.utils.interrupt import wait_until


@dataclass
class OnATerminal:
    program: subprocess.Popen[bytes]
    follower: int
    screen: bytearray = field(default_factory=bytearray)


# as `on_a_terminal`, but nobody reads the terminal: once full, it takes no output
@contextmanager
def on_an_unread_terminal(script: str) -> Generator[subprocess.Popen[bytes]]:
    leader, follower = pty.openpty()
    program = subprocess.Popen(
        [sys.executable, "-c", script], preexec_fn=lambda: os.login_tty(follower)
    )
    os.close(follower)
    try:
        yield program
    finally:
        program.kill()
        # before the wait: a program ends only once its terminal took the output or is gone
        os.close(leader)
        program.wait()


# a Python script whose own terminal is a new one, read all the time: a full one holds the script up
@contextmanager
def on_a_terminal(script: str, read_after: Path | None = None) -> Generator[OnATerminal]:
    leader, follower = pty.openpty()
    program = subprocess.Popen(
        [sys.executable, "-c", script], preexec_fn=lambda: os.login_tty(follower)
    )
    run = OnATerminal(program, follower)

    def read() -> None:
        if read_after is not None:
            wait_until(read_after.exists, timeout=30)
        with suppress(OSError):
            while data := os.read(leader, 4096):
                run.screen.extend(data)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        yield run
    finally:
        program.kill()
        program.wait()
        os.close(follower)
        reader.join(timeout=5)
        os.close(leader)
