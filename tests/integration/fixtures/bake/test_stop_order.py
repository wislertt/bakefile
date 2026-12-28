import signal
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest

from bake.ui.run.stopping import ONE_ASK, UNSEEN_TERM_AT, Asks, Group, stop

if sys.platform == "win32":
    pytest.skip("no process groups on Windows", allow_module_level=True)

# notes each signal it gets, and ends on none of them
NOTES_SIGNALS = """
import os, signal, time
def note(number, frame):
    # print() would raise when the signal lands inside the print below
    os.write(1, f"{signal.Signals(number).name} {time.monotonic()}\\n".encode())
for number in (signal.SIGINT, signal.SIGTERM):
    signal.signal(number, note)
print("ready", flush=True)
while True:
    time.sleep(60)
"""
# the command itself ends on SIGINT, its helper on none
LEAVES_A_HELPER = f"""
import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", {NOTES_SIGNALS!r}])
time.sleep(60)
"""


@contextmanager
def _started(script: str, *, own_session: bool = True) -> Generator[subprocess.Popen[bytes]]:
    proc = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=own_session,
    )
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline() == b"ready\n"
        yield proc
    finally:
        proc.kill()
        proc.communicate()


def _stop_and_list(script: str, *, own_session: bool = True) -> list[tuple[str, float]]:
    with _started(script, own_session=own_session) as proc:
        asks = Asks()
        asks.open()
        asks.add(signal.SIGINT)
        began = time.monotonic()
        group = Group(proc, own_session=own_session)
        stop(group, asks)
        ended = time.monotonic() - began
        asks.close()
        assert group.is_gone()
        assert proc.stdout is not None
        noted = [line.split() for line in proc.stdout.read().decode().splitlines()]
        return [*((name, float(at) - began) for name, at in noted), ("gone", ended)]


def _assert_steps(got: list[tuple[str, float]], expected: list[tuple[str, float]]) -> None:
    assert [name for name, _ in got] == [name for name, _ in expected]
    for (name, at), (_, expected_at) in zip(got, expected, strict=True):
        # 1 s later is where the SIGTERM of a program that records signals comes
        slack = 0.8 if expected_at == UNSEEN_TERM_AT else 1.2
        assert expected_at - 0.05 <= at < expected_at + slack, (name, got)


def test_a_command_that_ends_on_nothing_gets_each_step_at_its_time() -> None:
    with ThreadPoolExecutor(2) as others:
        in_a_thread = others.submit(_stop_and_list, NOTES_SIGNALS)
        with_a_helper = others.submit(_stop_and_list, LEAVES_A_HELPER)
        on_main = _stop_and_list(NOTES_SIGNALS)

    _assert_steps(on_main, [("SIGINT", 0), ("SIGTERM", 3.5), ("SIGTERM", 4.5), ("gone", 5)])
    _assert_steps(
        in_a_thread.result(), [("SIGINT", 0), ("SIGTERM", 2.5), ("SIGTERM", 4.5), ("gone", 5)]
    )
    _assert_steps(
        with_a_helper.result(), [("SIGINT", 0), ("SIGTERM", 2.5), ("SIGTERM", 4.5), ("gone", 5)]
    )


def test_a_caller_that_ignores_sigint_sends_sigterm_at_once() -> None:
    before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        got = _stop_and_list(NOTES_SIGNALS)
    finally:
        signal.signal(signal.SIGINT, before)

    _assert_steps(got, [("SIGTERM", 0), ("SIGTERM", 3.5), ("SIGTERM", 4.5), ("gone", 5)])


def test_an_interactive_command_gets_no_sigint_and_is_killed_after_five_seconds() -> None:
    got = _stop_and_list(NOTES_SIGNALS, own_session=False)

    _assert_steps(got, [("SIGTERM", 0), ("SIGTERM", 3.5), ("SIGTERM", 4.5), ("gone", 5)])


def test_each_further_ask_moves_one_step_on() -> None:
    with _started(NOTES_SIGNALS) as proc:
        asks = Asks()
        asks.add(signal.SIGINT)
        timer = threading.Timer(0.4, asks.add, [signal.SIGINT])
        timer.start()
        began = time.monotonic()
        stop(Group(proc, own_session=True), asks)
        ended = time.monotonic() - began
        assert proc.stdout is not None
        names = [line.split()[0] for line in proc.stdout.read().splitlines()]

    assert names == [b"SIGINT", b"SIGTERM", b"SIGTERM"]
    assert 1.35 < ended < 3.5


# an outer program's stop sends SIGTERM twice and then SIGKILL: this one must be done first
def test_a_second_sigterm_of_an_outer_stop_kills_the_command_at_once() -> None:
    # a busy computer only makes it later
    assert any(0 <= _seconds_from_second_sigterm_to_end() < 0.35 for _ in range(3))


def _seconds_from_second_sigterm_to_end() -> float:
    asks = Asks()
    asked_at: list[float] = []

    def ask_twice() -> None:
        for _ in range(2):
            time.sleep(ONE_ASK + 0.05)
            asked_at.append(time.monotonic())
            asks.add(signal.SIGTERM)

    asker = threading.Thread(target=ask_twice)
    with _started(NOTES_SIGNALS) as proc:
        asks.add(signal.SIGINT)
        asker.start()
        stop(Group(proc, own_session=True), asks)
        ended_at = time.monotonic()
        asker.join()
    return ended_at - asked_at[-1]


# an outer program's timed SIGTERM comes at the same moment as this one's own
def test_an_ask_just_after_a_timed_step_quickens_the_next_ones() -> None:
    with _started(NOTES_SIGNALS) as proc:
        asks = Asks()
        asks.add(signal.SIGINT)
        timer = threading.Timer(2.6, asks.add, [signal.SIGTERM])
        timer.start()
        began = time.monotonic()
        stop(Group(proc, own_session=True), asks)
        ended = time.monotonic() - began
        assert proc.stdout is not None
        noted = [line.split() for line in proc.stdout.read().decode().splitlines()]

    got = [*((name, float(at) - began) for name, at in noted), ("gone", ended)]
    _assert_steps(got, [("SIGINT", 0), ("SIGTERM", 2.5), ("SIGTERM", 3), ("gone", 3.5)])
