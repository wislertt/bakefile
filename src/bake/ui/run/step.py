import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import copy_context
from dataclasses import dataclass

from rich.console import Console, ConsoleOptions, RenderableType, RenderResult
from rich.control import Control
from rich.live import Live
from rich.text import Text

from bake.ui import console
from bake.ui.line_parts import MAX_LIVE_WIDTH
from bake.ui.look import (
    MARKS,
    RowStatus,
    cmd_line,
    escape_command_data,
    gutter_block,
    print_lines,
    result_line,
    start_line,
    to_ansi,
    to_plain,
)
from bake.ui.run.apart import STEP, load
from bake.ui.run.display import (
    BatchDisplay,
    Entry,
    EntryEnded,
    EntryStarted,
    EntryWrote,
)
from bake.ui.run.open_step import OpenStep, current_step, open_step
from bake.ui.run.output import stuck_for
from bake.ui.run.result import exit_code, typer_exit
from bake.ui.run.stopping import JOIN_LIMIT
from bake.utils._sigterm import SIGTERM_EXIT_CODE, has_seen_sigterm
from bake.utils.environment import environment

COLLAPSE_LINES = 8
# fewer than a step alone gets: the rows that run together share the screen
ROW_LINES = 3
GUTTER_WIDTH = 4

INTERRUPTED_EXIT_CODE = 130

__all__ = [
    "COLLAPSE_LINES",
    "INTERRUPTED_EXIT_CODE",
    "ROW_INDENT",
    "ROW_LINES",
    "StepWindow",
    "Window",
    "current_step",
    "exit_code_of",
    "fit_result",
    "interrupted_exit_code",
    "mark_step",
    "print_thread_error",
    "print_unless_stuck",
    "step",
    "step_depth",
    "widen_step",
]


def _make_live(frame: RenderableType) -> Live:
    return Live(
        frame,
        console=console.err,
        refresh_per_second=12.5,
        transient=True,
        redirect_stdout=False,
        redirect_stderr=False,
    )


class _Ending(threading.Thread):
    is_dropped = False

    # a thread, since an interrupt inside `Live.stop` would wait there again for the terminal
    def __init__(self, work: Callable[[], None]) -> None:
        context = copy_context()
        super().__init__(target=context.run, args=(work,), name="bake-end", daemon=True)

    def wait(self, must_leave: Callable[[], bool] = lambda: False) -> None:
        try:
            while self.is_alive():
                self.join(0.05)
                if must_leave():
                    return
        except BaseException:
            # Python crashes at its end when a thread is still printing
            self.is_dropped = True
            self.join(0.1)
            raise


# for what a stopped program still has to say: a reader that reads gets all of it
def print_unless_stuck(show: Callable[[], None]) -> None:
    ending = _Ending(show)
    ending.start()
    ending.wait(lambda: stuck_for() > JOIN_LIMIT)


# another thread's stuck stream says nothing about this error, and only a stop is in a hurry
def print_thread_error(show: Callable[[], None], is_stopping: Callable[[], bool]) -> None:
    ending = _Ending(show)
    began = time.monotonic()
    ending.start()

    def must_leave() -> bool:
        waited = min(time.monotonic() - began, stuck_for(sys.__stderr__, ending.ident))
        return waited > JOIN_LIMIT and is_stopping()

    ending.wait(must_leave)


# an exception does not wait for a terminal that takes no output: the lines follow once it does
def print_end(show: Callable[[], None], live: Live | None = None) -> None:
    def end() -> None:
        if live is not None:
            live.stop()
        show()

    error = sys.exception()
    # `less` reads a pipe only when you scroll: an error waits for it, a stop does not
    is_stopped = has_seen_sigterm() or isinstance(error, KeyboardInterrupt)
    if is_stopped or (error is not None and console.err.is_terminal):
        print_unless_stuck(end)
        return
    if live is not None:
        stopping = _Ending(live.stop)
        stopping.start()
        stopping.wait()
    show()


def fit_result(
    name: str,
    exit_code: int,
    seconds: float,
    *,
    name_width: int = 0,
    status: RowStatus = "passed",
    state: str = "",
    note: str = "",
) -> Text:
    # cut the name, not the `exit N  time` tail, so the line fits under the gutter
    tail = len(result_line("", exit_code, seconds, status=status, state=state, note=note).plain)
    room = min(console.err.size.width, MAX_LIVE_WIDTH) - GUTTER_WIDTH - tail
    if len(name) > room:
        name = name[: max(10, room) - len(MARKS.ellipsis)] + MARKS.ellipsis
    return result_line(
        name,
        exit_code,
        seconds,
        name_width=min(name_width, max(10, room)),
        status=status,
        state=state,
        note=note,
    )


