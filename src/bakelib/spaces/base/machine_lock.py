import ctypes
import json
import os
import re
import shlex
import sys
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING

from bake.ui import console
from bake.ui.look import format_duration

if TYPE_CHECKING:
    from filelock import FileLock

__all__ = [
    "BREW_MACHINE_LOCK",
    "FNOX_MACHINE_LOCK",
    "RUSTUP_MACHINE_LOCK",
    "WAIT_REPEAT_SECONDS",
    "machine_lock",
    "machine_locks_dir",
]

# the names bakelib's own steps hold; a step of another Space that runs the same tool takes its name
BREW_MACHINE_LOCK = "brew"
RUSTUP_MACHINE_LOCK = "rustup"
FNOX_MACHINE_LOCK = "fnox"

WAIT_REPEAT_SECONDS = 30.0
_POLL_SECONDS = 0.1
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_NO_DETAILS = "another bake process"
_STILL_ACTIVE = 259
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def machine_locks_dir() -> Path:
    xdg_cache_home = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache_home and Path(xdg_cache_home).is_absolute():
        return Path(xdg_cache_home) / "bake" / "locks"
    return Path.home() / ".cache" / "bake" / "locks"


def _say(message: str) -> None:
    console.info(message, markup=False)


def _pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        # os.kill(pid, 0) is CTRL_C_EVENT on Windows, so ask for the exit code instead
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and (
                code.value == _STILL_ACTIVE
            )
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _home_relative(folder: Path) -> str:
    with suppress(ValueError, RuntimeError):
        return str(Path("~") / folder.relative_to(Path.home()))
    return str(folder)


def _write_holder(path: Path) -> None:
    details = {
        "pid": os.getpid(),
        "command": shlex.join(["bake", *sys.argv[1:]]),
        "folder": _home_relative(Path.cwd()),
    }
    # text for the waiting line only, so a failed write never costs the lock
    with suppress(OSError):
        scratch = path.with_name(f"{path.name}.{os.getpid()}")
        scratch.write_text(json.dumps(details), encoding="utf-8")
        # replaced whole, so a waiter never reads half a file
        scratch.replace(path)


def _describe_holder(path: Path) -> str:
    try:
        details = json.loads(path.read_text(encoding="utf-8"))
        pid, command, folder = int(details["pid"]), str(details["command"]), str(details["folder"])
    except (OSError, ValueError, KeyError, TypeError):
        return _NO_DETAILS
    if not _pid_alive(pid):
        return _NO_DETAILS
    return f"pid {pid} ({command} in {folder})"


def _wait(
    lock: "FileLock",
    name: str,
    holder_path: Path,
    *,
    repeat_seconds: float,
    say: Callable[[str], None],
    stop: threading.Event | None,
) -> None:
    # pre-3.15-lazy
    from filelock import Timeout

    t0 = time.monotonic()
    waiting = f'waiting for machine lock "{name}": held by '
    say(waiting + _describe_holder(holder_path))
    said_at = t0
    while True:
        # a worker thread gets no KeyboardInterrupt, so the run that was interrupted sets stop
        if stop is None:
            time.sleep(_POLL_SECONDS)
        elif stop.wait(_POLL_SECONDS):
            raise KeyboardInterrupt
        try:
            lock.acquire(timeout=0)
            return
        except Timeout:
            if time.monotonic() - said_at >= repeat_seconds:
                said_at = time.monotonic()
                say(f"{waiting}{_describe_holder(holder_path)}, {format_duration(said_at - t0)}")


@contextmanager
def machine_lock(
    name: str,
    *,
    repeat_seconds: float = WAIT_REPEAT_SECONDS,
    say: Callable[[str], None] | None = None,
    stop: threading.Event | None = None,
) -> Generator[None]:
    if not _NAME.fullmatch(name):
        raise ValueError(
            f"Invalid machine lock name {name!r}: it names a file, so use letters, digits, "
            "'.', '_' and '-'."
        )
    # pre-3.15-lazy
    from filelock import FileLock, Timeout

    say = say or _say
    locks_dir = machine_locks_dir()
    locks_dir.mkdir(parents=True, exist_ok=True)
    holder_path = locks_dir / f"{name}.holder"
    # the OS lock only: a soft lock would outlive a killed holder
    lock = FileLock(locks_dir / f"{name}.lock", preserve_lock_file=True, fallback_to_soft=False)
    try:
        lock.acquire(timeout=0)
    except Timeout:
        _wait(lock, name, holder_path, repeat_seconds=repeat_seconds, say=say, stop=stop)
    try:
        _write_holder(holder_path)
        yield
    finally:
        # removed while the lock is still held, so the next holder's details are never deleted
        with suppress(OSError):
            holder_path.unlink()
        lock.release()
