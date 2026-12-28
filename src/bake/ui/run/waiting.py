import threading
import time
from collections.abc import Callable, Generator, Sequence
from concurrent.futures import Future
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, field
from functools import partial
from typing import Generic, TypeVar

from bake.ui import console
from bake.ui.look import RowStatus, result_line, start_line
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, LiveFrame
from bake.ui.run.open_step import OpenStep, current_step, open_step
from bake.ui.run.step import (
    Window,
    _make_live,
    exit_code_of,
    print_end,
)
from bake.ui.run.stopping import Asks
from bake.ui.run.workers import workers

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
            console.text(start_line(name, command, name_width=name_width))
        yield wait
    except BaseException as exc:
        wait._failed_with(exc)
        raise
    finally:
        wait.seconds = time.monotonic() - t0
        row = result_line(
            name,
            wait.exit_code,
            wait.seconds,
            name_width=name_width,
            status=wait.status,
            state=wait.state,
            note=wait.note,
        )
        shows_row = result_row and wait.shows_row
        print_end(partial(console.text, row) if shows_row else lambda: None, live)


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


# at an ask, each fetch's own run stops its command; a fetch that never started is cancelled
def call_together(calls: Sequence[Call[T]], *, max_workers: int, name_width: int = 0) -> None:
    display = BatchDisplay(
        [Entry(c.name, c.command) for c in calls], name_width=name_width, keep_ended=True
    )
    lock = threading.Lock()
    t0 = time.monotonic()

    def now() -> float:
        return time.monotonic() - t0

    def show(event: EntryStarted | EntryEnded) -> None:
        with lock:
            display.apply(event)

    def fetch(index: int, call: Call[T]) -> None:
        # the command's own lines go into a window that nobody shows: the row tells it all
        open_step.set(OpenStep(Window(None, 0, threading.Lock())))
        if call.future.set_running_or_notify_cancel():
            show(EntryStarted(index, now()))
            fetched = _settle(call)
            word = "fetched" if fetched else "failed"
            show(EntryEnded(index, 0 if fetched else 1, now(), note=word))

    area: AbstractContextManager[object] = nullcontext()
    if can_animate():
        area = _make_live(LiveFrame(display, lock, now))
    else:
        for call in calls:
            console.text(start_line(call.name, call.command, name_width=name_width))
    try:
        jobs = [partial(fetch, *item) for item in enumerate(calls)]
        workers(jobs, max_workers, Asks(), area)
    finally:
        for call in calls:
            call.future.cancel()


def _settle(call: Call[T]) -> bool:
    assert call.run is not None
    try:
        with call.timed():
            value = call.run()
    except BaseException as error:  # NOSONAR
        # not lost: the caller raises it again when it reads the future's result
        call.future.set_exception(error)
        return False
    call.future.set_result(value)
    return True
