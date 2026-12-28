import codecs
import contextlib
import ctypes
import errno
import os
import select
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Any, TextIO

from bake.utils._sigterm import InterruptOnce
from bake.utils.settings import bake_settings

# No PTY locks needed - each thread reads from its own PTY fd independently
# Locks were causing race conditions where threads waited while their process exited

_PIPE_CHUNK = 65536
_READ_CHUNK = 4096  # tty line discipline delivers ~4KB per read regardless of ask

# Declared unconditionally so type checkers and tests on every platform see
# the attribute. Only loaded on darwin: CDLL(None) is the process self-handle
# on POSIX (sysctl lives in libc there), but on Windows it raises, and sysctl
# is never called off darwin anyway. Tests fake _libc everywhere.
_libc: Any = None
_SZOMB = 5  # sys/proc.h: p_stat value for a zombie (darwin only)
_P_WEXIT = 0x2000  # p_flag: process is working on exiting (darwin only)

if sys.platform == "darwin":
    _libc = ctypes.CDLL(None, use_errno=True)


def _process_is_exiting(pid: int) -> bool:
    """Read the child's kinfo_proc via sysctl without touching it.

    P_WEXIT is set inside exit1(), after the child's last userspace write but
    ~0.6s before the session-leader exit processing that discards unread PTY
    master data on macOS. SZOMB covers the final transition. Any wait syscall
    (waitpid, waitid, poll) that observes the child reapable triggers that
    teardown, so reader threads must never poll() the child on darwin.
    """
    mib = (ctypes.c_int * 4)(1, 14, 1, pid)  # CTL_KERN, KERN_PROC, KERN_PROC_PID
    buf = ctypes.create_string_buffer(1024)
    size = ctypes.c_size_t(1024)
    if _libc.sysctl(mib, 4, buf, ctypes.byref(size), None, 0) != 0:
        err = ctypes.get_errno()
        if err == errno.ESRCH:
            return True  # pid gone: nothing to wait for
        raise OSError(err, os.strerror(err))
    if size.value == 0:  # pid gone: already reaped or never existed
        return True
    # struct extern_proc: p_flag int @32, p_stat char @36, p_pid int @40
    assert int.from_bytes(buf.raw[40:44], "little") == pid  # layout guard
    return buf.raw[36] == _SZOMB or bool(int.from_bytes(buf.raw[32:36], "little") & _P_WEXIT)


def _reader_should_drain(proc: subprocess.Popen) -> bool:
    """True when the child is done and the reader should drain its master fd.

    poll() is a wait syscall: on darwin the call that observes the child
    reapable discards unread PTY master data, so the reader checks process
    state via sysctl instead. Other platforms never discard on reap.
    """
    if sys.platform == "darwin":
        return _process_is_exiting(proc.pid)
    return proc.poll() is not None


def _is_data(stdout: TextIO) -> bool:
    # redirected away from bake's own lines, so the command's bytes must reach it untouched
    if stdout.isatty() or bake_settings.github_actions_workflow_commands():
        return False
    try:
        return not os.path.sameopenfile(stdout.fileno(), sys.stderr.fileno())
    except (OSError, ValueError, AttributeError):
        return True


