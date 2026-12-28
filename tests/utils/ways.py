import fcntl
import os
import pickle
import pty
import re
import shutil
import struct
import subprocess
import sys
import termios
import threading
from collections.abc import Generator, Iterable, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, NamedTuple

import pytest

from bake import strip_ansi
from tests.utils.interrupt import wait_until

PROGRAM = Path(__file__).with_name("ways_program.py")
BAKE = Path(sys.executable).with_name("bake")

Call = tuple[Any, dict[str, Any]]


class Way(NamedTuple):
    place: str = "program"
    options: Mapping[str, Any] = MappingProxyType({})
    terminal: bool = False


CAPTURE = {"capture_output": True}
WAYS = {
    "plain": Way(),
    "quiet": Way(options={"stream": False}),
    "captured": Way(options=CAPTURE),
    "shown": Way(options={**CAPTURE, "stream": True}),
    # a window is drawn only on a terminal
    "collapsed": Way(options={"collapse": True}, terminal=True),
    "collapsed-capture": Way(options={**CAPTURE, "collapse": True}, terminal=True),
    "interactive": Way(options={"interactive": True}),
    "thread": Way("thread"),
    "thread-captured": Way("thread", CAPTURE),
    "script": Way("script"),
    "script-captured": Way("script", CAPTURE),
    "step": Way("step", terminal=True),
    "step-captured": Way("step", CAPTURE, terminal=True),
    "parallel": Way("parallel", terminal=True),
    "parallel-captured": Way("parallel", CAPTURE, terminal=True),
}
ALL = tuple(WAYS)
CAPTURES = tuple(name for name, way in WAYS.items() if "capture_output" in way.options)
IN_BAKE = ("bare", "step", "parallel")


def ways(names: Iterable[str]) -> Any:
    return pytest.mark.parametrize("way", list(names))


@dataclass
class Program:
    process: subprocess.Popen[bytes]
    here: Path
    leader: int | None
    terminal: str = ""
    screen: bytearray = field(default_factory=bytearray)
    marks_on_screen: bool = True

    @property
    def told(self) -> dict[str, Any]:
        return pickle.loads((self.here / "told").read_bytes())

    def outcome(self, name: str) -> SimpleNamespace:
        return SimpleNamespace(**self.told[name])

    def printed(self, name: str) -> str:
        # what stood on the terminal, or in the file of stderr, while the call ran
        raw = bytes(self.screen) if self.leader is not None else (self.here / "err").read_bytes()
        text = strip_ansi(raw.decode(errors="replace")).replace("\r\n", "\n")
        return text.split(f"<{name}>\n", 1)[1].split(f"</{name}>\n", 1)[0]

    # what a person still sees of a call once it ended, with every time as `T`
    def seen(self, name: str = "") -> list[str]:
        if self.leader is None:
            lines = strip_ansi((self.here / "err").read_text(encoding="utf-8")).split("\n")
        else:
            lines = _draw(self.screen.decode(errors="replace"))
        lines = [re.sub(r"  \d+\.\ds$", "  T", line) for line in lines]
        return lines[lines.index(f"<{name}>") + 1 : lines.index(f"</{name}>")] if name else lines

    # everything the call may leave behind outside its result
    def leaves(self, name: str) -> str:
        log = self.here / "log"
        shown = (self.here / "err").read_bytes() if self.leader is None else bytes(self.screen)
        out = b"" if self.leader is not None else self.out()
        texts = [text.decode(errors="replace") for text in (shown, out)]
        outcome = self.outcome(name)
        texts += [outcome.held, outcome.said_by_check]
        return "\n".join([*texts, log.read_text(encoding="utf-8") if log.exists() else ""])

    def out(self) -> bytes:
        return (self.here / "out").read_bytes()

    def press_ctrl_c(self) -> None:
        assert self.leader is not None
        os.write(self.leader, b"\x03")

    # to draw 80,000 lines again takes 25 s on a busy CI runner with Python 3.11
    def end(self, timeout: float = 90) -> int:
        code = self.process.wait(timeout)
        if self.leader is not None and self.marks_on_screen:
            assert wait_until(lambda: self._last_mark() in self.screen, timeout=5)
        return code

    def _last_mark(self) -> bytes:
        *_, last = pickle.loads((self.here / "cases").read_bytes())
        return f"</{last}>".encode() if (self.here / "told").exists() else b""


