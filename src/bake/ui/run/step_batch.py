import subprocess
import threading
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from types import TracebackType
from typing import Self

from rich.live import Live
from rich.text import Text

from bake.ui import console
from bake.ui.look import gutter_block, print_lines
from bake.ui.run.batch import _kill_all
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, LiveFrame
from bake.ui.run.main import _kill_process_tree
from bake.ui.run.step import (
    _INDENT,
    Window,
    _end,
    _entered,
    _make_live,
    _open,
    _Step,
    current_step,
    step_depth,
)
from bake.utils.settings import bake_settings

__all__ = ["ROW_LINES", "StepBatch"]

# fewer than a step alone gets: the rows that run together share the screen
ROW_LINES = 3


class _Row(Window):
    def __init__(
        self,
        display: BatchDisplay | None,
        index: int,
        lock: threading.Lock,
        *,
        trim: bool,
        on_process_started: Callable[[subprocess.Popen], None],
    ) -> None:
        super().__init__(display, index, lock, trim=trim)
        self._on_process_started = on_process_started

    def process_started(self, proc: subprocess.Popen) -> None:
        self._on_process_started(proc)

    def pause(self) -> None:
        raise RuntimeError(
            "An interactive command cannot run in a parallel step: the terminal is shared. "
            "Take parallel=True off the step."
        )


class StepBatch:
    def __init__(
        self, names: Sequence[str], *, collapse: bool = False, name_width: int = 0
    ) -> None:
        outer = current_step()
        self._outer = outer
        self._names = list(names)
        self._name_width = name_width
        self._folded = outer.window if outer is not None else None
        self._group = outer is None and bake_settings.github_actions
        self._indent = 0 if self._folded is not None else _INDENT * step_depth()
        display = BatchDisplay(
            [Entry(name, None) for name in names],
            show_fail_output=False,
            window=ROW_LINES,
            name_width=name_width,
            indent=self._indent,
        )
        # one lock for the display and every row's record; the other keeps a step's lines together
        self._lock = threading.Lock()
        self._print_lock = threading.Lock()
        self._t0 = time.monotonic()
        # a live area needs a terminal of its own; elsewhere each step prints whole when it ends
        self._live: Live | None = None
        if self._folded is None and not self._group and collapse and console.err.is_interactive:
            self._live = _make_live(LiveFrame(display, self._lock, self._now))
        self._display = display if self._live is not None else None
        # printed whole as an open block, so the row reports the commands that pass
        self._quiet_commands = (
            collapse and self._live is None and self._folded is None and not self._group
        )
        self._ended: dict[int, tuple[list[str], int, float, _Step]] = {}
        self._printed = 0
        self._procs: set[subprocess.Popen] = set()
        self._interrupted = False

    def __enter__(self) -> Self:
        if self._live is not None:
            self._live.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        running: list[subprocess.Popen] = []
        if exc_type is not None and issubclass(exc_type, KeyboardInterrupt):
            # silence the steps before the live area is erased
            with self._print_lock, self._lock:
                self._interrupted = True
                running = list(self._procs)
        if self._live is not None:
            self._live.stop()
        _kill_all(running)
        with self._print_lock:
            if not self._interrupted:
                self._print_ended(skip_gaps=True)

    @contextmanager
    def step(self, name: str) -> Generator[None]:
        index = self._names.index(name)
        row = _Row(
            self._display,
            index,
            self._lock,
            trim=self._live is not None,
            on_process_started=self._process_started,
        )
        started = self._now()
        if self._display is not None:
            with self._lock:
                self._display.apply(EntryStarted(index, started))

        # a worker thread starts with no current step, so the row is set here, in the worker
        def ended(exit_code: int, entered: _Step) -> None:
            self._step_ended(index, row, exit_code, started, entered)

        entered = _Step(
            row, name, self._outer, self._name_width, quiet_commands=self._quiet_commands
        )
        with _entered(entered, ended):
            yield

    def _step_ended(
        self, index: int, row: _Row, exit_code: int, started: float, ended: _Step
    ) -> None:
        now = self._now()
        with self._print_lock:
            if self._interrupted:
                return
            if self._display is None:
                self._ended[index] = (row.record, exit_code, now - started, ended)
                self._print_ended(skip_gaps=False)
                return
            with self._lock:
                event = EntryEnded(index, exit_code, now, ended.status, ended.note)
                lines = self._display.apply(event)
            if exit_code:
                lines += gutter_block(row.record)
            # printed through the live console, so the row lands above the live area
            print_lines(console.err, lines)

    def _print_ended(self, *, skip_gaps: bool) -> None:
        # in the batch's order, so a log reads the same on every run
        for index in range(self._printed, len(self._names)):
            if index not in self._ended:
                if skip_gaps:
                    continue
                break
            self._print_whole(self._names[index], *self._ended.pop(index))
            self._printed = index + 1

    def _print_whole(
        self, name: str, record: list[str], exit_code: int, seconds: float, row: _Step
    ) -> None:
        _open(name, self._folded, self._group, False, self._name_width, self._indent)
        for line in record:
            if self._folded is not None:
                self._folded.wrote(line)
            else:
                _print_whole_line(line)
        _end(name, exit_code, seconds, self._folded, None, self._group, row, self._indent)

    def _process_started(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._procs.add(proc)
            if not self._interrupted:
                return
        _kill_process_tree(proc)

    def _now(self) -> float:
        return time.monotonic() - self._t0


def _print_whole_line(line: str) -> None:
    text = Text.from_ansi(line.rsplit("\r", 1)[-1])
    # soft_wrap: a log keeps each line whole
    console.err.print(
        Text(text.plain) if console.err.no_color else text,
        highlight=False,
        crop=False,
        soft_wrap=True,
    )
