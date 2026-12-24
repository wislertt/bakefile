import subprocess
import threading
import time
from collections.abc import Callable, Generator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from rich.text import Text

from bake.ui import console
from bake.ui.look import RowStatus, result_line, start_line
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, LiveFrame
from bake.ui.run.main import _kill_all, _kill_process_tree, wait_interruptibly
from bake.ui.run.step import Window, _current, _make_live, _Step, current_step, exit_code_of

__all__ = ["Call", "Wait", "call_together", "can_animate", "waiting"]

T = TypeVar("T")


@dataclass(slots=True)
class Wait:
    exit_code: int = 0
    status: RowStatus = "passed"
    state: str = ""
    note: str = ""
    # False when the caller prints the row itself; a wait that raises always prints one
    shows_row: bool = True
    seconds: float = 0.0

    def _failed_with(self, exc: BaseException) -> None:
        self.exit_code, self.shows_row = exit_code_of(exc), True
        if self.exit_code:
            self.note = ""
            self.state = self.state or (
                "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed"
            )


def _print(row: Text) -> None:
    console.echo(row, stderr=True, soft_wrap=True, **console.VERBATIM)


def can_animate() -> bool:
    # a collapsing step owns the live area, so the rows fold into its window
    step = current_step()
    return console.err.is_interactive and (step is None or step.window is None)


@contextmanager
def waiting(
    name: str,
    command: str | None = None,
    *,
    name_width: int = 0,
    animated: bool = True,
    start_row: bool = True,
    result_row: bool = True,
) -> Generator[Wait]:
    display = BatchDisplay([Entry(name, command)], name_width=name_width)
    display.apply(EntryStarted(0, 0.0))
    t0 = time.monotonic()
    live = _make_live(LiveFrame(display, threading.Lock(), lambda: time.monotonic() - t0))
    wait = Wait()
    try:
        if animated and can_animate():
            live.start()
        elif start_row:
            _print(start_line(name, command, name_width=name_width))
        yield wait
    except BaseException as exc:
        wait._failed_with(exc)
        raise
    finally:
        live.stop()
        wait.seconds = time.monotonic() - t0
        if result_row and wait.shows_row:
            row = result_line(
                name,
                wait.exit_code,
                wait.seconds,
                name_width=name_width,
                status=wait.status,
                state=wait.state,
                note=wait.note,
            )
            _print(row)


@dataclass(slots=True)
class Call(Generic[T]):
    name: str
    command: str
    run: Callable[[], T] | None = None
    seconds: float = 0.0
    future: Future[T] = field(default_factory=Future)

    @contextmanager
    def timed(self) -> Generator[None]:
        started = time.monotonic()
        try:
            yield
        finally:
            self.seconds += time.monotonic() - started


class _Children(Window):
    def __init__(self) -> None:
        super().__init__(None, 0, threading.Lock())
        self._procs: list[subprocess.Popen] = []
        self._ended = False

    def process_started(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._procs.append(proc)
            if not self._ended:
                return
        _kill_process_tree(proc)

    def end(self) -> None:
        with self._lock:
            self._ended = True
            running = list(self._procs)
        _kill_all(running)


def call_together(calls: Sequence[Call[T]], *, max_workers: int, name_width: int = 0) -> None:
    display = BatchDisplay([Entry(c.name, c.command) for c in calls], name_width=name_width)
    lock = threading.Lock()
    t0 = time.monotonic()
    children = _Children()

    def now() -> float:
        return time.monotonic() - t0

    def work(index: int, call: Call[T]) -> T:
        assert call.run is not None
        # a worker thread starts with no current step, and `run` registers its child with one
        _current.set(_Step(children))
        with lock:
            display.apply(EntryStarted(index, now()))
        try:
            with call.timed():
                return call.run()
        finally:
            with lock:
                display.apply(EntryEnded(index, 0, now()))

    live = _make_live(LiveFrame(display, lock, now))
    executor = ThreadPoolExecutor(max_workers=max_workers)
    try:
        if can_animate():
            live.start()
        for index, call in enumerate(calls):
            call.future = executor.submit(work, index, call)
        for call in calls:
            wait_interruptibly(call.future.exception)
    except BaseException:
        executor.shutdown(wait=False, cancel_futures=True)
        live.stop()
        children.end()
        raise
    finally:
        live.stop()
        executor.shutdown()