def _draw(text: str) -> list[str]:
    lines, row, column = [""], 0, 0
    for part in re.findall(r"\x1b\[[0-?]*[A-Za-z]|[\r\n]|[^\x1b\r\n]+|\x1b", text):
        if part == "\n":
            row += 1
            lines += [""] * (row + 1 - len(lines))
        elif part == "\r":
            column = 0
        elif part.startswith("\x1b"):
            if part.endswith("A"):
                row = max(0, row - int(part[2:-1] or 1))
            elif part.endswith("K"):
                lines[row] = "" if part[2:-1] == "2" else lines[row][:column]
        else:
            lines[row] = lines[row][:column].ljust(column) + part + lines[row][column + len(part) :]
            column += len(part)
    return [line.rstrip() for line in lines]


def _environment(here: Path, way: Way, given: Mapping[str, str]) -> dict[str, str]:
    dropped = ("CI", "GITHUB_ACTIONS", "NO_COLOR", "FORCE_COLOR", "CLICOLOR", "CLICOLOR_FORCE")
    kept = {
        name: value
        for name, value in os.environ.items()
        if name not in (*dropped, "COLUMNS", "LINES") and not name.startswith("_BAKE_")
    }
    ours = {"WAYS_HERE": str(here), "WAYS_PLACE": way.place, "WAYS_SETUP": ""}
    return {**kept, "TERM": "xterm-256color", **ours, **given}


def _argv(here: Path, way: Way, *, in_bake: bool, flags: tuple[str, ...]) -> list[str]:
    if not in_bake and way.place not in IN_BAKE:
        # -P: the folder of the helpers must not hide an installed package
        return [sys.executable, "-P", str(PROGRAM)]
    shutil.copy(PROGRAM, here / "bakefile.py")
    return [str(BAKE), "-C", str(here), *flags, way.place if way.place in IN_BAKE else "here"]


@contextmanager
def playing(
    here: Path,
    way: str | Way,
    calls: Mapping[str, Call],
    *,
    env: Mapping[str, str] | None = None,
    terminal: bool | None = None,
    in_bake: bool = False,
    flags: tuple[str, ...] = (),
) -> Generator[Program]:
    way = WAYS[way] if isinstance(way, str) else way
    here.mkdir(exist_ok=True)
    told = {name: (cmd, {**way.options, **options}) for name, (cmd, options) in calls.items()}
    (here / "cases").write_bytes(pickle.dumps(told))
    argv = _argv(here, way, in_bake=in_bake, flags=flags)
    variables = _environment(here, way, env or {})
    if way.terminal if terminal is None else terminal:
        with _on_a_terminal(argv, here, variables) as program:
            yield program
        return
    with (here / "out").open("wb") as out, (here / "err").open("wb") as err:
        process = subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=variables, cwd=here
        )
    try:
        yield Program(process, here, None)
    finally:
        process.kill()
        process.wait()


@contextmanager
def _on_a_terminal(argv: list[str], here: Path, env: dict[str, str]) -> Generator[Program]:
    leader, follower = pty.openpty()
    fcntl.ioctl(follower, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 200, 0, 0))
    process = subprocess.Popen(argv, preexec_fn=lambda: os.login_tty(follower), env=env, cwd=here)
    program = Program(process, here, leader, os.ttyname(follower))
    program.marks_on_screen = "WAYS_STDERR" not in env

    def read() -> None:
        with suppress(OSError):
            while data := os.read(leader, 65536):
                program.screen.extend(data)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        yield program
    finally:
        process.kill()
        process.wait()
        os.close(follower)
        reader.join(timeout=5)
        os.close(leader)


def play(here: Path, way: str | Way, calls: Mapping[str, Call], **options: Any) -> Program:
    with playing(here, way, calls, **options) as program:
        program.end()
    return program
