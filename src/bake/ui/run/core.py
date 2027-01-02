import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from contextlib import suppress
from contextvars import copy_context
from dataclasses import dataclass
from functools import partial
from typing import IO, Any, Protocol

from bake.ui.open_lines import open_lines
from bake.ui.run.output import Keep, Reader, Terminal, feed, stuck_for
from bake.ui.run.stopping import (
    JOIN_LIMIT,
    LEAVE_AFTER,
    SLICE,
    Asks,
    Flag,
    Group,
    attend,
    pass_on_sigterm,
    recorder,
    stop,
    wait_until_unlisted,
)

FEEDER_LIMIT = 0.1
SLOW_DISPLAY_LIMIT = 1.0
# a signal, a shell's word for it, and STATUS_CONTROL_C_EXIT of Windows
CTRL_C_CODES = (-signal.SIGINT, 128 + signal.SIGINT, 0xC000013A)


@dataclass(frozen=True)
class Command:
    argv: list[str]
    # the only text for lines, logs and errors
    name: str
    cwd: str | None = None
    env: dict[str, str] | None = None
    stdin: int | IO[Any] | None = None
    input: bytes | None = None
    timeout: float | None = None
    show: bool = True
    keep: Keep = Keep.NOTHING
    # stderr goes into stdout
    merged: bool = False
    # False: interactive, the command shares the terminal with its caller
    own_session: bool = True


@dataclass(frozen=True)
class End:
    # None: never started
    code: int | None
    seconds: float
    # None: nothing is kept
    stdout: bytes | None
    stderr: bytes | None
    # the shown output did not end with a line break
    open_line: bool
    error: BaseException | None


# called on the runner's thread, and `line` on the readers'
class Display(Protocol):
    wants_lines: bool

    def starting(self) -> None: ...
    def started(self, pid: int) -> None: ...
    def line(self, raw: bytes) -> None: ...
    def ended(self, end: End) -> None: ...


def execute(command: Command, display: Display) -> End:
    asks = Asks(sigint_stops=command.own_session)
    life = _Life(command, display, asks)
    context = copy_context()
    work = partial(context.run, life.run)
    asked = attend(asks, work, "bake-run", life.begun, life.done, life.is_overdue)
    life.end_if_left()
    pass_on_sigterm(asked)
    life.report_display_error()
    error = asked or life.error()
    if error is not None:
        raise error
    if life.end is None:
        raise RuntimeError(f"{command.name} ended without a result")
    return life.end


