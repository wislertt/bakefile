import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from bakelib.spaces.base import machine_lock as machine_lock_module
from bakelib.spaces.base.machine_lock import (
    MachineLockWaitStopped,
    _pid_alive,
    machine_lock,
    machine_locks_dir,
)

# the holder details are the process's own command line and folder, as in a real `bake update`
_HOLD = """
import os, sys, time
from bakelib.spaces.base.machine_lock import machine_lock

name, folder = sys.argv[1:]
os.chdir(folder)
sys.argv[1:] = ["update"]
with machine_lock(name):
    print("held", os.getpid(), flush=True)
    time.sleep(60)
"""


@pytest.fixture
def cache_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(home))
    # the real resolver again: the autouse fixture points it at a fixed temp folder
    monkeypatch.setattr("bakelib.spaces.base.machine_lock.machine_locks_dir", machine_locks_dir)
    return home


_holder_pids: dict[subprocess.Popen[str], int] = {}


@pytest.fixture
def holder(cache_home: Path, tmp_path: Path) -> Generator[subprocess.Popen[str]]:
    # a second real process: an OS lock is only proven across processes
    _ = cache_home
    folder = tmp_path / "zerv"
    folder.mkdir()
    proc = subprocess.Popen(
        [sys.executable, "-c", _HOLD, "brew", str(folder)], stdout=subprocess.PIPE, text=True
    )
    assert proc.stdout is not None
    word, pid = proc.stdout.readline().split()
    assert word == "held"
    # on Windows a venv's python is a launcher, so the holder's own pid is not proc.pid
    _holder_pids[proc] = int(pid)
    yield proc
    proc.kill()
    proc.wait()
    del _holder_pids[proc]


def _wait_in_thread(
    name: str, said: list[str], *, repeat_seconds: float = 30.0
) -> tuple[threading.Thread, list[float]]:
    got: list[float] = []

    def wait() -> None:
        with machine_lock(name, say=said.append, repeat_seconds=repeat_seconds):
            got.append(time.monotonic())

    thread = threading.Thread(target=wait)
    thread.start()
    return thread, got


def _until(condition: Callable[[], object], timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def test_locks_dir_is_bake_locks_under_xdg_cache_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

    assert machine_locks_dir() == tmp_path / "bake" / "locks"


def test_locks_dir_falls_back_to_the_home_cache_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)

    assert machine_locks_dir() == Path.home() / ".cache" / "bake" / "locks"


def test_a_free_lock_is_taken_without_a_word_and_its_file_stays_after_release(
    cache_home: Path,
) -> None:
    said: list[str] = []

    with machine_lock("brew", say=said.append):
        pass

    assert said == []
    assert (cache_home / "bake" / "locks" / "brew.lock").is_file()


def test_a_waiter_names_the_holder_and_repeats_with_the_elapsed_time(
    holder: subprocess.Popen[str], tmp_path: Path
) -> None:
    said: list[str] = []
    thread, got = _wait_in_thread("brew", said, repeat_seconds=0.2)
    _until(lambda: len(said) >= 2)
    assert not got

    assert said[0] == (
        f'waiting for machine lock "brew": held by pid {_holder_pids[holder]} '
        f"(bake update in {machine_lock_module._home_relative(tmp_path / 'zerv')})"
    )
    assert said[1].startswith(said[0] + ", 0.")
    assert said[1].endswith("s")
    holder.kill()
    thread.join(timeout=10)
    assert got


def test_the_lock_is_free_at_once_when_its_holder_is_killed(
    holder: subprocess.Popen[str],
) -> None:
    said: list[str] = []
    thread, got = _wait_in_thread("brew", said)
    _until(lambda: said)

    killed_at = time.monotonic()
    holder.kill()
    thread.join(timeout=10)

    assert got
    assert got[0] - killed_at < 2


def test_a_waiter_stops_waiting_soon_after_it_is_told_to(cache_home: Path) -> None:
    _ = cache_home
    stop = threading.Event()
    said: list[str] = []
    ended: list[BaseException] = []

    def wait() -> None:
        try:
            with machine_lock("brew", say=said.append, stop=stop):
                pass
        except BaseException as exc:
            ended.append(exc)

    with machine_lock("brew"):
        thread = threading.Thread(target=wait)
        thread.start()
        _until(lambda: said)
        stop.set()
        thread.join(timeout=2)
        assert not thread.is_alive()

    assert [type(exc) for exc in ended] == [MachineLockWaitStopped]
    assert isinstance(ended[0], KeyboardInterrupt)


