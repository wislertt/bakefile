import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Generator, Sequence
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from typing import Generic, TypeVar

from bake.ui import console
from bake.ui.look import RowStatus, result_line, start_line
from bake.ui.rows import echo_line
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, LiveFrame
from bake.ui.run.main import _kill_all, _sigint_guard, wait_interruptibly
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
            echo_line(start_line(name, command, name_width=name_width), stderr=True)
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
            echo_line(row, stderr=True)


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
    def __init__(self, caller: Window | None) -> None:
        super().__init__(None, 0, threading.Lock())
        self._caller = caller
        # the latest child of each worker: an earlier one has ended, and its ID may be reused
        self._procs: dict[int, subprocess.Popen] = {}
        self._ended = False

    @property
    def interrupted(self) -> bool:
        return self._caller is not None and self._caller.interrupted

    def process_started(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._procs[threading.get_ident()] = proc
            ended = self._ended
        if ended:
            _end_groups([proc], grace=0)
        elif self._caller is not None:
            self._caller.process_started(proc)

    def call_ended(self) -> None:
        with self._lock:
            self._procs.pop(threading.get_ident(), None)

    def end(self) -> None:
        with self._lock:
            self._ended = True
            running = list(self._procs.values())
        on_main = threading.current_thread() is threading.main_thread()
        _end_groups(running, grace=_END_GRACE if on_main else _WORKER_END_GRACE)


# a fetch only reads, so it needs little time to end by itself
_END_GRACE = 1.0
# off the main thread a second Ctrl-C can end bake before the kill
_WORKER_END_GRACE = 0.1
# a process outside the group may still hold the output pipe, and its worker with it
_JOIN_LIMIT = 1.0


def _end_groups(procs: list[subprocess.Popen], *, grace: float) -> None:
    if sys.platform == "win32":
        _kill_all(procs)
        return
    deadline = time.monotonic() + grace
    running = [proc for proc in procs if _signal_group(proc, signal.SIGTERM)]
    while running and time.monotonic() < deadline:
        time.sleep(0.01)
        running = [proc for proc in running if _signal_group(proc, 0)]
    for proc in running:
        _signal_group(proc, signal.SIGKILL)


def _signal_group(proc: subprocess.Popen, signum: int) -> bool:
    # a leader that has ended counts as a group member until it is reaped
    proc.poll()
    try:
        # every child leads its own group, which outlives it while a helper runs
        os.killpg(proc.pid, signum)
    except (ProcessLookupError, PermissionError):
        return False
    return True


class _Workers(Generic[T]):
    def __init__(
        self, calls: Sequence[Call[T]], display: BatchDisplay, children: _Children
    ) -> None:
        self._calls = calls
        self._display = display
        self._children = children
        self._pending = deque(enumerate(calls))
        self._threads: list[threading.Thread] = []
        self._t0 = time.monotonic()
        self.lock = threading.Lock()

    def now(self) -> float:
        return time.monotonic() - self._t0

    def start(self, count: int) -> None:
        for _ in range(count):
            # daemon, since Python joins any other thread at exit without a limit
            thread = threading.Thread(target=self._work, daemon=True)
            thread.start()
            self._threads.append(thread)

    def end(self) -> None:
        for call in self._calls:
            call.future.cancel()
        self._children.end()
        deadline = time.monotonic() + _JOIN_LIMIT
        for thread in self._threads:
            thread.join(max(0.0, deadline - time.monotonic()))

    def _work(self) -> None:
        # a worker thread starts with no current step, and `run` registers its child with one
        _current.set(_Step(self._children))
        while True:
            try:
                index, call = self._pending.popleft()
            except IndexError:
                return
            if not call.future.set_running_or_notify_cancel():
                continue
            try:
                value = self._fetch(index, call)
            except BaseException as exc:  # NOSONAR
                # not lost: the caller raises it again when it reads the future's result
                call.future.set_exception(exc)
            else:
                call.future.set_result(value)

    def _fetch(self, index: int, call: Call[T]) -> T:
        assert call.run is not None
        with self.lock:
            self._display.apply(EntryStarted(index, self.now()))
        exit_code, word = 1, "failed"
        try:
            with call.timed():
                value = call.run()
            exit_code, word = 0, "fetched"
            return value
        finally:
            self._children.call_ended()
            with self.lock:
                self._display.apply(EntryEnded(index, exit_code, self.now(), note=word))


def call_together(calls: Sequence[Call[T]], *, max_workers: int, name_width: int = 0) -> None:
    display = BatchDisplay(
        [Entry(c.name, c.command) for c in calls], name_width=name_width, keep_ended=True
    )
    step = current_step()
    children = _Children(None if step is None else step.window)
    workers = _Workers(calls, display, children)
    live = _make_live(LiveFrame(display, workers.lock, workers.now))

    def check_interrupt() -> None:
        if children.interrupted:
            raise KeyboardInterrupt

    def wait_for(call: Call[T], timeout: float) -> None:
        check_interrupt()
        call.future.exception(timeout)

    with _sigint_guard() as once:
        try:
            if can_animate():
                live.start()
            else:
                for call in calls:
                    row = start_line(call.name, call.command, name_width=name_width)
                    echo_line(row, stderr=True)
            try:
                once.release()
                workers.start(min(max_workers, len(calls)))
                for call in calls:
                    wait_interruptibly(partial(wait_for, call))
            finally:
                # a signal must not cut short the kill or the end of the live area
                once.hold()
        except BaseException:
            workers.end()
            raise
        finally:
            live.stop()
    check_interrupt()