# one command from start to end, on its own thread: no signal ever lands there
class _Life:
    def __init__(self, command: Command, display: Display, asks: Asks) -> None:
        self.begun = Flag()
        # nothing of the command runs any more
        self.over = Flag()
        # the display knows it too
        self.done = Flag()
        self.end: End | None = None
        self._command = command
        self._display = display
        self._display_error: BaseException | None = None
        self._asks = asks
        self._repeats_ctrl_c = not command.own_session and sys.platform != "win32"
        self._group: Group | None = None
        self._readers: list[Reader] = []
        self._feeder: threading.Thread | None = None
        self._deadline: float | None = None
        self._over_seen_at: float | None = None
        self._timed_out = False
        self._failure: BaseException | None = None
        self._kept: tuple[bytes | None, bytes | None] = None, None

    def run(self) -> None:
        self.begun.set()
        recorder.live.add(self.over)
        try:
            with Terminal() as terminal:
                self._live(terminal)
        finally:
            self.over.set()
            recorder.live.discard(self.over)
            # Python drops a Ctrl-C that lands in the clean-up of these on the main thread
            self._group = self._feeder = None
            self._readers.clear()
            self.done.set()

    def _live(self, terminal: Terminal) -> None:
        if self._asks.error() is not None:
            return
        began = time.monotonic()
        # what the program printed before comes first; a closed stream is not the command's
        for stream in sys.stdout, sys.stderr:
            with suppress(Exception):
                stream.flush()
        self._tell("starting")
        is_stopped = True
        self._note_began()
        try:
            if self._asks.error() is None:
                is_stopped = not self._watch(self._start())
        except BaseException as error:  # NOSONAR
            self._failure = error
        if self._group is not None and is_stopped:
            stop(self._group, self._asks)
        self._collect(is_stopped=is_stopped)
        self._note_ended()
        self.over.set()
        code = None if self._group is None else self._group.code
        was_cut = self._group is not None and (is_stopped or _ended_by_signal(code))
        if was_cut:
            terminal.restore(resets_screen=self._command.show)
        is_unseen = not self._command.own_session and not self._asks.records_signals
        if is_unseen and code in CTRL_C_CODES:
            self._asks.blame(KeyboardInterrupt())
        seconds = time.monotonic() - began
        error = self._asks.error() or self.error()
        self.end = End(code, seconds, *self._kept, self._has_open_line(), error)
        self._tell("ended", self.end)

    def _needs_pipes(self) -> bool:
        return self._command.keep is not Keep.NOTHING or self._display.wants_lines

    def _start(self) -> "subprocess.Popen[bytes]":
        command = self._command
        if command.timeout is not None:
            self._deadline = time.monotonic() + command.timeout
        stdout = stderr = None if command.show else subprocess.DEVNULL
        if self._needs_pipes():
            stdout = subprocess.PIPE
            stderr = subprocess.STDOUT if command.merged else subprocess.PIPE
        if self._repeats_ctrl_c:
            self._asks.give_ctrl_c()
        proc = subprocess.Popen(
            command.argv,
            bufsize=0,
            cwd=command.cwd,
            env=command.env,
            stdin=command.stdin if command.input is None else subprocess.PIPE,
            stdout=stdout,
            stderr=stderr,
            start_new_session=command.own_session,
            creationflags=_creation_flags(own_session=command.own_session),
        )
        if self._repeats_ctrl_c:
            self._asks.repeat_ctrl_c(proc.pid)
        else:
            self._asks.give_ctrl_c()
        self._group = Group(proc, own_session=command.own_session)
        self._tell("started", proc.pid)
        for fd, file in (1, proc.stdout), (2, proc.stderr):
            if file is not None:
                self._read(file, fd)
        if command.input is not None and proc.stdin is not None:
            self._feeder, proc.stdin = feed(proc.stdin, command.input), None
        return proc

    def _read(self, file: IO[bytes], fd: int) -> None:
        reader = Reader(
            file,
            self._command.keep,
            fd if self._command.show and _is_inherited(fd) else None,
            (lambda raw: self._tell("line", raw)) if self._display.wants_lines else None,
        )
        reader.start()
        self._readers.append(reader)

    # False: it has to be stopped
    def _watch(self, proc: "subprocess.Popen[bytes]") -> bool:
        while True:
            with suppress(subprocess.TimeoutExpired):
                proc.wait(SLICE)
                break
            if self._repeats_ctrl_c:
                self._asks.repeat_ctrl_c(proc.pid)
            if self._must_stop():
                return False
        ended_at = time.monotonic()
        while waiting := self._waited_for(ended_at):
            # looked at in time, while its number cannot belong to another program
            if self._group is not None:
                self._group.is_gone()
            if self._must_stop():
                return False
            waiting[0].join(0.01 if time.monotonic() < ended_at + 1 else SLICE)
        return not self._has_dead_reader()

    def _waited_for(self, ended_at: float) -> list[threading.Thread]:
        readers = [reader for reader in self._readers if not reader.has_settled(ended_at)]
        # a helper may read the input later
        feeders = [self._feeder] if self._feeder is not None and self._feeder.is_alive() else []
        return [*readers, *feeders]

    def _must_stop(self) -> bool:
        if self._asks.count():
            return True
        self._timed_out = self._deadline is not None and time.monotonic() >= self._deadline
        return self._timed_out or self._has_dead_reader()

    def _has_dead_reader(self) -> bool:
        for reader in self._readers:
            if reader.error is not None:
                kind = type(reader.error).__name__
                self._failure = RuntimeError(
                    f"the output of {self._command.name} could not be read: {kind}"
                )
        return self._failure is not None

    def _collect(self, *, is_stopped: bool) -> None:
        if is_stopped:
            limit = time.monotonic() + JOIN_LIMIT
            for reader in self._readers:
                reader.join(max(0.0, limit - time.monotonic()))
        if self._feeder is not None:
            self._feeder.join(FEEDER_LIMIT)
        kept = [reader.finish() for reader in self._readers]
        wait_until_unlisted(*(r.native_id for r in self._readers if not r.is_alive()))
        self._kept = kept[0] if kept else None, kept[1] if len(kept) > 1 else None

    def _has_open_line(self) -> bool:
        latest = max(self._readers, key=lambda reader: reader.shown_at, default=None)
        return latest is not None and latest.shown_last not in (b"", b"\n")

    def _note_began(self) -> None:
        if self._command.show:
            open_lines.command_began()

    def _note_ended(self) -> None:
        # a helper left running may write at any time, so its command counts as running
        if self._command.show and (self._group is None or self._group.is_gone()):
            open_lines.command_ended(*self._left_open())

    # the streams, 1 and 2, whose line the command may not have ended
    def _left_open(self) -> set[int]:
        if self._group is None:
            return set()
        if not self._readers:
            return {1, 2}
        ends = zip((1, 2), self._readers, strict=False)
        left = {fd for fd, reader in ends if reader.shown_last not in (b"", b"\n")}
        # under `2>&1` the two are one stream, and its latest writer counts
        return left | {2} if self._has_open_line() else left

    def _tell(self, name: str, *args: object) -> None:
        if self._display_error is None:
            try:
                getattr(self._display, name)(*args)
            except BaseException as error:  # NOSONAR
                self._display_error = error

    # the rest is called by the caller's thread

    def is_overdue(self) -> bool:
        # before the clock: a caller held up in between would take an old time for the end
        is_over = bool(self.over)
        now = time.monotonic()
        is_late = self._deadline is not None and now >= self._deadline
        if is_over:
            self._over_seen_at = self._over_seen_at or now
            is_asked = self._asks.error() is not None
            is_early = is_late or self._failure is not None or is_asked
            if not is_early or now < self._over_seen_at + SLOW_DISPLAY_LIMIT:
                return False
            # a display that is only slow gets more time, unless somebody waits for the stop
            if is_asked or stuck_for() >= SLOW_DISPLAY_LIMIT:
                return True
            # a read failure has no deadline, or a later one
            began = min(self._over_seen_at, self._deadline or self._over_seen_at)
            return now >= began + LEAVE_AFTER
        since = [at for at in (self._asks.first_at(), self._deadline) if at is not None]
        return bool(since) and now >= min(since) + LEAVE_AFTER

    def end_if_left(self) -> None:
        if self.over:
            return
        # the runner hangs, in a display for example, so the exit waits for it no more
        recorder.live.discard(self.over)
        group = self._group
        if group is not None:
            self._timed_out = self._deadline is not None and time.monotonic() >= self._deadline
            if sys.platform != "win32":
                group.send(signal.SIGKILL)

    def report_display_error(self) -> None:
        if self._display_error is None or isinstance(self._display_error, (OSError, ValueError)):
            return
        import logging  # pre-3.15-lazy

        kind = type(self._display_error).__name__
        logging.getLogger(__name__).warning("the display of a command failed: %s", kind)

    def error(self) -> BaseException | None:
        command = self._command
        if self._timed_out:
            stdout, stderr = self._kept if command.keep is Keep.ALL else (None, None)
            timeout = 0.0 if command.timeout is None else command.timeout
            return subprocess.TimeoutExpired(command.name, timeout, stdout, stderr)
        return None if self._failure is None else _clean(self._failure, command)


