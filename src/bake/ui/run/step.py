import subprocess
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

import typer
from rich.live import Live
from rich.text import Text

from bake.ui import console
from bake.ui.look import (
    MARKS,
    cmd_line,
    gutter_block,
    print_lines,
    result_line,
    start_line,
    to_ansi,
)
from bake.ui.run.display import (
    MAX_LIVE_WIDTH,
    BatchDisplay,
    Entry,
    EntryEnded,
    EntryStarted,
    EntryWrote,
    LiveFrame,
)
from bake.utils.settings import bake_settings

COLLAPSE_LINES = 8
GUTTER_WIDTH = 4

__all__ = [
    "COLLAPSE_LINES",
    "StepWindow",
    "Window",
    "current_step",
    "exit_code_of",
    "fit_result",
    "step",
]


def _make_live(frame: LiveFrame) -> Live:
    return Live(
        frame,
        console=console.err,
        refresh_per_second=12.5,
        transient=True,
        redirect_stdout=False,
        redirect_stderr=False,
    )


def fit_result(name: str, exit_code: int, seconds: float, *, name_width: int = 0) -> Text:
    # cut the name, not the `exit N  time` tail, so the line fits under the gutter
    tail = len(result_line("", exit_code, seconds).plain)
    room = min(console.err.size.width, MAX_LIVE_WIDTH) - GUTTER_WIDTH - tail
    if len(name) > room:
        name = name[: max(10, room) - len(MARKS.ellipsis)] + MARKS.ellipsis
    return result_line(name, exit_code, seconds, name_width=min(name_width, max(10, room)))


class Window:
    # what a step shows while it runs and keeps for a failure: one row of a live display
    def __init__(
        self, display: BatchDisplay | None, index: int, lock: threading.Lock, *, trim: bool = True
    ) -> None:
        self._display = display
        self._index = index
        self._lock = lock
        # trimmed, a failure prints a line per finished command and the rest whole
        self._trim = trim
        self.record: list[str] = []
        self._command_at = 0
        self._command_name = ""
        self._command_echo = True

    @property
    def live(self) -> bool:
        return self._display is not None

    def wrote(self, line: str) -> None:
        with self._lock:
            self.record.append(line)
            if self._display is not None:
                self._display.apply(EntryWrote(self._index, line))

    def command_started(self, name: str, *, echo: bool) -> None:
        self._command_at = len(self.record)
        self._command_name, self._command_echo = name, echo
        if echo:
            self.wrote(to_ansi(cmd_line(name)))

    def command_ended(self, result: Text, *, keep_output: bool, show: bool) -> None:
        with self._lock:
            if keep_output and not self._command_echo:
                # a failure names its command even when the command ran quietly
                self.record.insert(self._command_at, to_ansi(cmd_line(self._command_name)))
            elif not keep_output and self._trim:
                del self.record[self._command_at :]
        if keep_output or show:
            self.wrote(to_ansi(result))

    def process_started(self, proc: subprocess.Popen) -> None:
        _ = proc

    def pause(self) -> None:
        raise RuntimeError(
            "An interactive command cannot run in a parallel step: the terminal is shared. "
            "Take parallel=True off the step."
        )

    def resume(self) -> None:
        pass


class StepWindow(Window):
    # one live window over every command of a collapsing step and the steps folded into it
    def __init__(self, name: str, *, name_width: int = 0) -> None:
        display = BatchDisplay(
            [Entry(name, None)],
            window=COLLAPSE_LINES,
            show_fail_output=False,
            name_width=name_width,
        )
        display.apply(EntryStarted(0, 0.0))
        super().__init__(display, 0, threading.Lock())
        self._shown = display
        self._t0 = time.monotonic()
        self.resume()

    def pause(self) -> None:
        self._live.stop()

    def resume(self) -> None:
        # a new Live: a restarted one first erases as many lines as it drew before, now output
        self._live = _make_live(LiveFrame(self._shown, self._lock, self._now))
        self._live.start()

    def close(self, exit_code: int, seconds: float) -> None:
        self._live.stop()
        with self._lock:
            lines = self._shown.apply(EntryEnded(0, exit_code, seconds))
        if exit_code:
            lines += gutter_block(self.record)
        print_lines(console.err, lines)

    def _now(self) -> float:
        return time.monotonic() - self._t0


@dataclass(frozen=True, slots=True)
class _Step:
    window: Window | None


_current: ContextVar[_Step | None] = ContextVar("bake_step", default=None)


def current_step() -> _Step | None:
    return _current.get()


def exit_code_of(exc: BaseException) -> int:
    match exc:
        case typer.Exit():
            return exc.exit_code
        case subprocess.CalledProcessError():
            return exc.returncode or 1
        case SystemExit(code=int() as code):
            return code
        case SystemExit(code=None):
            return 0
        case KeyboardInterrupt():
            return 130
        case _:
            return 1


def _print_marker(marker: str) -> None:
    console.err.print(marker, markup=False, highlight=False, emoji=False)


def _open(
    name: str, folded: Window | None, group: bool, collapse: bool, name_width: int
) -> StepWindow | None:
    if folded is not None:
        folded.wrote(to_ansi(start_line(name, None)))
    elif group:
        _print_marker(f"::group::{name}")
    elif collapse and console.err.is_interactive:
        return StepWindow(name, name_width=name_width)
    else:
        print_lines(console.err, [start_line(name, None)])
    return None


def _close(
    name: str,
    exit_code: int,
    seconds: float,
    own: StepWindow | None,
    group: bool,
    name_width: int,
) -> None:
    if own is not None:
        own.close(exit_code, seconds)
    else:
        if group:
            _print_marker("::endgroup::")
        print_lines(console.err, [result_line(name, exit_code, seconds, name_width=name_width)])
        # a block ends with a blank line; a collapsed step is a row, and rows stack
        console.err.print()


def _end(
    name: str,
    exit_code: int,
    seconds: float,
    folded: Window | None,
    own: StepWindow | None,
    group: bool,
    name_width: int,
) -> None:
    if folded is not None:
        folded.wrote(to_ansi(fit_result(name, exit_code, seconds, name_width=name_width)))
    else:
        _close(name, exit_code, seconds, own, group, name_width)


@contextmanager
def step(
    name: str, *, collapse: bool = False, dry_run: bool = False, name_width: int = 0
) -> Generator[None]:
    outer = _current.get()
    t0 = time.monotonic()
    folded = outer.window if outer is not None else None
    group = outer is None and bake_settings.github_actions
    # a dry run prints each command, which a collapsing window would hide
    own = _open(name, folded, group, collapse and not dry_run, name_width)
    token = _current.set(_Step(own or folded))
    exit_code = 0
    try:
        yield
    except BaseException as exc:
        exit_code = exit_code_of(exc)
        raise
    finally:
        _current.reset(token)
        _end(name, exit_code, time.monotonic() - t0, folded, own, group, name_width)