class Window:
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

    @property
    def interrupted(self) -> bool:
        return False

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

    def pause(self) -> None:
        pass  # no live rows to stop: only StepWindow redraws

    def resume(self) -> None:
        pass  # no live rows to restart: only StepWindow redraws

    def widen(self, name_width: int) -> None:
        _ = name_width


@dataclass(frozen=True, slots=True)
class _Nested:
    display: BatchDisplay
    lock: threading.Lock
    now: Callable[[], float]


class _StepFrame:
    def __init__(self, window: "StepWindow") -> None:
        self._window = window

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        lines = self._window.frame(options.max_width, console.size.height)
        yield from (to_plain(line) for line in lines) if console.no_color else lines


class StepWindow(Window):
    def __init__(self, name: str, *, name_width: int = 0, indent: int = 0) -> None:
        display = BatchDisplay(
            [Entry(name, None)],
            window=COLLAPSE_LINES,
            show_fail_output=False,
            name_width=name_width,
            indent=indent,
        )
        display.apply(EntryStarted(0, 0.0))
        super().__init__(display, 0, threading.Lock())
        self._shown = display
        # the rows of a batch run inside the step: printed under the step's row when it ends
        self._kept: list[Text] = []
        self._nested: _Nested | None = None
        self._t0 = time.monotonic()
        self.resume()

    @property
    def live(self) -> bool:
        # paused for an interactive command, the terminal is the command's: print, do not fold
        return not self._paused

    def pause(self) -> None:
        self._live.stop()
        self._paused = True

    def resume(self) -> None:
        # a new Live: a restarted one first erases as many lines as it drew before, now output
        self._live = _make_live(_StepFrame(self))
        self._live.start()
        self._paused = False

    def widen(self, name_width: int) -> None:
        with self._lock:
            self._shown.widen(name_width)

    def keep(self, lines: list[Text]) -> None:
        with self._lock:
            self._kept += lines

    @contextmanager
    def nest(
        self, display: BatchDisplay, lock: threading.Lock, now: Callable[[], float]
    ) -> Generator[None]:
        # one live area: the batch's running rows draw under the step's row
        self._nested = _Nested(display, lock, now)
        try:
            yield
        finally:
            self._nested = None

    def frame(self, width: int, height: int) -> list[Text]:
        with self._lock:
            own = self._shown.frame(width, height, self._now())
            kept = list(self._kept)
        nested = self._nested
        running: list[Text] = []
        if nested is not None:
            with nested.lock:
                # the rows share what the step's own lines leave of the terminal
                running = nested.display.frame(width, max(2, height - len(own)), nested.now())
        # the latest finished rows, as many as the terminal has room for
        room = max(0, height - 1 - len(own) - len(running))
        return [*own, *kept[len(kept) - min(room, len(kept)) :], *running]

    def close(
        self, exit_code: int, seconds: float, status: RowStatus = "passed", note: str = ""
    ) -> None:
        def show() -> None:
            with self._lock:
                lines = self._shown.apply(EntryEnded(0, exit_code, seconds, status, note))
                lines += self._kept
            if exit_code:
                lines += gutter_block(self.record)
            print_lines(console.err, lines)

        print_end(show, self._live)

    def _now(self) -> float:
        return time.monotonic() - self._t0


def step_depth() -> int:
    depth, step = 0, open_step.get()
    while step is not None:
        depth, step = depth + 1, step.outer
    return depth


def mark_step(status: RowStatus, note: str = "") -> None:
    step = open_step.get()
    if step is None:
        return
    step.status, step.note = status, note
    if status != "warned":
        return
    # a warning anywhere inside a step is a warning of that step too
    outer = step.outer
    while outer is not None:
        if outer.status == "passed":
            outer.status = "warned"
        outer = outer.outer


def widen_step(name_width: int) -> None:
    # a nested row wider than its step moves the step's time, and the rows after it, to line up
    step = open_step.get()
    if step is None or name_width <= step.name_width:
        return
    step.name_width = name_width
    if step.window is not None:
        step.window.widen(name_width)


