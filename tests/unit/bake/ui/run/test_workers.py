import signal
import sys
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

import pytest

from bake.ui.run import workers as workers_module
from bake.ui.run.core import Command, execute
from bake.ui.run.stopping import Asks
from bake.ui.run.workers import workers
from tests.utils.core import Heard, sh

pytestmark = pytest.mark.usefixtures("default_sigint")
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="no process groups on Windows")
# no shell: the one of Ubuntu 26.04 loses a SIGINT that comes as it starts
SLEEP = Command(["sleep", "60"], "sleep")


def test_every_job_runs_with_no_more_than_the_limit_at_a_time() -> None:
    lock = threading.Lock()
    now, most, ran = 0, 0, []

    def job(number: int) -> None:
        nonlocal now, most
        with lock:
            now += 1
            most = max(most, now)
        time.sleep(0.02)
        with lock:
            now -= 1
            ran.append(number)

    workers([lambda number=number: job(number) for number in range(9)], 3, Asks())

    assert sorted(ran) == list(range(9))
    assert most == 3


def test_no_jobs_start_no_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(threading.Thread, "start", lambda _: pytest.fail("a thread"))

    workers([], 3, Asks())


def test_a_job_sees_the_callers_context_and_keeps_its_own_changes() -> None:
    name: ContextVar[str] = ContextVar("name", default="none")
    name.set("caller")
    seen = []

    def job() -> None:
        seen.append(name.get())
        name.set("job")

    workers([job, job], 1, Asks())

    assert seen == ["caller", "caller"]
    assert name.get() == "caller"


def test_a_failed_job_stops_no_other_and_the_first_error_is_raised() -> None:
    ends = []
    sleep = Command([sys.executable, "-c", "import time; time.sleep(0.3)"], "sleep")

    def fail_late() -> None:
        time.sleep(0.1)
        raise ValueError("first")

    def fail() -> None:
        raise KeyError("second")

    def run() -> None:
        ends.append(execute(sleep, Heard()).code)

    with pytest.raises(ValueError, match="first"):
        workers([fail_late, fail, run, run], 3, Asks())

    assert ends == [0, 0]


@posix_only
def test_an_ask_stops_every_command_and_starts_no_other_job() -> None:
    asks = Asks()
    errors: list[str] = []
    began = time.monotonic()

    def run() -> None:
        try:
            execute(SLEEP, Heard())
        except BaseException as error:
            errors.append(type(error).__name__)
            raise

    def ask() -> None:
        time.sleep(0.3)
        asks.add(signal.SIGINT)

    with pytest.raises(KeyboardInterrupt):
        workers([run, run, ask, run], 3, asks)

    assert errors == ["KeyboardInterrupt", "KeyboardInterrupt"]
    assert time.monotonic() - began < 8


def test_a_job_that_catches_the_interrupt_can_start_no_command() -> None:
    asks = Asks()
    heard = Heard()

    def job() -> None:
        asks.add(signal.SIGINT)
        execute(sh("true"), heard)

    with pytest.raises(KeyboardInterrupt):
        workers([job], 1, asks)

    assert heard.told == []


def test_without_a_thread_for_a_worker_nothing_is_left_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start, started = threading.Thread.start, []

    def refuse_the_second(thread: threading.Thread) -> None:
        if thread.name == "bake-work":
            started.append(thread)
            if len(started) == 2:
                raise RuntimeError("can't start new thread")
        start(thread)

    monkeypatch.setattr(threading.Thread, "start", refuse_the_second)
    ends = []

    def run() -> None:
        try:
            execute(sh("sleep 60"), Heard())
        except BaseException as error:
            ends.append(error)
            raise

    with pytest.raises(RuntimeError, match="new thread"):
        workers([run, run, run], 3, Asks())

    assert not started[0].is_alive()
    assert len(ends) <= 1


def test_a_job_that_ignores_an_ask_is_left_after_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workers_module, "LEAVE_AFTER", 0.3)
    asks = Asks()
    is_over = threading.Event()

    def stuck() -> None:
        asks.add(signal.SIGINT)
        is_over.wait(20)

    began = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        workers([stuck], 1, asks)

    assert time.monotonic() - began < 2
    is_over.set()


@posix_only
def test_an_error_of_the_callers_own_handler_stops_all_and_is_raised() -> None:
    def ring(*_: object) -> None:
        raise ZeroDivisionError

    before = signal.signal(signal.SIGALRM, ring)
    began = time.monotonic()
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.3)
        with pytest.raises(ZeroDivisionError):
            workers([lambda: execute(SLEEP, Heard())] * 4, 2, Asks())
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)

    assert time.monotonic() - began < 8


@posix_only
def test_workers_inside_a_job_hear_the_same_ask() -> None:
    asks = Asks()
    errors = []

    def run() -> None:
        try:
            execute(sh("sleep 60"), Heard())
        except BaseException as error:
            errors.append(type(error).__name__)
            raise

    def nest() -> None:
        workers([run, run], 2, Asks())

    def ask() -> None:
        time.sleep(0.3)
        asks.add(signal.SIGTERM)

    before = signal.signal(signal.SIGTERM, lambda *_: None)
    try:
        with pytest.raises(KeyboardInterrupt):
            workers([nest, ask], 2, asks)
    finally:
        signal.signal(signal.SIGTERM, before)

    assert errors == ["SigtermInterrupt", "SigtermInterrupt"]


def test_an_area_that_cannot_be_entered_is_the_error_and_no_job_runs() -> None:
    @contextmanager
    def area() -> Generator[None]:
        raise OSError("no terminal")
        yield

    with pytest.raises(OSError, match="no terminal"):
        workers([lambda: pytest.fail("a job")], 1, Asks(), area())
