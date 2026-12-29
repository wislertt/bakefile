import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from bake.ui.run import run, stopping
from bake.ui.run.stopping import (
    Asks,
    Flag,
    Group,
    SigtermInterrupt,
    pass_on_sigterm,
    recorder,
    temp_files,
)
from bake.utils._sigterm import current_sigterm_handler, sigterm_interrupts
from tests.utils.interrupt import wait_until

pytestmark = pytest.mark.usefixtures("default_sigint")


@pytest.fixture
def asks() -> Generator[Asks]:
    asks = Asks()
    yield asks
    asks.close()


def test_signals_are_recorded_while_open_and_reach_the_old_handlers_after(asks: Asks) -> None:
    before = signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)

    asks.open()
    signal.raise_signal(signal.SIGINT)
    signal.raise_signal(signal.SIGTERM)
    asks.close()

    assert asks.heard(signal.SIGINT)
    assert isinstance(asks.error(), SigtermInterrupt)
    assert (signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)) == before


def test_signals_closer_than_a_quarter_second_are_one_ask(asks: Asks) -> None:
    asks.open()
    signal.raise_signal(signal.SIGTERM)
    signal.raise_signal(signal.SIGINT)
    assert asks.count() == 1

    time.sleep(0.3)
    signal.raise_signal(signal.SIGINT)
    assert asks.count() == 2


def test_two_open_runs_share_one_recorder_until_the_last_closes(asks: Asks) -> None:
    before = signal.getsignal(signal.SIGINT)
    inner = Asks()
    asks.open()
    inner.open()
    inner.close()
    signal.raise_signal(signal.SIGINT)
    asks.close()

    assert asks.count() == 1
    assert signal.getsignal(signal.SIGINT) == before


def test_an_old_handler_set_in_c_is_left_alone(asks: Asks, monkeypatch: pytest.MonkeyPatch) -> None:
    before = signal.getsignal(signal.SIGINT)
    real = signal.getsignal
    monkeypatch.setattr(signal, "getsignal", lambda n: None if n == signal.SIGINT else real(n))

    asks.open()

    assert real(signal.SIGINT) == before


def test_an_ignored_signal_stays_ignored(asks: Asks) -> None:
    before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        asks.open()
        signal.raise_signal(signal.SIGINT)
        asks.close()
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN
    finally:
        signal.signal(signal.SIGINT, before)
    assert asks.error() is None


def test_your_own_sigterm_handler_still_runs(asks: Asks) -> None:
    got: list[int] = []
    before = signal.signal(signal.SIGTERM, lambda number, _: got.append(number))
    try:
        asks.open()
        signal.raise_signal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, before)

    assert got == [signal.SIGTERM]
    assert asks.count() == 0


def test_old_notes_go_once_nobody_can_ask_for_them(monkeypatch: pytest.MonkeyPatch) -> None:
    # a failure pytest shows later may still hold the asks of an earlier test
    monkeypatch.setattr(recorder, "known", set())
    for _ in range(3):
        asks = Asks()
        asks.open()
        signal.raise_signal(signal.SIGINT)
        asks.close()
        assert asks.count() == 1

    assert len(recorder._notes) == 1


# as in a sub-interpreter: the asks are opened, and only a watcher hears a Ctrl-C
@pytest.fixture
def watcher(asks: Asks, monkeypatch: pytest.MonkeyPatch) -> "subprocess.Popen[bytes]":
    if sys.platform == "win32":
        pytest.skip("no watcher on Windows")

    def refuse(number: int, handler: object) -> None:
        _ = number, handler
        raise ValueError("signal only works in main thread of the main interpreter")

    with monkeypatch.context() as patch:
        patch.setattr(signal, "signal", refuse)
        asks.open()
    assert asks._watcher is not None
    return asks._watcher


def test_handlers_that_cannot_be_set_leave_the_watcher(
    asks: Asks, watcher: "subprocess.Popen[bytes]"
) -> None:
    os.kill(watcher.pid, signal.SIGINT)

    assert wait_until(lambda: asks.count() == 1)
    assert isinstance(asks.error(), KeyboardInterrupt)


def test_a_ctrl_c_after_the_last_look_is_seen_at_the_close(
    asks: Asks, watcher: "subprocess.Popen[bytes]"
) -> None:
    os.kill(watcher.pid, signal.SIGINT)
    time.sleep(0.2)
    asks.close()

    assert isinstance(asks.error(), KeyboardInterrupt)


def test_a_second_ctrl_c_adds_to_the_first_one_of_the_watcher(
    asks: Asks, watcher: "subprocess.Popen[bytes]"
) -> None:
    os.kill(watcher.pid, signal.SIGINT)
    assert wait_until(lambda: asks.count() == 1)
    first_at = asks.first_at()
    time.sleep(0.3)
    on_main = Asks()
    on_main.open()
    signal.raise_signal(signal.SIGINT)
    on_main.close()

    assert (asks.count(), asks.first_at()) == (2, first_at)


