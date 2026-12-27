import contextlib
import errno
import io
import os
import select
import subprocess
import sys
import threading
from importlib import import_module
from typing import Any
from unittest.mock import Mock, patch

import pytest

from bake.ui.run.splitter import OutputSplitter
from bake.utils._sigterm import InterruptOnce


def test_init_defaults():
    splitter = OutputSplitter()
    assert splitter._stream is True
    assert splitter._capture is True


def test_init_custom_values():
    splitter = OutputSplitter(stream=False, capture=False)
    assert splitter._stream is False
    assert splitter._capture is False


def test_stdout_property():
    splitter = OutputSplitter()
    splitter._stdout_data = b"test output"
    assert splitter.stdout == b"test output"


def test_stderr_property():
    splitter = OutputSplitter()
    splitter._stderr_data = b"error output"
    assert splitter.stderr == b"error output"


def test_attach_returns_threads_list():
    mock_proc = Mock()
    mock_proc.stdout = Mock()
    mock_proc.stderr = None

    splitter = OutputSplitter(stream=False, capture=True)

    with patch("threading.Thread") as mock_thread_class:
        mock_thread = Mock()
        mock_thread_class.return_value = mock_thread

        threads = splitter.attach(mock_proc)

        assert len(threads) == 1
        _, _, name = threads[0]
        assert name == "stdout"
        assert mock_thread.start.called


def test_finalize_sets_stdout_and_stderr():
    splitter = OutputSplitter()

    mock_thread = Mock()
    mock_stdout_list = [b"line1", b"line2"]
    mock_stderr_list = [b"error1"]

    threads = [
        (mock_thread, mock_stdout_list, "stdout"),
        (mock_thread, mock_stderr_list, "stderr"),
    ]

    splitter.finalize(threads)

    assert splitter.stdout == b"line1line2"
    assert splitter.stderr == b"error1"


def test_capture_false_returns_empty_bytes():
    splitter = OutputSplitter(capture=False)
    assert splitter.stdout == b""
    assert splitter.stderr == b""


