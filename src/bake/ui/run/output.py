import os
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from contextvars import copy_context
from enum import Enum
from typing import IO, Any, ClassVar, Self, TextIO, cast

if sys.platform != "win32":
    import select
    import termios

# as much as a pipe holds, so one read takes all that waits in it
CHUNK = 65536
TAIL_LINES = 50
TAIL_BYTES = 1 << 20
# a helper left running holds the pipe open: what is there by then is enough
QUIET_AFTER = 0.05
SETTLE_LIMIT = 1.0

SHOW_CURSOR_AND_RESET_COLOUR = b"\x1b[?25h\x1b[0m"


class Keep(Enum):
    NOTHING = "nothing"
    TAIL = "tail"
    ALL = "all"


def write_all(fd: int, data: bytes, is_over: Callable[[], bool] = lambda: False) -> None:
    left = memoryview(data)
    while left and not is_over():
        try:
            left = left[os.write(fd, left) :]
        except BlockingIOError:
            time.sleep(0.01)


# small enough that a slow terminal takes each piece well within a second
PIECE = 4096
# since when each thread is in a write of one piece, and to which stream
_writing: dict[int, tuple[float, TextIO]] = {}


# with a stream, only the writes to it and those of `thread` count
def stuck_for(stream: TextIO | None = None, thread: int | None = None) -> float:
    now = time.monotonic()
    writes = list(_writing.items())
    return now - min(
        (at for by, (at, to) in writes if stream is None or to is stream or by == thread),
        default=now,
    )


# Python cannot end while a thread is stuck in `stream.write`: it holds the stream's lock
class _Unlocked:
    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)

    def write(self, text: str) -> int:
        stream, thread = self._stream, threading.current_thread()
        data = text.encode(stream.encoding, stream.errors or "strict")
        try:
            for start in range(0, len(data) or 1, PIECE):
                if getattr(thread, "is_dropped", False):
                    raise SystemExit
                _writing[threading.get_ident()] = time.monotonic(), stream
                if not start:
                    stream.flush()
                write_all(stream.fileno(), data[start : start + PIECE])
        finally:
            _writing.pop(threading.get_ident(), None)
        return len(text)


def unlocked(stream: TextIO) -> TextIO:
    is_own = stream is sys.__stdout__ or stream is sys.__stderr__
    if sys.platform == "win32" or stream is None or not is_own:
        return stream
    return cast("TextIO", _Unlocked(stream))


