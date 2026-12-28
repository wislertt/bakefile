import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from contextvars import Context, copy_context

from bake.ui.run.stopping import (
    JOIN_LIMIT,
    LEAVE_AFTER,
    Asks,
    Flag,
    attend,
    pass_on_sigterm,
    recorder,
    shared_asks,
    wait_until_unlisted,
)

Job = Callable[[], object]


# `area`, which the jobs draw in, opens and ends on the lead, where no signal lands
def workers(
    jobs: Sequence[Job],
    limit: int,
    asks: Asks,
    area: AbstractContextManager[object] | None = None,
) -> None:
    if not jobs:
        return
    crew = _Crew(jobs, limit, asks, copy_context(), area or nullcontext())
    lead = threading.Thread(target=crew.run, name="bake-lead", daemon=True)
    asked = attend(asks, lead, crew.begun, crew.done, crew.is_overdue)
    pass_on_sigterm(asked)
    error = asked or crew.error()
    if error is not None:
        raise error


class _Crew:
    def __init__(
        self,
        jobs: Sequence[Job],
        limit: int,
        asks: Asks,
        context: Context,
        area: AbstractContextManager[object],
    ) -> None:
        self.begun = Flag()
        self.done = Flag()
        self._pending = deque(enumerate(jobs))
        self._limit = min(max(limit, 1), len(jobs))
        self._asks = asks
        self._context = context
        self._context.run(shared_asks.set, asks)
        self._area = area
        self._quiet_since: float | None = None
        self._errors: dict[int, BaseException] = {}

    # on a thread of its own: an exception from a signal handler cannot land between two starts
    def run(self) -> None:
        self.begun.set()
        try:
            with self._area:
                self._run_jobs()
        except BaseException as error:  # NOSONAR
            self._asks.blame(error)
        self.done.set()

    def _run_jobs(self) -> None:
        threads: list[threading.Thread] = []
        try:
            for _ in range(self._limit):
                # daemon, since Python joins any other thread at exit without a limit
                thread = threading.Thread(target=self._work, name="bake-work", daemon=True)
                thread.start()
                threads.append(thread)
        except BaseException as error:  # NOSONAR
            self._asks.blame(error)
        for thread in threads:
            thread.join()
        wait_until_unlisted(*(thread.native_id for thread in threads))

    def _work(self) -> None:
        while not self._asks.count():
            try:
                index, job = self._pending.popleft()
            except IndexError:
                return
            try:
                self._context.copy().run(job)
            except BaseException as error:  # NOSONAR
                self._errors[index] = error
                if isinstance(error, KeyboardInterrupt):
                    self._asks.blame(error)

    # the rest is called by the caller's thread

    # with no command left to stop, a job is stuck in Python code or in a full terminal
    def is_overdue(self) -> bool:
        asked_at = self._asks.first_at()
        if asked_at is None:
            return False
        now = time.monotonic()
        has_command = not all(list(recorder.live))
        self._quiet_since = None if has_command else self._quiet_since or now
        is_stuck = self._quiet_since is not None and now >= self._quiet_since + JOIN_LIMIT
        return is_stuck or now >= asked_at + LEAVE_AFTER

    def error(self) -> BaseException | None:
        # a copy: after a late leave, a job may still add its error
        errors = self._errors.copy()
        return errors[min(errors)] if errors else None