class OutputSplitter:
    def __init__(
        self,
        stream: bool = True,
        capture: bool = True,
        pty_fd: int | None = None,
        stderr_pty_fd: int | None = None,
        encoding: str | None = None,
        drain_timeout: float | None = 10.0,
        on_first_output: Callable[[], None] | None = None,
    ):
        self._stream = stream
        self._on_first_output = on_first_output
        self._first_output_lock = threading.Lock()
        self._capture = capture
        self._pty_fd = pty_fd
        self._stderr_pty_fd = stderr_pty_fd
        self._encoding = encoding
        self._drain_timeout = drain_timeout
        self._pty_locks: dict[int, threading.Lock] = {}
        self._stdout_data = b""
        self._stderr_data = b""
        self._open_lines: set[TextIO] = set()
        self._failed_targets: set[TextIO] = set()
        self._decoders: dict[TextIO, codecs.IncrementalDecoder] = {}

    def _read_stream(self, stream, target, output_list):
        if not self._capture:
            for line in iter(stream.readline, b""):
                if self._stream:
                    self._first_output()
                    self._write(target, line)
            stream.close()
            return
        # by chunk: a prompt shows before its line ends (an unbuffered pipe has no read1)
        read = getattr(stream, "read1", stream.read)
        while data := read(_PIPE_CHUNK):
            output_list.append(data)
            if self._stream:
                self._show_captured(target, data)
        stream.close()

    def _show_captured(self, target, data: bytes) -> None:
        if target in self._failed_targets:
            return
        # a screen that fails must not change what is captured
        try:
            self._first_output()
            self._write(target, data)
        except (OSError, ValueError):
            self._failed_targets.add(target)
            self._open_lines.discard(target)

    def _handle_data(self, data: bytes, target, output_list) -> bool:
        """Handle data chunk: return False if data is empty (EOF)."""
        if not data:
            return False
        if self._stream:
            self._first_output()
            self._write(target, data)
        if self._capture:
            output_list.append(data)
        return True

    def _write(self, target, data: bytes) -> None:
        self._put(target, data)
        if data.endswith(b"\n"):
            self._open_lines.discard(target)
        else:
            self._open_lines.add(target)

    def _put(self, target, data: bytes) -> None:
        buffer = getattr(target, "buffer", None)
        if buffer is not None:
            buffer.write(data)
            buffer.flush()
            return
        # a replaced stdout can take text only, such as a StringIO or a notebook's
        decoder = self._decoders.get(target)
        if decoder is None:
            decoder = codecs.getincrementaldecoder(self._encoding or "utf-8")(errors="replace")
            self._decoders[target] = decoder
        target.write(decoder.decode(data))
        target.flush()

    def _first_output(self) -> None:
        if self._on_first_output is None:
            return
        # cleared only after the callback returns, so the other reader cannot write before it ends
        with self._first_output_lock:
            callback = self._on_first_output
            if callback is not None:
                try:
                    callback()
                finally:
                    self._on_first_output = None

    def _fd_lock(self, pty_fd: int) -> threading.Lock:
        """Per-fd lock serializing read+handle between consumers.

        The reader thread and rescue_pending may both drain the same
        master fd. A read by one and a read by the other can complete in
        opposite order to how the chunks are then appended to the capture
        (seen in CI as a JSON doc whose tail preceded its head). Holding
        the lock across read+handle makes each chunk append in kernel
        FIFO order regardless of which consumer wins the race.
        """
        lock = self._pty_locks.get(pty_fd)
        if lock is None:
            lock = threading.Lock()
            self._pty_locks[pty_fd] = lock
        return lock

    def _read_pty_eio_safe(self, pty_fd: int) -> bytes | None:
        """Read from PTY, treating EIO as EOF (returns None)."""
        try:
            return os.read(pty_fd, _READ_CHUNK)
        except OSError as e:
            if e.errno == errno.EIO:
                return None
            raise

    def _try_immediate_read(self, pty_fd: int, target, output_list) -> bool:
        """Try immediate non-blocking read. Returns True if should continue."""
        import fcntl

        flags = fcntl.fcntl(pty_fd, fcntl.F_GETFL)
        fcntl.fcntl(pty_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        try:
            with self._fd_lock(pty_fd):
                data = self._read_pty_eio_safe(pty_fd)
                return not (data is None or not self._handle_data(data, target, output_list))
        finally:
            # Restore on EAGAIN too: a leaked O_NONBLOCK makes drain misread EAGAIN as EOF
            fcntl.fcntl(pty_fd, fcntl.F_SETFL, flags)

    def _blocking_pty_read(self, pty_fd: int, target, output_list) -> bool:
        """Try select-based blocking read. Returns True if should continue."""
        import fcntl

        flags = fcntl.fcntl(pty_fd, fcntl.F_GETFL)
        fcntl.fcntl(pty_fd, fcntl.F_SETFL, flags)

        # select inside the lock (same invariant as rescue_pending): with it
        # held, a ready fd still has the selected chunk on read. Selecting
        # outside let rescue_pending steal the chunk, and the blocking read
        # then waited forever for EIO that needs the parent's slave fds
        # released first (CI deadlock).
        with self._fd_lock(pty_fd):
            ready, _, _ = select.select([pty_fd], [], [], 0.1)
            if ready:
                try:
                    data = self._read_pty_eio_safe(pty_fd)
                except BlockingIOError:
                    # unreachable while every consumer takes the lock;
                    # guards a leaked O_NONBLOCK flag
                    return True
                if data is None or not self._handle_data(data, target, output_list):
                    return False
        return True

    def _read_pty(self, pty_fd: int, target, output_list, proc: subprocess.Popen):
        """Read from PTY file descriptor in chunks and stream to output."""
        try:
            while True:
                try:
                    if not self._try_immediate_read(pty_fd, target, output_list):
                        break
                except BlockingIOError:
                    if not self._blocking_pty_read(pty_fd, target, output_list):
                        break

                if _reader_should_drain(proc):
                    self._drain_pty(pty_fd, target, output_list)
                    break
        finally:
            os.close(pty_fd)

    def _read_pty_data(self, pty_fd: int, target, output_list) -> bool:
        """Read and handle available PTY data. Returns False on EOF/error."""
        try:
            data = os.read(pty_fd, 4096)
            return self._handle_data(data, target, output_list)
        except OSError:
            return False

    def _try_select_read(self, pty_fd: int, timeout: float) -> tuple[bool, bool]:
        """Try to read using select.select().

        Returns:
            (success, has_data): success if select worked, has_data if ready
        """
        try:
            ready, _, _ = select.select([pty_fd], [], [], timeout)
            return True, bool(ready)
        except OSError:
            # On Windows, select.select() raises OSError for non-socket file descriptors
            return False, False

    def _read_and_handle(self, pty_fd: int, target, output_list) -> bool:
        """Read from PTY and handle data.

        Returns:
            True if data was handled (or EAGAIN - no data yet), False if EOF/error
        """
        try:
            with self._fd_lock(pty_fd):
                data = os.read(pty_fd, _READ_CHUNK)
                return self._handle_data(data, target, output_list)
        except BlockingIOError:
            return True
        except OSError:
            return False

    def _handle_data_ready(self, pty_fd: int, target, output_list) -> bool:
        """Handle data ready from select.

        Returns:
            True if should continue draining, False if done
        """
        return self._read_and_handle(pty_fd, target, output_list)

    def _handle_timeout(
        self,
        pty_fd: int,
        target,
        output_list,
        select_works: bool,
        consecutive_timeouts: int,
    ) -> tuple[bool, int]:
        """Handle timeout when no data ready.

        Returns:
            (should_continue, new_timeout_count)
        """
        # Probe only where select is unusable: a direct read can block past the drain deadline
        if not select_works:
            if not self._read_and_handle(pty_fd, target, output_list):
                return False, 0
            return True, 0  # Got data, reset timeout counter
        return True, consecutive_timeouts + 1

    def _drain_pty(self, pty_fd: int, target, output_list):
        """Drain remaining PTY data after the main process exits.

        Master EOF (EIO) only arrives once every slave fd closes, grandchildren
        included, so draining to EOF matches pipe semantics. drain_timeout caps
        the wait (None = forever, subprocess parity).
        """
        time.sleep(0.005)

        deadline = None if self._drain_timeout is None else time.monotonic() + self._drain_timeout

        with contextlib.suppress(OSError):  # pragma: no cover
            self._drain_loop(pty_fd, target, output_list, deadline)

    def _past_deadline(self, deadline: float | None) -> bool:
        return deadline is not None and time.monotonic() >= deadline

    def _drain_loop(self, pty_fd: int, target, output_list, deadline: float | None) -> None:
        timeout = 0.05
        consecutive_timeouts = 0
        select_works = True

        while not self._past_deadline(deadline):
            if select_works:
                select_works, ready = self._try_select_read(pty_fd, timeout)
            else:
                ready = False

            if ready:
                # Data ready - read and handle
                if not self._handle_data_ready(pty_fd, target, output_list):
                    return
                consecutive_timeouts = 0
                timeout = 0.02
                continue

            # No data ready - increment timeout and try direct read
            timeout = min(timeout * 1.5, 0.2)

            should_continue, consecutive_timeouts = self._handle_timeout(
                pty_fd, target, output_list, select_works, consecutive_timeouts
            )
            if not should_continue:
                return

    def rescue_pending(self, master_fds, threads, once: InterruptOnce) -> None:
        """Recover pending master data immediately after the child exits.

        macOS discards unread PTY master data when the session leader is
        reaped, and reader threads may not have consumed it yet under CPU
        contention. Drain from the calling thread here, before finalize joins
        the readers. Data already read by a racing reader is not duplicated
        (the kernel queue is consumed once).
        """
        # Reader threads may still be draining this fd: two consumers
        # appending chunks in whichever order their reads complete can
        # reorder the capture (seen in CI as a JSON doc whose tail
        # preceded its head). _fd_lock serializes read+handle per fd.
        for pty_fd, (_, output_list, name) in zip(master_fds, threads, strict=True):
            target = sys.stdout if name == "stdout" else sys.stderr
            may_have_more = True
            while may_have_more:
                once.raise_recorded()
                may_have_more = self._rescue_chunk(pty_fd, target, output_list)

    def _rescue_chunk(self, pty_fd: int, target, output_list) -> bool:
        lock = self._fd_lock(pty_fd)
        if lock.locked():
            # a reader stalled on the terminal must not block the caller's check for a signal
            time.sleep(0.005)
            return True
        with lock:
            # select inside the lock: with it held, a ready fd is
            # guaranteed to still have the selected chunk on read
            select_works, ready = self._try_select_read(pty_fd, 0.02)
            if not select_works or not ready:
                return False
            try:
                data = os.read(pty_fd, _READ_CHUNK)
            except OSError:
                return False
            return self._handle_data(data, target, output_list)

    def attach(self, proc: subprocess.Popen):
        threads = []

        # Handle PTY stdout (for color-preserving output on Unix)
        if self._pty_fd is not None:
            stdout_list = []
            t = threading.Thread(
                target=self._read_pty, args=(self._pty_fd, sys.stdout, stdout_list, proc)
            )
            t.daemon = True
            t.start()
            threads.append((t, stdout_list, "stdout"))

        # Handle regular stdout
        elif proc.stdout and hasattr(proc.stdout, "readline"):
            stdout_list = []
            t = threading.Thread(
                target=self._read_stream, args=(proc.stdout, sys.stdout, stdout_list)
            )
            t.daemon = True
            t.start()
            threads.append((t, stdout_list, "stdout"))

        # Handle PTY stderr (for color-preserving stderr on Unix)
        if self._stderr_pty_fd is not None:
            stderr_list = []
            t = threading.Thread(
                target=self._read_pty, args=(self._stderr_pty_fd, sys.stderr, stderr_list, proc)
            )
            t.daemon = True
            t.start()
            threads.append((t, stderr_list, "stderr"))

        # Handle stderr (regular pipe) - use separate if, not elif
        if proc.stderr and hasattr(proc.stderr, "readline"):
            stderr_list = []
            t = threading.Thread(
                target=self._read_stream, args=(proc.stderr, sys.stderr, stderr_list)
            )
            t.daemon = True
            t.start()
            threads.append((t, stderr_list, "stderr"))

        return threads

    def finalize(self, threads, timeout: float | None = None):
        for t, data_list, name in threads:
            t.join(timeout)
            if name == "stdout":
                self._stdout_data = b"".join(tuple(data_list))
            else:
                self._stderr_data = b"".join(tuple(data_list))
        if timeout is not None:
            # a reader that a helper keeps alive must not print after the run
            self._stream = False
        # bake's next line must start at column 0, or GitHub Actions misses a ::error:: on it
        for target in tuple(self._open_lines):
            if not (self._capture and target is sys.stdout and _is_data(target)):
                self._put(target, b"\n")
        self._open_lines.clear()

    @property
    def stdout(self) -> bytes:
        return self._stdout_data

    @property
    def stderr(self) -> bytes:
        return self._stderr_data
