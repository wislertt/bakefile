import ctypes
import json
import os
import re
import shlex
import sys
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from pathlib import Path

from filelock import FileLock, Timeout

from bake.ui import console
from bake.ui.look import format_duration

__all__ = ["WAIT_REPEAT_SECONDS", "machine_lock", "machine_locks_dir"]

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


def _short(folder: Path) -> str:
    with suppress(ValueError, RuntimeError):
        return str(Path("~") / folder.relative_to(Path.home()))
    return str(folder)


def _write_holder(path: Path, command: str, folder: Path) -> None:
    details = {"pid": os.getpid(), "command": command, "folder": _short(folder)}
    # text for the waiting line only, so a failed write never costs the lock
    with suppress(OSError):
        scratch = path.with_name(f"{path.name}.{os.getpid()}")
        scratch.write_text(json.dumps(details), encoding="utf-8")
        # replaced whole, so a waiter never reads half a file
        scratch.replace(path)


def _holder(path: Path) -> str:
    try:
        details = json.loads(path.read_text(encoding="utf-8"))
        pid, command, folder = int(details["pid"]), str(details["command"]), str(details["folder"])
    except (OSError, ValueError, KeyError, TypeError):
        return _NO_DETAILS
    if not _pid_alive(pid):
        return _NO_DETAILS
    return f"pid {pid} ({command} in {folder})"


@contextmanager
def machine_lock(
    name: str,
    *,
    command: str | None = None,
    folder: Path | None = None,
    repeat_seconds: float = WAIT_REPEAT_SECONDS,
    say: Callable[[str], None] | None = None,
) -> Generator[None]:
    if not _NAME.fullmatch(name):
        raise ValueError(
            f"Invalid machine lock name {name!r}: it names a file, so use letters, digits, "
            "'.', '_' and '-'."
        )
    say = say or _say
    locks_dir = machine_locks_dir()
    locks_dir.mkdir(parents=True, exist_ok=True)
    holder_path = locks_dir / f"{name}.holder"
    # the OS lock only: a soft lock would outlive a killed holder
    lock = FileLock(locks_dir / f"{name}.lock", preserve_lock_file=True, fallback_to_soft=False)
    t0 = time.monotonic()
    try:
        lock.acquire(timeout=0)
    except Timeout:
        waiting = f'waiting for machine lock "{name}": held by '
        say(waiting + _holder(holder_path))
        while True:
            try:
                lock.acquire(timeout=repeat_seconds, poll_interval=_POLL_SECONDS)
                break
            except Timeout:
                elapsed = format_duration(time.monotonic() - t0)
                say(f"{waiting}{_holder(holder_path)}, {elapsed}")
    try:
        _write_holder(
            holder_path,
            command or shlex.join(["bake", *sys.argv[1:]]),
            folder or Path.cwd(),
        )
        yield
    finally:
        # removed while the lock is still held, so the next holder's details are never deleted
        with suppress(OSError):
            holder_path.unlink()
        lock.release()
