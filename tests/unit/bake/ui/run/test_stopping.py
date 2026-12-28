import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from weakref import WeakSet

import pytest

from bake.ui.run.stopping import Asks, Flag, SigtermInterrupt, recorder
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
    monkeypatch.setattr(recorder, "known", WeakSet())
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


def test_a_flag_wakes_its_waiter() -> None:
    flag = Flag()
    assert not flag.wait(0)
    threading.Timer(0.05, flag.set).start()
    assert flag.wait(5)
    flag.set()
    assert flag