def test_without_a_shell_for_the_watcher_the_asks_still_open(
    asks: Asks, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise OSError

    monkeypatch.setattr(recorder, "open", lambda _: False)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    asks.open()

    assert asks.error() is None


def test_an_error_of_the_old_handler_as_the_asks_open_is_raised(
    asks: Asks, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = signal.getsignal(signal.SIGINT)
    real = signal.signal

    def interrupted(number: int, handler: signal.Handlers) -> None:
        real(number, handler)
        raise ValueError("of the caller")

    with monkeypatch.context() as patch, pytest.raises(ValueError, match="of the caller"):
        patch.setattr(signal, "signal", interrupted)
        asks.open()
    asks.close()

    assert signal.getsignal(signal.SIGINT) == before


def test_a_signal_a_forked_child_gets_goes_to_the_old_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(stopping, "recorder", stopping._Recorder())
    got: list[int] = []
    before = signal.signal(signal.SIGINT, lambda number, _: got.append(number))
    try:
        asks = Asks()
        asks.open()
        with monkeypatch.context() as patch:
            patch.setattr(os, "getpid", lambda: -1)
            signal.raise_signal(signal.SIGINT)
        asks.close()
    finally:
        signal.signal(signal.SIGINT, before)

    assert got == [signal.SIGINT]
    assert asks.count() == 0


def test_a_sigterm_ends_the_program_after_its_temp_files_and_starts_nothing_new(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fd, path = temp_files.create(".sh")
    os.close(fd)
    seen: list[tuple[int, int, bool, int]] = []
    # a real one ends the program here
    monkeypatch.setattr(
        os, "kill", lambda pid, n: seen.append((pid, n, Path(path).exists(), Asks().count()))
    )
    monkeypatch.setattr(time, "sleep", lambda _: None)
    before = signal.signal(signal.SIGTERM, signal.SIG_DFL)
    try:
        pass_on_sigterm(SigtermInterrupt())
    finally:
        signal.signal(signal.SIGTERM, before)

    assert seen == [(os.getpid(), signal.SIGTERM, False, 1)]
    assert Asks().count() == 0


def test_a_second_sigterm_in_a_bake_command_is_no_ask(asks: Asks) -> None:
    if sys.platform == "win32":
        pytest.skip("bake sets no SIGTERM handler on Windows")
    with pytest.raises(SystemExit), sigterm_interrupts():
        with pytest.raises(SigtermInterrupt):
            signal.raise_signal(signal.SIGTERM)
        asks.open()
        signal.raise_signal(signal.SIGTERM)
        asks.close()
        assert asks.count() == 0
        assert current_sigterm_handler() is not None


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
def test_after_a_stopped_bake_command_only_the_threads_it_left_run_nothing(
    number: signal.Signals,
) -> None:
    if sys.platform == "win32" and number == signal.SIGTERM:
        pytest.skip("bake sets no SIGTERM handler on Windows")

    def start(pool: ThreadPoolExecutor) -> int:
        return pool.submit(run, [sys.executable, "-c", ""], echo=False).result(20).returncode

    with ThreadPoolExecutor(1) as older, ThreadPoolExecutor(1) as left:
        older.submit(int).result()
        with pytest.raises((KeyboardInterrupt, SystemExit)), sigterm_interrupts():
            left.submit(int).result()
            signal.raise_signal(number)
        with ThreadPoolExecutor(1) as newer:
            assert (start(older), start(newer)) == (0, 0)
        with pytest.raises(KeyboardInterrupt):
            start(left)


def test_a_stopped_bake_command_that_left_no_thread_cuts_nothing_at_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with ThreadPoolExecutor(1) as older:
        older.submit(int).result()
        with pytest.raises(KeyboardInterrupt), sigterm_interrupts():
            raise KeyboardInterrupt
        monkeypatch.setattr(stopping, "_is_shutting_down", lambda: True)
        command = [sys.executable, "-c", ""]
        assert older.submit(run, command, echo=False).result(20).returncode == 0


def test_a_new_thread_starts_no_command_at_exit_once_a_stopped_bake_command_left_a_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recorder, "_shutdown_at", None)
    with ThreadPoolExecutor(1) as left, ThreadPoolExecutor(1) as newer:
        with pytest.raises(KeyboardInterrupt), sigterm_interrupts():
            left.submit(int).result()
            raise KeyboardInterrupt
        monkeypatch.setattr(stopping, "_is_shutting_down", lambda: True)
        with pytest.raises(KeyboardInterrupt):
            newer.submit(run, [sys.executable, "-c", ""], echo=False).result(20)


@pytest.mark.skipif(sys.platform == "win32", reason="bake sets no SIGTERM handler on Windows")
def test_a_sigterm_stops_a_thread_after_an_inner_bake_command_left_another() -> None:
    command = [sys.executable, "-c", "import time; time.sleep(20)"]
    started = time.monotonic()
    with ThreadPoolExecutor(1) as left, pytest.raises(SystemExit), sigterm_interrupts():
        with pytest.raises(KeyboardInterrupt), sigterm_interrupts():
            left.submit(int).result()
            raise KeyboardInterrupt
        with ThreadPoolExecutor(1) as pool:
            pool.submit(run, command, echo=False)
            while all(list(recorder.live)):
                time.sleep(0.01)
            signal.raise_signal(signal.SIGTERM)
    assert time.monotonic() - started < 15


@pytest.mark.skipif(sys.platform == "win32", reason="bake sets no SIGTERM handler on Windows")
@pytest.mark.parametrize("first", [signal.SIGINT, signal.SIGTERM])
def test_a_sigterm_before_or_during_the_wait_ends_with_143_after_one_wait(
    first: signal.Signals, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[bool] = []

    def wait() -> None:
        waits.append(True)
        signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(recorder, "live", {Flag()})
    monkeypatch.setattr(recorder, "wait_for_all", wait)

    with pytest.raises((KeyboardInterrupt, SystemExit)) as raised, sigterm_interrupts():
        signal.raise_signal(first)

    assert getattr(raised.value, "code", None) == 143
    assert len(waits) == 1
    assert not recorder.spares_interactive


@pytest.mark.skipif(sys.platform == "win32", reason="bake sets no SIGTERM handler on Windows")
def test_a_sigterm_as_the_wait_takes_the_signals_leaves_your_ctrl_c_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = signal.getsignal(signal.SIGINT)
    real = signal.signal

    def set_handler(number: int, handler: Any) -> Any:
        old = real(number, handler)
        if number == signal.SIGINT and current_sigterm_handler() is not None:
            signal.raise_signal(signal.SIGTERM)
        return old

    monkeypatch.setattr(recorder, "live", {Flag()})
    monkeypatch.setattr(recorder, "wait_for_all", lambda: None)
    monkeypatch.setattr(signal, "signal", set_handler)
    with pytest.raises(SystemExit), sigterm_interrupts():
        raise KeyboardInterrupt

    assert signal.getsignal(signal.SIGINT) == before


@pytest.mark.parametrize(
    ("daemon", "sigint_stops", "waits"),
    [(False, False, True), (True, False, False), (False, True, False)],
)
def test_the_end_of_the_program_waits_only_for_an_interactive_command_of_an_ordinary_thread(
    daemon: bool, sigint_stops: bool, waits: bool
) -> None:
    is_open, may_close = threading.Event(), threading.Event()

    def hold() -> None:
        asks = Asks(sigint_stops=sigint_stops)
        asks.open()
        is_open.set()
        may_close.wait(20)
        asks.close()

    holder = threading.Thread(target=hold, daemon=daemon)
    ending = threading.Thread(target=recorder.wait_for_interactive)
    holder.start()
    assert is_open.wait(20)
    ending.start()
    ending.join(0.1 if waits else 20)
    try:
        assert ending.is_alive() == waits
    finally:
        may_close.set()
        holder.join()
        ending.join(20)
    assert not ending.is_alive()


def test_a_flag_wakes_its_waiter() -> None:
    flag = Flag()
    assert not flag.wait(0)
    threading.Timer(0.05, flag.set).start()
    assert flag.wait(5)
    flag.set()
    assert flag


@pytest.mark.skipif(sys.platform == "win32", reason="no process groups on Windows")
def test_the_number_of_a_group_that_is_gone_gets_no_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proc = subprocess.Popen(["true"], start_new_session=True)
    proc.wait()
    group = Group(proc, own_session=True)
    assert wait_until(group.is_gone)

    monkeypatch.setattr(os, "killpg", lambda *_: pytest.fail("another program was signalled"))
    group.send(signal.SIGKILL)


def test_a_group_that_ends_a_little_later_is_waited_for() -> None:
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(0.2)"], start_new_session=True
    )
    group = Group(proc, own_session=True)
    assert not group.is_gone()

    group.wait_until_gone(10)

    assert group.is_gone()


@pytest.mark.skipif(sys.platform != "win32", reason="taskkill is of Windows")
def test_a_command_ends_even_where_taskkill_does_not_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise OSError

    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    monkeypatch.setattr(subprocess, "run", refuse)
    Group(proc, own_session=True).send(signal.SIGTERM)

    assert proc.wait(10) != 0