def interrupted_exit_code() -> int:
    # not read from the exception: after a Ctrl-C, or in a worker, it does not name the SIGTERM
    return SIGTERM_EXIT_CODE if has_seen_sigterm() else INTERRUPTED_EXIT_CODE


def exit_code_of(exc: BaseException) -> int:
    exit_type = typer_exit()
    if exit_type is not None and isinstance(exc, exit_type):
        return exc.exit_code
    match exc:
        case subprocess.CalledProcessError():
            return exit_code(exc.returncode) or 1
        case SystemExit(code=int() as code):
            return code
        case SystemExit(code=None):
            return 0
        case KeyboardInterrupt():
            return interrupted_exit_code()
        case _:
            return 1


# the spaces a row moves right for each step around it
ROW_INDENT = 2


def _print_marker(marker: str) -> None:
    console.err.print(marker, **console.VERBATIM)


def _open(
    name: str,
    folded: Window | None,
    group: bool,
    collapse: bool,
    name_width: int,
    indent: int = 0,
) -> StepWindow | None:
    if folded is not None:
        folded.wrote(to_ansi(start_line(name, None)))
    elif group:
        _print_marker(f"::group::{escape_command_data(name)}")
    elif collapse and console.err.is_interactive:
        return StepWindow(name, name_width=name_width, indent=indent)
    else:
        print_lines(console.err, [start_line(name, None, indent=indent)])
    return None


def _close(
    name: str,
    exit_code: int,
    seconds: float,
    own: StepWindow | None,
    group: bool,
    row: OpenStep,
    indent: int = 0,
) -> None:
    if own is not None:
        own.close(exit_code, seconds, row.status, row.note)
        return
    line = result_line(
        name,
        exit_code,
        seconds,
        name_width=row.name_width,
        status=row.status,
        state=row.state,
        note=row.note,
        indent=indent,
    )

    def show() -> None:
        if group:
            _print_marker("::endgroup::")
        print_lines(console.err, [line])

    print_end(show)


def _end(
    name: str,
    exit_code: int,
    seconds: float,
    folded: Window | None,
    own: StepWindow | None,
    group: bool,
    row: OpenStep,
    indent: int = 0,
    dry_run: bool = False,
) -> None:
    # a dry run ran nothing to pass, so a passed step ends without a result line
    if dry_run and exit_code == 0 and row.status == "passed":
        if group:
            _print_marker("::endgroup::")
        return
    if folded is None:
        _close(name, exit_code, seconds, own, group, row, indent)
        return
    line = fit_result(
        name,
        exit_code,
        seconds,
        name_width=row.name_width,
        status=row.status,
        state=row.state,
        note=row.note,
    )
    folded.wrote(to_ansi(line))


@contextmanager
def _entered(row: OpenStep, ended: Callable[[int, OpenStep], None]) -> Generator[None]:
    token = open_step.set(row)
    exit_code = 0
    try:
        yield
    except BaseException as exc:
        exit_code = exit_code_of(exc)
        raise
    finally:
        open_step.reset(token)
        ended(exit_code, row)


@contextmanager
def step(
    name: str,
    *,
    collapse: bool = False,
    dry_run: bool = False,
    name_width: int = 0,
    quiet_commands: bool = False,
) -> Generator[None]:
    load(*STEP)
    outer = open_step.get()
    t0 = time.monotonic()
    folded = outer.window if outer is not None else None
    group = outer is None and environment.takes_workflow_commands
    indent = 0 if folded is not None else ROW_INDENT * step_depth()
    # a dry run prints each command, which a collapsing window would hide
    collapse = collapse and not dry_run
    try:
        own = _open(name, folded, group, collapse, name_width, indent)
        row = OpenStep(
            own or folded,
            name,
            outer,
            name_width,
            quiet_commands=quiet_commands and own is None and folded is None and not group,
        )

        def ended(exit_code: int, row: OpenStep) -> None:
            _end(name, exit_code, time.monotonic() - t0, folded, own, group, row, indent, dry_run)

        with _entered(row, ended):
            yield
    except KeyboardInterrupt:
        # it may have cut short the start or the end of the window, which hides the cursor
        if collapse and folded is None and console.err.is_interactive:
            print_end(lambda: console.err.control(Control.show_cursor(True)))
        raise
