import subprocess
import threading
import time
from collections.abc import Callable, Generator, Sequence
from concurrent.futures import Future, wait
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from types import TracebackType
from typing import Self

from rich.live import Live
from rich.text import Text

from bake.ui import console
from bake.ui.look import gutter_block, print_lines
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, LiveFrame
from bake.ui.run.main import _kill_all, _kill_process_tree
from bake.ui.run.step import (
    ROW_INDENT,
    ROW_LINES,
    StepWindow,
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

__all__ = ["StepBatch"]

# bake may not be allowed to signal a command, and a helper may outlive one and hold its output
_WAIT_LIMIT = 1.0


class _Row(Window):
    def __init__(
        self,
        display: BatchDisplay | None,
        index: int,
        lock: threading.Lock,
        *,
        trim: bool,
        on_process_started: Callable[[subprocess.Popen], None],
        is_interrupted: Callable[[], bool],
    ) -> None:
        super().__init__(display, index, lock, trim=trim)
        self._on_process_started = on_process_started
        self._is_interrupted = is_interrupted

    @property
    def interrupted(self) -> bool:
        return self._is_interrupted()

    def process_started(self, proc: subprocess.Popen) -> None:
        self._on_process_started(proc)

    def pause(self) -> None:
        raise RuntimeError(
            "An interactive command cannot run in a parallel step: the terminal is shared. "
            "Take parallel=True off the step."
        )


class StepBatch:
    def __init__(
        self,
        names: Sequence[str],
        *,
        collapse: bool = False,
        name_width: int = 0,
        show_fail_output: bool = True,
    ) -> None:
        outer = current_step()
        self._outer = outer
        self._names = list(names)
        self._show_fail_output = show_fail_output
        window = outer.window if outer is not None else None
        # a step's live row holds the rows: they draw under it and stay there when they end
        self._host = window if isinstance(window, StepWindow) and window.live else None
        self._folded = window if self._host is None else None
        self._group = outer is None and bake_settings.github_actions_workflow_commands()
        self._indent = 0 if self._folded is not None else ROW_INDENT * step_depth()
        if self._host is not None and outer is not None:
            # under the step's row, the rows line up with it where they can
            name_width = max(0, outer.name_width - self._indent)
        self._name_width = max([name_width, *(len(name) for name in names)])
        display = BatchDisplay(
            [Entry(name, None) for name in names],
            show_fail_output=False,
            window=ROW_LINES,
            name_width=name_width,
            indent=self._indent,
        )
        # kept even with nothing drawn, since the caller's summary reads it
        self.display = display
        # one lock for the display and every row's record; the other keeps a step's lines together
        self._lock = threading.Lock()
        self._print_lock = threading.Lock()
        self._t0 = time.monotonic()
        # a live area needs a terminal of its own; elsewhere each step prints whole when it ends
        self._live: Live | None = None
        if (
            self._host is None
            and self._folded is None
            and not self._group
            and collapse
            and console.err.is_interactive
        ):
            self._live = _make_live(LiveFrame(display, self._lock, self._now))
        self._drawn = display if self._live is not None or self._host is not None else None
        self._nesting: AbstractContextManager[None] = (
            self._host.nest(display, self._lock, self._now)
            if self._host is not None
            else nullcontext()
        )
        # printed whole as an open block, so the row reports the commands that pass, as in ctx.step
        self._quiet_commands = self._drawn is None and self._folded is None and not self._group
        self._ended: dict[int, tuple[list[str], int, float, _Step]] = {}
        self._printed = 0
        self._procs: set[subprocess.Popen] = set()
        self._interrupted = False
        self._wait_deadline = 0.0
        self._late_kills: list[threading.Event] = []

    @property
    def interrupted(self) -> bool:
        # a Ctrl-C on an outer batch reaches this one only through the row it folds into
        return self._interrupted or (self._folded is not None and self._folded.interrupted)

    def __enter__(self) -> Self:
        if self._live is not None:
            self._live.start()
        self._nesting.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        running: list[subprocess.Popen] = []
        if exc_type is not None:
            # silence the steps before the live area is erased
            with self._print_lock, self._lock:
                self._interrupted = True
                running = list(self._procs)
        self._nesting.__exit__(exc_type, exc, traceback)
        if self._live is not None:
            self._live.stop()
        _kill_all(running)
        self._wait_deadline = time.monotonic() + _WAIT_LIMIT
        for proc in running:
            with suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=self._wait_left())
        with self._print_lock:
            if exc_type is None or not issubclass(exc_type, KeyboardInterrupt):
                self._print_ended(skip_gaps=True)

    def wait_for_workers(self, futures: Sequence[Future[None]]) -> None:
        wait(futures, timeout=self._wait_left())
        with self._lock:
            late_kills = list(self._late_kills)
        # a kill ends by itself, and bake exiting first would cut it short
        for killed in late_kills:
            killed.wait()

    def _wait_left(self) -> float:
        return max(0.0, self._wait_deadline - time.monotonic())

    @contextmanager
    def step(self, name: str, *, index: int | None = None, fold: bool = True) -> Generator[None]:
        # index tells apart rows sharing a name
        index = self._names.index(name) if index is None else index
        row = _Row(
            self._drawn,
            index,
            self._lock,
            trim=self._drawn is not None and fold,
            on_process_started=self._process_started,
            is_interrupted=lambda: self.interrupted,
        )
        started = self._now()
        with self._lock:
            self.display.apply(EntryStarted(index, started))

        # a worker thread starts with no current step, so the row is set here, in the worker
        def ended(exit_code: int, entered: _Step) -> None:
            self._step_ended(index, row, exit_code, started, entered, fold=fold)

        entered = _Step(
            row, name, self._outer, self._name_width, quiet_commands=self._quiet_commands
        )
        with _entered(entered, ended):
            yield

    def _step_ended(
        self, index: int, row: _Row, exit_code: int, started: float, ended: _Step, *, fold: bool
    ) -> None:
        now = self._now()
        with self._print_lock:
            if self._interrupted:
                return
            with self._lock:
                event = EntryEnded(index, exit_code, now, ended.status, ended.note)
                lines = self.display.apply(event)
            if self._drawn is None:
                self._ended[index] = (row.record, exit_code, now - started, ended)
                self._print_ended(skip_gaps=False)
                return
            if (exit_code and self._show_fail_output) or not (exit_code or fold):
                lines += gutter_block(row.record)
            if self._host is not None:
                self._host.keep(lines)
                return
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
        if exit_code and not self._show_fail_output:
            record = []
        for line in record:
            if self._folded is not None:
                self._folded.wrote(line)
            else:
                _print_whole_line(line)
        _end(name, exit_code, seconds, self._folded, None, self._group, row, self._indent)

    def _process_started(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._procs.add(proc)
            interrupted = self.interrupted
            killed = threading.Event()
            if interrupted:
                self._late_kills.append(killed)
        if interrupted:
            try:
                _kill_process_tree(proc)
            finally:
                killed.set()
        elif self._folded is not None:
            self._folded.process_started(proc)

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
