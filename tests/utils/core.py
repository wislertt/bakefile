import subprocess
import sys

from bake.ui.run.core import Command, End
from bake.ui.run.output import Keep


class Heard:
    # a display that notes what it is told
    def __init__(self, *, wants_lines: bool = False) -> None:
        self.wants_lines = wants_lines
        self.told: list[str] = []
        self.lines: list[bytes] = []
        self.pid = 0
        self.end: End | None = None

    def starting(self) -> None:
        self.told.append("starting")

    def started(self, pid: int) -> None:
        self.told.append("started")
        self.pid = pid

    def line(self, raw: bytes) -> None:
        self.told.append("line")
        self.lines.append(raw)

    def ended(self, end: End) -> None:
        self.told.append("ended")
        self.end = end


def sh(
    text: str,
    *,
    keep: Keep = Keep.NOTHING,
    show: bool = False,
    timeout: float | None = None,
    merged: bool = False,
    name: str | None = None,
) -> Command:
    return Command(
        ["/bin/sh", "-c", text],
        name or text,
        keep=keep,
        show=show,
        timeout=timeout,
        merged=merged,
    )


# a helper in a session of its own: it outlives its command, and no group signal reaches it
def helper(script: str) -> str:
    # its parent ends only once the session is there, so the group is empty when the command ends
    parts = (
        "import os; ready, tell = os.pipe()",
        "os.setsid() if os.fork() == 0 else (os.close(tell), os.read(ready, 1), os._exit(0))",
        "os.close(tell); os.close(ready)",
        script,
    )
    start = "; ".join(parts)
    return f'{sys.executable} -S -E -c "{start}"'


def running(mark: str) -> list[str]:
    listed = subprocess.run(
        ["ps", "-Ao", "stat=,args=", "-ww"], capture_output=True, text=True, check=True
    ).stdout
    return [line for line in listed.splitlines() if mark in line and not line.startswith("Z")]