def test_a_waiter_says_another_bake_process_when_the_recorded_pid_is_not_alive(
    cache_home: Path,
) -> None:
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    said: list[str] = []
    with machine_lock("brew"):
        # the details a killed holder left behind, while someone else holds the lock
        (cache_home / "bake" / "locks" / "brew.holder").write_text(
            f'{{"pid": {dead.pid}, "command": "bake update", "folder": "/gone"}}'
        )
        thread, got = _wait_in_thread("brew", said)
        _until(lambda: said)

    thread.join(timeout=10)
    assert got
    assert said == ['waiting for machine lock "brew": held by another bake process']


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,
    reason="needs a live process this user may not signal",
)
def test_a_waiter_names_a_holder_it_may_not_signal_as_alive(cache_home: Path) -> None:
    said: list[str] = []
    with machine_lock("brew"):
        # pid 1 is always alive and belongs to root, so signalling it is refused
        (cache_home / "bake" / "locks" / "brew.holder").write_text(
            '{"pid": 1, "command": "bake update", "folder": "/x"}'
        )
        thread, _got = _wait_in_thread("brew", said)
        _until(lambda: said)

    thread.join(timeout=10)
    assert said == ['waiting for machine lock "brew": held by pid 1 (bake update in /x)']


def test_holder_details_take_no_part_in_who_gets_the_lock(cache_home: Path) -> None:
    locks = cache_home / "bake" / "locks"
    locks.mkdir(parents=True)
    # details naming a live pid, with nobody holding the OS lock
    (locks / "brew.holder").write_text(
        f'{{"pid": {os.getpid()}, "command": "bake update", "folder": "/x"}}'
    )
    said: list[str] = []

    with machine_lock("brew", say=said.append):
        pass

    assert said == []


def test_two_names_do_not_block_each_other(holder: subprocess.Popen[str]) -> None:
    _ = holder
    said: list[str] = []

    with machine_lock("rustup", say=said.append):
        pass

    assert said == []


def test_two_threads_of_one_process_wait_for_each_other(cache_home: Path) -> None:
    _ = cache_home
    said: list[str] = []
    with machine_lock("brew"):
        thread, got = _wait_in_thread("brew", said)
        _until(lambda: said)
        assert not got

    thread.join(timeout=10)
    assert got
    assert f"held by pid {os.getpid()} " in said[0]


def test_a_folder_under_home_is_shown_with_a_tilde(
    cache_home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _ = cache_home
    (tmp_path / "repos" / "zerv").mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "repos" / "zerv")
    monkeypatch.setattr(sys, "argv", ["bake", "update"])
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    said: list[str] = []
    with machine_lock("brew"):
        thread, _got = _wait_in_thread("brew", said)
        _until(lambda: said)

    thread.join(timeout=10)
    assert said[0].endswith(f"(bake update in {Path('~/repos/zerv')})")


@pytest.mark.parametrize("name", ["", "../brew", "a/b", ".hidden"])
def test_a_name_that_is_not_a_plain_file_name_is_refused(cache_home: Path, name: str) -> None:
    _ = cache_home
    with pytest.raises(ValueError, match="machine lock name"), machine_lock(name):
        pass


class _Kernel32:
    def __init__(self, *, handle: int, exit_code: int) -> None:
        self._handle = handle
        self._exit_code = exit_code
        self.closed: list[int] = []

    def OpenProcess(self, _access: int, _inherit: bool, _pid: int) -> int:  # noqa: N802
        return self._handle

    def GetExitCodeProcess(self, _handle: int, code: Any) -> int:  # noqa: N802
        code._obj.value = self._exit_code
        return 1

    def CloseHandle(self, handle: int) -> None:  # noqa: N802
        self.closed.append(handle)


@pytest.mark.parametrize(
    ("handle", "exit_code", "alive"),
    [(7, 259, True), (7, 0, False), (0, 259, False)],
    ids=["still active", "exited", "no such process"],
)
def test_on_windows_a_pid_is_alive_while_its_exit_code_is_still_active(
    monkeypatch: pytest.MonkeyPatch, handle: int, exit_code: int, alive: bool
) -> None:
    kernel32 = _Kernel32(handle=handle, exit_code=exit_code)
    monkeypatch.setattr(machine_lock_module.sys, "platform", "win32")
    monkeypatch.setattr(
        machine_lock_module.ctypes, "windll", SimpleNamespace(kernel32=kernel32), raising=False
    )

    assert _pid_alive(1234) is alive
    assert kernel32.closed == ([handle] if handle else [])