# a file opened after the program's stdout was closed takes its number, but is not for a command
def _is_inherited(fd: int) -> bool:
    if sys.platform == "win32":
        return True
    try:
        return os.get_inheritable(fd)
    except OSError:
        return False


def _is_shell(argv: list[str]) -> bool:
    return argv[:2] == ["/bin/sh", "-c"]


def _creation_flags(*, own_session: bool) -> int:
    if sys.platform == "win32" and own_session:
        return subprocess.CREATE_NEW_PROCESS_GROUP
    return 0


def _ended_by_signal(code: int | None) -> bool:
    # a shell answers 128 + the signal
    return code is not None and (code < 0 or code > 128)


# without the runner's frames, which hold the command and its environment
def _clean(error: BaseException, command: Command) -> BaseException:
    real_names = shlex.join(command.argv), command.argv[-1] if _is_shell(command.argv) else None
    if command.name not in real_names and not isinstance(error, RuntimeError):
        if isinstance(error, OSError) and error.errno is not None:
            is_folder = command.cwd is not None and error.filename == command.cwd
            named = command.cwd if is_folder else command.name
            return OSError(error.errno, os.strerror(error.errno), named)
        return ValueError(f"{command.name} could not be started")
    error.__cause__ = error.__context__ = error.__traceback__ = None
    return error