def test_read_stream_captures_output():
    proc = subprocess.Popen(["echo", "test"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    splitter = OutputSplitter(stream=False, capture=True)
    output_list = []
    splitter._read_stream(proc.stdout, Mock(), output_list)
    assert b"test" in b"".join(output_list)


def test_attach_with_stderr():
    proc = subprocess.Popen(
        ["python", "-c", "import sys; sys.stderr.write('error')"],
        stderr=subprocess.PIPE,
    )
    splitter = OutputSplitter(stream=False, capture=True)
    threads = splitter.attach(proc)
    proc.wait()
    splitter.finalize(threads)

    assert len(threads) == 1
    _, _, name = threads[0]
    assert name == "stderr"
    assert b"error" in splitter.stderr


class TestReadPtyData:
    def test_read_pty_data_returns_false_on_empty_data(self):
        splitter = OutputSplitter(stream=False, capture=True)
        # Empty data should return False (EOF)
        result = splitter._read_pty_data(0, Mock(), [])
        assert result is False

    def test_read_pty_data_returns_false_on_os_error(self):
        splitter = OutputSplitter(stream=False, capture=True)
        # OSError during read should return False
        with patch("os.read", side_effect=OSError("Bad file descriptor")):
            result = splitter._read_pty_data(0, Mock(), [])
            assert result is False


class TestDrainPty:
    def test_drain_pty_handles_empty_data(self):
        splitter = OutputSplitter(stream=False, capture=True)
        output_list = []
        # Simulate os.read returning empty data (EOF)
        with patch("os.read", return_value=b""):
            splitter._drain_pty(0, Mock(), output_list)
            # Should handle gracefully and not crash
            assert output_list == []

    def test_drain_pty_captures_remaining_data(self):
        splitter = OutputSplitter(stream=False, capture=True)
        output_list = []
        # First call has data, second returns empty (EOF)
        with patch("os.read", side_effect=[b"remaining", b""]):
            splitter._drain_pty(0, Mock(), output_list)
            assert output_list == [b"remaining"]

    def test_drain_pty_handles_os_error(self):
        splitter = OutputSplitter(stream=False, capture=True)
        output_list = []
        # OSError should be caught and ignored
        with patch("os.read", side_effect=OSError("Bad file descriptor")):
            splitter._drain_pty(0, Mock(), output_list)
            # Should handle gracefully
            assert output_list == []

    def test_drain_pty_handles_select_timeout(self):
        """Test drain PTY when select.select() times out (covers consecutive_timeouts += 1)."""
        splitter = OutputSplitter(stream=False, capture=True)
        output_list = []

        # Mock select to timeout (return empty ready list) twice, then have data
        # This tests the line: if select_works: consecutive_timeouts += 1
        select_call_count = [0]

        def mock_select(rlist, _wlist, _xlist, _timeout):
            select_call_count[0] += 1
            # First two calls: timeout (no data ready)
            if select_call_count[0] <= 2:
                return ([], [], [])  # Timeout - covers consecutive_timeouts += 1
            # Third call: data ready
            return (rlist, [], [])

        # Mock os.read to return data then EOF
        read_call_count = [0]

        def mock_read(_fd, _size):
            read_call_count[0] += 1
            if read_call_count[0] == 1:
                return b"data"  # First read gets data
            return b""  # Subsequent reads get EOF

        with (
            patch("select.select", side_effect=mock_select),
            patch("os.read", side_effect=mock_read),
        ):
            splitter._drain_pty(0, Mock(), output_list)

        # Should have captured the data after select timeout retries
        assert output_list == [b"data"]


class TestReadPty:
    @pytest.mark.skipif(os.name != "posix", reason="PTY only on Unix")
    def test_read_pty_drains_on_process_exit(self):
        import pty

        master_fd, slave_fd = pty.openpty()
        splitter = OutputSplitter(stream=False, capture=True)
        output_list = []

        # Mock process that has exited
        mock_proc = Mock()
        mock_proc.poll.return_value = 1  # Process has exited
        # darwin: reader guard uses the sysctl exit check instead of poll()

        # Mock _drain_pty to track if it was called
        with (
            patch.object(splitter, "_drain_pty") as mock_drain,
            patch("os.close"),
            patch("select.select", return_value=([], [], [])),
            patch.object(
                import_module("bake.ui.run.splitter"), "_process_is_exiting", return_value=True
            ),
        ):
            splitter._read_pty(master_fd, Mock(), output_list, mock_proc)
            # _drain_pty should be called when process exits
            mock_drain.assert_called_once()

        os.close(slave_fd)

    @pytest.mark.skipif(os.name != "posix", reason="PTY only on Unix")
    def test_read_pty_reads_and_handles_data(self):
        import pty

        master_fd, slave_fd = pty.openpty()
        splitter = OutputSplitter(stream=False, capture=True)
        output_list = []

        # Mock process that hasn't exited
        mock_proc = Mock()
        mock_proc.poll.return_value = None  # Process still running

        # Mock select to indicate data is ready, then os.read to return data, then empty
        with (
            patch("select.select", return_value=([master_fd], [], [])),
            patch("os.read", side_effect=[b"data", b""]),
            patch("os.close"),
        ):
            # First call reads data, second returns empty (EOF)
            result = splitter._read_pty_data(master_fd, Mock(), output_list)
            assert result is True
            result = splitter._read_pty_data(master_fd, Mock(), output_list)
            assert result is False
            assert output_list == [b"data"]

        os.close(slave_fd)

    @pytest.mark.skipif(os.name != "posix", reason="PTY only on Unix")
    def test_read_pty_handles_eio_after_select_ready(self):
        """Reproduces CI error: BlockingIOError -> select ready -> os.read EIO (PTY closed).

        When a process exits in CI, the PTY slave closes immediately.
        1. os.read() raises BlockingIOError (no data yet)
        2. select.select() returns ready (PTY closed, FD readable due to EOF)
        3. os.read() raises OSError EIO [Errno 5] (PTY slave closed)

        This should be handled gracefully, not raise an uncaught exception.
        """
        import errno
        import fcntl
        import pty

        master_fd, slave_fd = pty.openpty()
        splitter = OutputSplitter(stream=False, capture=True)
        output_list = []

        mock_proc = Mock()
        mock_proc.poll.return_value = None  # Process still running

        # Simulate the exact error sequence from CI
        eio_error = OSError("[Errno 5] Input/output error")
        eio_error.errno = errno.EIO

        call_count = [0]

        def mock_os_read(_fd, _size):
            call_count[0] += 1
            if call_count[0] == 1:
                # First read: BlockingIOError (no data available yet)
                raise BlockingIOError("[Errno 11] Resource temporarily unavailable")
            elif call_count[0] == 2:
                # Second read after select returns ready: EIO (PTY slave closed)
                raise eio_error
            return b""

        # Track fcntl calls to ensure we're mocking correctly
        fcntl_flags = 0

        def mock_fcntl(_fd, cmd, *args):
            nonlocal fcntl_flags
            if cmd == fcntl.F_GETFL:
                return fcntl_flags
            elif cmd == fcntl.F_SETFL:
                if args:
                    fcntl_flags = args[0]
                return 0
            return 0

        with (
            patch("fcntl.fcntl", side_effect=mock_fcntl),
            patch("os.read", side_effect=mock_os_read),
            patch("select.select", return_value=([master_fd], [], [])),
            patch("os.close"),
        ):
            # Should NOT raise - should handle EIO gracefully as EOF
            splitter._read_pty(master_fd, Mock(), output_list, mock_proc)

        # Should complete without crashing
        assert call_count[0] >= 1

        os.close(slave_fd)

    @pytest.mark.skipif(os.name != "posix", reason="PTY only on Unix")
    def test_read_pty_integration_with_real_pty_and_fast_exit(self):
        """Integration test with REAL PTY and subprocess to verify the fix works.

        This creates a real PTY, spawns a fast-exiting process, and verifies
        that EIO errors are handled gracefully (like in CI).
        """
        import pty
        import subprocess

        # Create a real PTY pair
        master_fd, slave_fd = pty.openpty()

        # Spawn a process that exits immediately (no output)
        proc = subprocess.Popen(
            ["true"],  # exits immediately with exit code 0
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
        )
        os.close(slave_fd)  # Close slave in parent

        # Use the real OutputSplitter with real PTY
        splitter = OutputSplitter(stream=False, capture=True)

        # Attach the splitter (uses real threads)
        threads = splitter.attach(proc)

        # This should NOT raise uncaught EIO exceptions
        # The threads should handle EIO gracefully
        try:
            splitter.finalize(threads)
        except OSError as e:
            # If EIO escapes, the test fails
            if e.errno == 5:  # EIO
                pytest.fail(f"EIO error escaped from PTY reader: {e}")
            raise

        # Verify process completed
        proc.wait()
        os.close(master_fd)


@pytest.mark.skipif(sys.platform == "win32", reason="PTY fds are POSIX-only")
def test_rescue_pending_never_reorders_capture(monkeypatch: pytest.MonkeyPatch) -> None:
    """rescue_pending drains the same master fd as the reader thread. If a
    chunk read by one consumer is appended after the other consumer's chunk
    out of kernel order, capture is corrupted (CI x79: JSON doc tail arrived
    before its head). read+handle must be atomic per fd."""
    import pty
    import threading
    import time as time_mod

    splitter_mod = import_module("bake.ui.run.splitter")
    monkeypatch.setattr(splitter_mod, "_reader_should_drain", lambda _proc: False)

    orig_handle = OutputSplitter._handle_data
    reader_read_a = threading.Event()

    def slow_handle(self, data, target, output_list):
        if data.startswith(b"AAAA"):
            reader_read_a.set()
            time_mod.sleep(0.2)  # reader stalls between read and append
        return orig_handle(self, data, target, output_list)

    monkeypatch.setattr(OutputSplitter, "_handle_data", slow_handle)

    master, slave = pty.openpty()
    reader = None
    try:
        os.write(slave, b"AAAA")
        out_list: list[bytes] = []
        splitter = OutputSplitter(stream=False, capture=True)
        proc = Mock()
        reader = threading.Thread(
            target=splitter._read_pty,
            args=(master, Mock(), out_list, proc),
            daemon=True,
        )
        reader.start()

        assert reader_read_a.wait(2.0), "reader never consumed first chunk"
        os.write(slave, b"BBBB")

        rescue_thread = threading.Thread(target=lambda: None, daemon=True)
        splitter.rescue_pending([master], [(rescue_thread, out_list, "stdout")], InterruptOnce())

        assert b"".join(out_list) == b"AAAABBBB"
    finally:
        with contextlib.suppress(OSError):
            os.close(slave)  # EIO unblocks the reader loop
        if reader is not None:
            reader.join(1.0)
        with contextlib.suppress(OSError):
            os.close(master)


class TestProcessIsExiting:
    """_process_is_exiting parses kinfo_proc via sysctl; the real sysctl call
    only happens on darwin, so tests fake _libc to run on every platform."""

    @staticmethod
    def _fake_libc(monkeypatch: pytest.MonkeyPatch, kinfo_buf: bytes | None, ret: int) -> Mock:
        """Fake libc whose sysctl either returns ret or writes kinfo_buf."""
        import ctypes

        splitter_mod = import_module("bake.ui.run.splitter")

        def fake_sysctl(_mib: Any, _namelen: Any, out: Any, size_ref: Any, *_a: Any) -> int:
            if ret != 0:
                return ret
            if kinfo_buf is None:
                # success but nothing written: size 0 == pid gone
                ctypes.cast(size_ref, ctypes.POINTER(ctypes.c_size_t)).contents.value = 0
                return 0
            out.raw = kinfo_buf.ljust(1024, b"\x00")
            ctypes.cast(size_ref, ctypes.POINTER(ctypes.c_size_t)).contents.value = 1024
            return 0

        libc = Mock()
        libc.sysctl = Mock(side_effect=fake_sysctl)
        monkeypatch.setattr(splitter_mod, "_libc", libc)
        return libc

    def test_true_when_sysctl_errors_with_esrch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        splitter_mod = import_module("bake.ui.run.splitter")
        libc = self._fake_libc(monkeypatch, None, ret=-1)
        monkeypatch.setattr("ctypes.get_errno", Mock(return_value=errno.ESRCH))

        assert splitter_mod._process_is_exiting(999999) is True
        libc.sysctl.assert_called_once()

    def test_raises_on_unexpected_errno(self, monkeypatch: pytest.MonkeyPatch) -> None:
        splitter_mod = import_module("bake.ui.run.splitter")
        self._fake_libc(monkeypatch, None, ret=-1)
        monkeypatch.setattr("ctypes.get_errno", Mock(return_value=errno.EPERM))

        with pytest.raises(OSError, match="Operation not permitted"):
            splitter_mod._process_is_exiting(999999)

    def test_true_when_zero_size_pid_gone(self, monkeypatch: pytest.MonkeyPatch) -> None:
        splitter_mod = import_module("bake.ui.run.splitter")
        # sysctl succeeds but writes nothing: size stays 0 => pid gone
        self._fake_libc(monkeypatch, None, ret=0)

        assert splitter_mod._process_is_exiting(999999) is True

    @pytest.mark.parametrize(
        ("p_stat", "p_flag", "expected"),
        [
            (5, 0, True),  # SZOMB: zombie
            (1, 0x2000, True),  # P_WEXIT: working on exiting
            (1, 0, False),  # alive and not exiting
            (2, 0x2001, True),  # P_WEXIT plus unrelated flag bits
        ],
    )
    def test_parses_kinfo_proc_fields(
        self, monkeypatch: pytest.MonkeyPatch, p_stat: int, p_flag: int, expected: bool
    ) -> None:
        splitter_mod = import_module("bake.ui.run.splitter")
        # extern_proc layout: p_flag int @32, p_stat char @36, p_pid int @40
        buf = bytearray(1024)
        buf[32:36] = int(p_flag).to_bytes(4, "little")
        buf[36] = p_stat
        buf[40:44] = (999999).to_bytes(4, "little")
        self._fake_libc(monkeypatch, bytes(buf), ret=0)

        assert splitter_mod._process_is_exiting(999999) is expected


def test_reader_should_drain_uses_poll_off_darwin(monkeypatch: pytest.MonkeyPatch) -> None:
    """Off darwin, reap never discards PTY data, so poll() is safe to use."""
    splitter_mod = import_module("bake.ui.run.splitter")
    monkeypatch.setattr(sys, "platform", "linux")
    proc = Mock()
    proc.poll.return_value = 0

    assert splitter_mod._reader_should_drain(proc) is True
    proc.poll.assert_called_once()


def test_reader_should_drain_uses_sysctl_on_darwin(monkeypatch: pytest.MonkeyPatch) -> None:
    """On darwin, poll() itself is a wait syscall that can discard PTY data,
    so the reader consults _process_is_exiting instead."""
    splitter_mod = import_module("bake.ui.run.splitter")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(splitter_mod, "_process_is_exiting", lambda _pid: True)
    proc = Mock()

    assert splitter_mod._reader_should_drain(proc) is True
    proc.poll.assert_not_called()


@pytest.mark.skipif(os.name != "posix", reason="fcntl is POSIX-only")
def test_blocking_pty_read_survives_stolen_ready_chunk(monkeypatch: pytest.MonkeyPatch) -> None:
    """select reported ready, but the rescue drain consumed the chunk before
    the reader's read ran: EAGAIN must keep the reader looping, not kill it."""
    splitter_mod = import_module("bake.ui.run.splitter")
    monkeypatch.setattr(splitter_mod.select, "select", lambda *_a: ([1], [], []))
    monkeypatch.setattr(
        splitter_mod.OutputSplitter, "_read_pty_eio_safe", Mock(side_effect=BlockingIOError)
    )

    splitter = OutputSplitter(stream=False, capture=True)

    assert splitter._blocking_pty_read(1, Mock(), []) is True


def test_read_and_handle_returns_false_on_oserror(monkeypatch: pytest.MonkeyPatch) -> None:
    splitter_mod = import_module("bake.ui.run.splitter")
    monkeypatch.setattr(splitter_mod.os, "read", Mock(side_effect=OSError(errno.EBADF, "bad fd")))

    splitter = OutputSplitter(stream=False, capture=True)

    assert splitter._read_and_handle(1, Mock(), []) is False


class TestRescuePendingBreaks:
    def test_read_oserror_stops_drain(self, monkeypatch: pytest.MonkeyPatch) -> None:
        splitter_mod = import_module("bake.ui.run.splitter")
        monkeypatch.setattr(splitter_mod.os, "read", Mock(side_effect=OSError(errno.EIO, "eio")))

        splitter = OutputSplitter(stream=False, capture=True)
        out_list: list[bytes] = []
        rescue_thread = threading.Thread(target=lambda: None, daemon=True)
        splitter.rescue_pending([1], [(rescue_thread, out_list, "stdout")], InterruptOnce())

        assert out_list == []

    def test_empty_read_stops_drain(self, monkeypatch: pytest.MonkeyPatch) -> None:
        splitter_mod = import_module("bake.ui.run.splitter")
        monkeypatch.setattr(splitter_mod.os, "read", Mock(return_value=b""))

        splitter = OutputSplitter(stream=False, capture=True)
        out_list: list[bytes] = []
        rescue_thread = threading.Thread(target=lambda: None, daemon=True)
        splitter.rescue_pending([1], [(rescue_thread, out_list, "stdout")], InterruptOnce())

        assert out_list == []


@pytest.mark.parametrize("events_before_signal", range(1, 13))
def test_a_signal_in_the_rescue_leaves_the_lock_free(
    events_before_signal: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    splitter = OutputSplitter(stream=False)
    lock = threading.Lock()
    monkeypatch.setattr(splitter, "_fd_lock", lambda _fd: lock)
    monkeypatch.setattr(splitter, "_try_select_read", lambda _fd, _timeout: (True, True))
    monkeypatch.setattr(splitter, "_handle_data", lambda *_: True)
    events_left = events_before_signal

    # Python runs a signal handler between two steps, so raise at each step that holds the lock
    def interrupt(_frame: object, _event: str, arg: object) -> None:
        nonlocal events_left
        # some versions report the two halves of a `with` as steps, which only Python can protect
        if getattr(arg, "__name__", "") not in {"__enter__", "__exit__"}:
            events_left -= lock.locked()
        if events_left == 0:
            raise KeyboardInterrupt

    with open(os.devnull, "rb") as pipe, pytest.raises(KeyboardInterrupt):
        sys.setprofile(interrupt)
        try:
            splitter.rescue_pending([pipe.fileno()], [(None, [], "stdout")], InterruptOnce())
        finally:
            sys.setprofile(None)

    assert not lock.locked()


def test_read_and_handle_appends_read_data(monkeypatch: pytest.MonkeyPatch) -> None:
    splitter_mod = import_module("bake.ui.run.splitter")
    monkeypatch.setattr(splitter_mod.os, "read", Mock(return_value=b"chunk"))

    splitter = OutputSplitter(stream=False, capture=True)
    out_list: list[bytes] = []

    assert splitter._read_and_handle(1, Mock(), out_list) is True
    assert out_list == [b"chunk"]


def test_read_and_handle_returns_true_on_eagain(monkeypatch: pytest.MonkeyPatch) -> None:
    """EAGAIN on a direct read means no data yet, not EOF: keep looping."""
    splitter_mod = import_module("bake.ui.run.splitter")
    monkeypatch.setattr(splitter_mod.os, "read", Mock(side_effect=BlockingIOError))

    splitter = OutputSplitter(stream=False, capture=True)

    assert splitter._read_and_handle(1, Mock(), []) is True


# os.openpty does not exist on Windows; the pty splitter path is POSIX-only
@pytest.mark.skipif(sys.platform == "win32", reason="os.openpty is POSIX-only")
def test_blocking_pty_read_selects_inside_fd_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    """select outside the fd lock let rescue_pending steal the ready
    chunk and the read then blocked forever (CI deadlock)."""
    splitter_mod = import_module("bake.ui.run.splitter")
    splitter = OutputSplitter(stream=False, capture=True)
    master_fd, slave_fd = os.openpty()
    try:
        os.write(slave_fd, b"x")

        lock_state_at_select = []
        real_select = select.select

        def spy_select(*args):
            lock_state_at_select.append(splitter._fd_lock(master_fd).locked())
            return real_select(*args)

        monkeypatch.setattr(splitter_mod.select, "select", spy_select)
        assert splitter._blocking_pty_read(master_fd, Mock(), []) is True

        assert lock_state_at_select == [True]
    finally:
        os.close(master_fd)
        os.close(slave_fd)


class _Recorder:
    def __init__(self, events: list[Any]) -> None:
        self.buffer = self
        self._events = events

    def write(self, data: bytes) -> None:
        self._events.append(data)

    def flush(self) -> None:
        pass


class TestOnFirstOutput:
    def test_fires_once_before_the_first_chunk_is_written(self) -> None:
        events: list[Any] = []
        splitter = OutputSplitter(capture=False, on_first_output=lambda: events.append("first"))
        target = _Recorder(events)

        splitter._handle_data(b"a", target, [])
        splitter._handle_data(b"b", target, [])

        assert events == ["first", b"a", b"b"]

    def test_fires_before_the_first_piped_line(self) -> None:
        events: list[Any] = []
        splitter = OutputSplitter(capture=False, on_first_output=lambda: events.append("first"))

        splitter._read_stream(io.BytesIO(b"one\ntwo\n"), _Recorder(events), [])

        assert events == ["first", b"one\n", b"two\n"]

    def test_does_not_fire_when_not_streaming(self) -> None:
        events: list[Any] = []
        splitter = OutputSplitter(stream=False, on_first_output=lambda: events.append("first"))

        splitter._handle_data(b"a", _Recorder(events), [])

        assert events == []

    def test_a_failing_hook_is_not_called_again(self) -> None:
        calls: list[None] = []

        def _boom() -> None:
            calls.append(None)
            raise RuntimeError("boom")

        splitter = OutputSplitter(capture=False, on_first_output=_boom)
        with pytest.raises(RuntimeError):
            splitter._handle_data(b"a", _Recorder([]), [])
        splitter._handle_data(b"b", _Recorder([]), [])

        assert len(calls) == 1