class Reader(threading.Thread):
    def __init__(
        self,
        file: IO[bytes],
        keep: Keep,
        show_on: int | None = None,
        on_line: Callable[[bytes], None] | None = None,
    ) -> None:
        context = copy_context()
        super().__init__(target=context.run, args=(self._read,), name="bake-read", daemon=True)
        self.error: BaseException | None = None
        self.shown_at = 0.0
        self.shown_last = b""
        self._file = file
        self._keep = keep
        self._show_on = show_on
        self._on_line = on_line
        # held for moments only, never around a read, a write or the display
        self._lock = threading.Lock()
        self._chunks: deque[bytes] = deque()
        self._size = 0
        self._breaks = 0
        # the start of a line whose end has yet to come, in pieces: joining at each read is slow
        self._rest: list[bytes] = []
        self._is_finished = False
        # True: all that was read is kept, shown and passed on
        self._is_waiting = False
        self._read_since = 0.0
        # what was written before this moment is kept, shown and passed on
        self._taken_until = 0.0
        self._last_data_at = 0.0
        self._idle_since: float | None = None

    def _read(self) -> None:
        try:
            # a helper left alone may go on writing: read on, so it is not disturbed
            self._read_since = time.monotonic()
            while data := self._next():
                self._last_data_at = time.monotonic()
                self._take(data)
                self._taken_until, self._read_since = self._read_since, time.monotonic()
        except BaseException as error:  # NOSONAR
            self.error = error
        finally:
            with self._lock:
                self._file.close()

    def _next(self) -> bytes:
        fd = self._file.fileno()
        self._is_waiting = True
        if sys.platform != "win32":
            poll = select.poll()
            poll.register(fd, select.POLLIN)
            poll.poll()
            # before the read: an empty pipe and a waiting reader mean that all was taken
            self._is_waiting = False
        data = os.read(fd, CHUNK)
        self._is_waiting = False
        return data

    def _take(self, data: bytes) -> None:
        lines: list[bytes] = []
        with self._lock:
            if not self._is_finished:
                self._store(data)
                if self._on_line is not None:
                    lines = self._split(data)
        self._show(data)
        for line in lines:
            if self._on_line is not None and not self._is_finished:
                self._on_line(line)

    def _split(self, data: bytes) -> list[bytes]:
        self._rest.append(data)
        if b"\n" not in data:
            return []
        *lines, rest = b"".join(self._rest).split(b"\n")
        self._rest = [rest]
        return lines

    def _store(self, data: bytes) -> None:
        if self._keep is Keep.NOTHING:
            return
        self._chunks.append(data)
        if self._keep is Keep.ALL:
            return
        self._size += len(data)
        self._breaks += data.count(b"\n")
        while len(self._chunks) > 1:
            size, breaks = len(self._chunks[0]), self._chunks[0].count(b"\n")
            if self._breaks - breaks <= TAIL_LINES and self._size - size < TAIL_BYTES:
                return
            self._chunks.popleft()
            self._size -= size
            self._breaks -= breaks

    def _show(self, data: bytes) -> None:
        if self._show_on is None or self._is_cut():
            return
        try:
            write_all(self._show_on, data, self._is_cut)
        except OSError:
            # nobody looks any more; the capture goes on
            self._show_on = None
            return
        self.shown_at, self.shown_last = time.monotonic(), data[-1:]

    # without a capture, a helper's later output is shown as if it wrote there itself
    def _is_cut(self) -> bool:
        return self._is_finished and self._keep is not Keep.NOTHING

    def has_settled(self, ended_at: float) -> bool:
        if not self.is_alive():
            return True
        if self._keep is Keep.ALL:
            return False
        held, is_empty = self._look_at_pipe()
        if not held:
            return False
        now = time.monotonic()
        if now >= ended_at + SETTLE_LIMIT and self._has_taken_all_before(ended_at, is_empty):
            return True
        # one look is not enough: a slow computer can hold up the reader between read and keep
        if not is_empty or not self._is_waiting:
            self._idle_since = None
            return False
        self._idle_since = self._idle_since or now
        return now >= max(self._idle_since, self._last_data_at) + QUIET_AFTER

    def _has_taken_all_before(self, moment: float, is_empty: bool) -> bool:
        if sys.platform == "win32":
            # no look at the pipe there: a read that still waits is taken to have found it empty
            is_empty = time.monotonic() >= self._read_since + QUIET_AFTER
        return (is_empty and self._is_waiting) or self._taken_until >= moment

    def _look_at_pipe(self) -> tuple[bool, bool]:
        if sys.platform == "win32":
            return True, False
        with self._lock:
            if self._file.closed:
                return False, True
            poll = select.poll()
            poll.register(self._file.fileno(), select.POLLIN)
            events = [event for _, event in poll.poll(0)]
        return not any(event & select.POLLHUP for event in events), not events

    # from here on nothing more is kept or passed on
    def finish(self) -> bytes | None:
        with self._lock:
            self._is_finished = True
            rest, self._rest = b"".join(self._rest), []
            kept = b"".join(self._chunks)
            self._chunks.clear()
        if rest and self._on_line is not None:
            self._on_line(rest)
        return None if self._keep is Keep.NOTHING else kept


def feed(pipe: IO[bytes], data: bytes) -> threading.Thread:
    def write() -> None:
        # a command may end without reading its input
        with suppress(OSError):
            write_all(pipe.fileno(), data)
        with suppress(OSError):
            pipe.close()

    feeder = threading.Thread(target=write, name="bake-feed", daemon=True)
    feeder.start()
    return feeder


class Terminal:
    # of the commands that run now, in the order they started
    _live: ClassVar[list["Terminal"]] = []
    _lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(self) -> None:
        self._fd: int | None = None
        self._before: list[Any] = []

    def __enter__(self) -> Self:
        with self._lock:
            self._look()
            self._live.append(self)
        return self

    def __exit__(self, *_: object) -> None:
        with self._lock:
            self._live.remove(self)

    def _look(self) -> None:
        if sys.platform == "win32":
            return
        for fd in 0, 1, 2:
            with suppress(OSError, termios.error):
                self._before = termios.tcgetattr(fd)
                self._fd = fd
                return

    # a killed editor or prompt leaves the terminal without echo, cursor or plain colours
    def restore(self, *, resets_screen: bool) -> None:
        if sys.platform == "win32" or self._fd is None:
            return
        with suppress(OSError, termios.error):
            # another program's terminal by now: changing it would stop this one
            if os.tcgetpgrp(self._fd) != os.getpgrp():
                return
            with self._lock:
                termios.tcsetattr(self._fd, termios.TCSANOW, self._before)
                # a command that started later saw what this one had made of the terminal
                for later in self._live[self._live.index(self) + 1 :]:
                    later._before = self._before
            screen = next((fd for fd in (1, 2) if os.isatty(fd)), None)
            if resets_screen and screen is not None:
                write_all(screen, SHOW_CURSOR_AND_RESET_COLOUR)
