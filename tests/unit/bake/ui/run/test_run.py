import contextlib
import fcntl
import importlib
import inspect
import io
import logging
import os
import pty
import re
import select
import shlex
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar, get_args
from unittest import mock

import pytest
import typer
from loguru import logger
from rich.console import Console

from bake.ui import run
from bake.ui.logger import (
    capsys_to_logs,
    capsys_to_logs_pretty,
    capture_to_logs,
    capture_to_logs_pretty,
    setup_logging,
)
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import main
from bake.ui.run.main import RunKwargs, RunScriptKwargs, RunUvKwargs
from bake.ui.run.step import step as run_step
from bake.utils._sigterm import InterruptOnce, SigtermInterrupt, sigterm_interrupts
from tests.utils.interrupt import signal_bake_while_it_runs, sigterm_bake_while_it_runs, wait_until
from tests.utils.misc import flaky_on_macos_ci


def test_run_simple_command(capfd: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    result = run(["echo", "hello"], capture_output=True)

    assert result.returncode == 0
    assert result.stdout == "hello\n"
    assert result.stderr == ""

    logs = capsys_to_logs(capfd)
    assert any("[run] echo hello" in log["message"] for log in logs)
    assert any("[done] echo hello" in log["message"] for log in logs)


def test_pty_capture_survives_reader_starvation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """macOS discards unread PTY master data shortly after the last slave fd
    closes. Under CPU contention the reader thread may not run until after
    that window, so capture must not depend on the reader winning the race."""
    orig_read_pty = main.OutputSplitter._read_pty

    def starved_read_pty(self, *args: Any, **kwargs: Any) -> None:
        time.sleep(1.0)  # simulate the reader being scheduled late (CI load)
        return orig_read_pty(self, *args, **kwargs)

    monkeypatch.setattr(main.OutputSplitter, "_read_pty", starved_read_pty)

    result = run([sys.executable, "-c", "print('STARVE-MARKER')"], capture_output=True, echo=False)

    assert result.returncode == 0
    assert "STARVE-MARKER" in (result.stdout or "")


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS PTY wait-syscall data loss only")
def test_pty_reader_never_polls_the_child(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any wait syscall (poll/waitpid/waitid) that observes the PTY child
    reapable makes macOS discard unread master data. The reader loop must
    check process state without a wait syscall on darwin."""

    def boom(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("reader path called proc.poll() on darwin")

    monkeypatch.setattr(subprocess.Popen, "poll", boom)

    result = run([sys.executable, "-c", "print('NOPOLL-MARKER')"], capture_output=True, echo=False)

    assert result.returncode == 0
    assert "NOPOLL-MARKER" in (result.stdout or "")


def test_run_with_elapsed_time_in_logs(capfd: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    run(["echo", "test"])

    logs = capsys_to_logs(capfd)
    done_log = next(log for log in logs if "[done]" in log["message"])
    assert "elapsed_seconds" in done_log
    assert done_log["elapsed_seconds"] >= 0


class TestWaitNoReap:
    """_wait_no_reap's darwin branches poll process state via sysctl instead
    of reaping; faking _process_is_exiting lets every platform cover them."""

    def test_non_darwin_polls_until_the_child_is_reaped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(main.sys, "platform", "linux")
        monkeypatch.setattr(main.time, "sleep", mock.Mock())
        proc = mock.Mock()
        proc.poll.side_effect = [None, None, 0]

        main._wait_no_reap(proc, timeout=5.0, once=InterruptOnce())

        assert proc.poll.call_count == 3

    def test_darwin_no_timeout_polls_until_exiting(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(main.sys, "platform", "darwin")
        is_exiting = mock.Mock(side_effect=[False, False, True])
        monkeypatch.setattr(main, "_process_is_exiting", is_exiting)
        monkeypatch.setattr(main.time, "sleep", mock.Mock())
        proc = mock.Mock()

        main._wait_no_reap(proc, timeout=None, once=InterruptOnce())

        proc.wait.assert_not_called()
        assert is_exiting.call_count == 3

    def test_darwin_timeout_raises_when_child_lingers(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(main.sys, "platform", "darwin")
        monkeypatch.setattr(main, "_process_is_exiting", mock.Mock(return_value=False))
        proc = mock.Mock()
        proc.args = ["sleep"]

        with pytest.raises(subprocess.TimeoutExpired):
            main._wait_no_reap(proc, timeout=0.0, once=InterruptOnce())


def test_run_capture_false_returns_none_stdout_stderr() -> None:
    result = run(["echo", "hello"], capture_output=False)

    assert result.returncode == 0
    assert result.stdout is None
    assert result.stderr is None


def test_run_capture_omitted_returns_none_stdout_stderr() -> None:
    result = run(["echo", "hello"])

    assert result.returncode == 0
    assert result.stdout is None
    assert result.stderr is None


@pytest.mark.skipif(sys.platform == "win32", reason="PTY fds are POSIX-only")
def test_run_failed_spawn_does_not_leak_pty_fds() -> None:
    def fd_count() -> int:
        return len(os.listdir("/dev/fd"))

    before = fd_count()
    for _ in range(3):
        with contextlib.suppress(FileNotFoundError):
            run(["bake-nonexistent-cmd-xyz"], capture_output=True, echo=False)

    assert fd_count() == before


_WINSIZE_CHILD = r"""
import fcntl, struct, sys, termios

ws = fcntl.ioctl(1, termios.TIOCGWINSZ, b"\x00" * 8)
rows, cols = struct.unpack("HHHH", ws)[:2]
print(f"{cols}x{rows}")
"""


class TestPtyWinsize:
    pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="PTY winsize is POSIX-only")

    def test_pty_gets_parent_terminal_size(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # struct winsize is (ws_row, ws_col, ...): 100 cols, 30 rows
        parent_ws = struct.pack("HHHH", 30, 100, 0, 0)
        real_ioctl = fcntl.ioctl

        def fake_ioctl(fd: int, request: int, buf: Any = None) -> Any:
            if request == termios.TIOCGWINSZ:
                return parent_ws
            if buf is None:
                return real_ioctl(fd, request)
            return real_ioctl(fd, request, buf)

        monkeypatch.setattr(fcntl, "ioctl", fake_ioctl)

        result = run([sys.executable, "-c", _WINSIZE_CHILD], capture_output=True, echo=False)

        assert "100x30" in result.stdout

    def test_pty_falls_back_to_env_when_parent_not_a_tty(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real_ioctl = fcntl.ioctl

        def fake_ioctl(fd: int, request: int, buf: Any = None) -> Any:
            if request == termios.TIOCGWINSZ:
                raise OSError("not a tty")
            if buf is None:
                return real_ioctl(fd, request)
            return real_ioctl(fd, request, buf)

        monkeypatch.setattr(fcntl, "ioctl", fake_ioctl)
        monkeypatch.setenv("COLUMNS", "123")
        monkeypatch.setenv("LINES", "45")

        result = run([sys.executable, "-c", _WINSIZE_CHILD], capture_output=True, echo=False)

        assert "123x45" in result.stdout


_CTTY_CHILD = r"""
import os

try:
    fg = os.tcgetpgrp(1)
    print(f"fg == own pgrp: {fg == os.getpgrp()}")
except OSError as e:
    print(f"no controlling terminal: {e}")
"""


class TestPtyNoCtty:
    pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="PTY path is POSIX-only")

    def test_pty_child_gets_no_controlling_terminal(self) -> None:
        # No ctty by design: kernel hangs up the whole PTY at session-leader exit
        result = run([sys.executable, "-c", _CTTY_CHILD], capture_output=True, echo=False)

        assert "no controlling terminal" in result.stdout

    # a resize that lands before run() installs its forwarder is lost on a slow runner
    @flaky_on_macos_ci()
    def test_resize_mid_run_delivers_sigwinch_to_child(self, tmp_path: Path) -> None:
        request = {"darwin": 0x20007461, "linux": 0x540E}.get(sys.platform)
        if request is None:
            pytest.skip(f"no TIOCSCTTY constant for {sys.platform}")
        outer = tmp_path / "outer.py"
        outer.write_text(
            "import sys\n"
            "\n"
            "from bake.ui import run\n"
            "\n"
            'CHILD = r"""\n'
            "import signal, time\n"
            "\n"
            "winch = 0\n"
            "\n"
            "def on_winch(signum, frame):\n"
            "    global winch\n"
            "    winch += 1\n"
            "\n"
            "signal.signal(signal.SIGWINCH, on_winch)\n"
            'print("child-ready", flush=True)\n'
            "for _ in range(30):  # ~3s window for the harness to resize\n"
            "    time.sleep(0.1)\n"
            'print(f"signals: {winch}", flush=True)\n'
            '"""\n'
            "\n"
            "result = run([sys.executable, '-c', CHILD], capture_output=True, echo=False)\n"
            "sys.stdout.write(result.stdout)\n"
        )

        mfd, sfd = pty.openpty()

        def set_size(cols: int, rows: int) -> None:
            winsize = struct.pack("HHHH", rows, cols, 0, 0)
            fcntl.ioctl(mfd, termios.TIOCSWINSZ, winsize)

        set_size(80, 24)

        def make_session_leader_with_ctty() -> None:
            os.setsid()
            fcntl.ioctl(sfd, request, 0)

        proc = subprocess.Popen(
            [sys.executable, str(outer)],
            stdin=sfd,
            stdout=sfd,
            stderr=sfd,
            preexec_fn=make_session_leader_with_ctty,
        )
        os.close(sfd)

        # Resize only after the child reports readiness - a fixed sleep races Popen
        deadline = time.time() + 15
        out = b""
        resized = False
        while time.time() < deadline:
            readable, _, _ = select.select([mfd], [], [], 0.5)
            if readable:
                try:
                    data = os.read(mfd, 4096)
                except OSError:
                    break
                if not data:
                    break
                out += data
            if not resized and b"child-ready" in out:
                set_size(120, 30)  # resize mid-run, like a terminal emulator would
                resized = True
                continue
            if not readable and proc.poll() is not None:
                break
        proc.wait(timeout=5)
        text = out.decode(errors="replace")

        match = re.search(r"signals: (\d+)", text)
        assert match is not None, f"no signal report in outer output: {text!r}"
        assert int(match.group(1)) > 0


_COLUMNS_CHILD = "import os; print(os.environ.get('COLUMNS', '<unset>'))"


def _winch_counter_child(count_file: Path) -> str:
    return (
        "import signal, time\n"
        "winch = 0\n"
        "def on_winch(signum, frame):\n"
        "    global winch\n"
        "    winch += 1\n"
        "signal.signal(signal.SIGWINCH, on_winch)\n"
        "time.sleep(1.5)\n"
        f"open({str(count_file)!r}, 'w').write(str(winch))\n"
    )


def _send_sigwinch_blast(delay: float = 0.5, count: int = 3) -> None:
    time.sleep(delay)
    for _ in range(count):
        os.kill(os.getpid(), signal.SIGWINCH)
        time.sleep(0.1)


class TestPipeResizeForwarding:
    """Stream-only pipe path: children inherit the tty, so resizes must reach them."""

    pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="SIGWINCH is POSIX-only")

    def test_stream_only_child_receives_sigwinch(self, tmp_path: Path) -> None:
        count_file = tmp_path / "winch_count"

        sender = threading.Thread(target=_send_sigwinch_blast)
        sender.start()
        try:
            run(
                [sys.executable, "-c", _winch_counter_child(count_file)],
                stream=True,
                capture_output=False,
                check=False,
                echo=False,
            )
        finally:
            sender.join()

        assert count_file.read_text().strip() != "0"

    def test_capture_child_receives_sigwinch_via_pty_forwarder(self, tmp_path: Path) -> None:
        count_file = tmp_path / "winch_count"

        sender = threading.Thread(target=_send_sigwinch_blast)
        sender.start()
        try:
            with mock.patch.object(main, "_get_parent_terminal_size", return_value=(120, 30)):
                run(
                    [sys.executable, "-c", _winch_counter_child(count_file)],
                    capture_output=True,
                    echo=False,
                )
        finally:
            sender.join()

        assert count_file.read_text().strip() != "0"

    def test_pipe_forwarder_tolerates_eperm_after_child_exit(self) -> None:
        # macOS killpg can raise EPERM (not ESRCH) once the child pgrp is reaped
        proc = subprocess.Popen(["true"])
        proc.wait()
        eperm = PermissionError(1, "Operation not permitted")
        with (
            mock.patch.object(os, "killpg", side_effect=eperm),
            main._pipe_sigwinch_forwarder(proc),
        ):
            os.kill(os.getpid(), signal.SIGWINCH)
            time.sleep(0.05)

    def test_pty_forwarder_tolerates_eperm_after_child_exit(self) -> None:
        proc = subprocess.Popen(["true"])
        proc.wait()
        eperm = PermissionError(1, "Operation not permitted")
        with (
            mock.patch.object(main, "_get_parent_terminal_size", return_value=None),
            mock.patch.object(os, "killpg", side_effect=eperm),
            main._sigwinch_forwarder((0,), proc),
        ):
            os.kill(os.getpid(), signal.SIGWINCH)
            time.sleep(0.05)

    def test_forwarder_skipped_off_main_thread(self) -> None:
        done = threading.Event()

        def worker() -> None:
            run(["echo", "hi"], stream=True, capture_output=False, echo=False)
            done.set()

        worker_thread = threading.Thread(target=worker)
        worker_thread.start()

        assert done.wait(10), "run() from worker thread did not complete"


class TestPreexecForwarding:
    """User preexec_fn must still run on the PTY path despite bake's own wrapper."""

    pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="PTY path is POSIX-only")

    def test_user_preexec_fn_runs_in_child(self, tmp_path: Path) -> None:
        marker = tmp_path / "preexec_ran"

        def preexec() -> None:
            with open(marker, "w") as f:
                f.write("ran")

        result = run(["echo", "hi"], capture_output=True, echo=False, preexec_fn=preexec)

        assert result.returncode == 0
        assert marker.read_text() == "ran"

    def test_columns_not_injected_when_stdout_is_tty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("COLUMNS", raising=False)
        monkeypatch.delenv("LINES", raising=False)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
        monkeypatch.setattr(
            os, "get_terminal_size", lambda *_args, **_kwargs: os.terminal_size((100, 30))
        )

        result = run([sys.executable, "-c", _COLUMNS_CHILD], capture_output=True, echo=False)

        assert "<unset>" in result.stdout

    def test_columns_injected_when_stdout_is_pipe(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("COLUMNS", raising=False)
        monkeypatch.delenv("LINES", raising=False)

        result = run([sys.executable, "-c", _COLUMNS_CHILD], capture_output=True, echo=False)

        assert "<unset>" not in result.stdout

    def test_capture_only_still_gets_columns(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("COLUMNS", raising=False)
        monkeypatch.delenv("LINES", raising=False)

        result = run(
            [sys.executable, "-c", _COLUMNS_CHILD],
            stream=False,
            capture_output=True,
            echo=False,
        )

        assert "<unset>" not in result.stdout


def test_run_with_cwd(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    (tmp_path / "test.txt").write_text("content")

    result = run(["cat", "test.txt"], cwd=tmp_path, capture_output=True)

    assert result.stdout == "content"

    logs = capsys_to_logs(capfd)
    assert any("cwd" in log for log in logs)


def test_run_check_false_no_exception_on_error() -> None:
    result = run(["false"], check=False, capture_output=True)

    assert result.returncode == 1


def test_run_check_true_raises_on_error() -> None:
    with pytest.raises(typer.Exit):
        run(["false"], check=True)


@pytest.mark.parametrize(
    "stream, capture_output",
    [
        (True, True),
        (True, False),
        (False, True),
        # Note: (False, False) is invalid - at least one must be True
    ],
)
def test_run_with_stream_and_capture_combinations(
    stream: bool,
    capture_output: bool,
    capfd: pytest.CaptureFixture[str],
) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    result = run(["echo", "streamed"], stream=stream, capture_output=capture_output)

    assert result.returncode == 0

    if capture_output:
        assert result.stdout is not None
        assert "streamed" in result.stdout.strip()
    else:
        assert result.stdout is None

    capture = capfd.readouterr()

    # capfd captures OS-level fd 1/2, so it captures subprocess output
    # regardless of whether it goes through Python's stdout
    if stream:
        assert "streamed" in capture.out.strip()
    else:
        assert capture.out.strip() == ""

    logs = capture_to_logs(capture)
    assert any("[run] echo streamed" in log["message"] for log in logs)


def test_run_stream_and_capture_both_false_raises_error() -> None:
    with pytest.raises(
        ValueError, match="At least one of `stream` or `capture_output` must be True"
    ):
        run(["echo", "test"], stream=False, capture_output=False)


def test_run_returncode_in_logs(capfd: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    run(["true"])

    logs = capsys_to_logs(capfd)
    done_log = next(log for log in logs if "[done]" in log["message"])
    assert "returncode" in done_log
    assert done_log["returncode"] == 0


def test_run_stdout_stderr_in_logs(capfd: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    run(["echo", "output"], capture_output=True)

    logs = capsys_to_logs(capfd)
    done_log = next(log for log in logs if "[done]" in log["message"])
    assert "stdout" in done_log
    assert "output" in done_log["stdout"]


def test_run_stream_with_capture_false_returns_none_stdout_stderr(
    capfd: pytest.CaptureFixture[str],
) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    result = run(["echo", "test"], stream=True, capture_output=False)

    assert result.returncode == 0
    assert result.stdout is None
    assert result.stderr is None


def test_capture_to_logs_pretty_with_no_output_returns_empty_list(
    capfd: pytest.CaptureFixture[str],
) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=True)
    _ = capfd.readouterr()

    logs = capsys_to_logs_pretty(capfd)

    assert logs == []


def test_capture_to_logs_pretty_direct_with_capture_result() -> None:
    """Test capture_to_logs_pretty directly with a CaptureResult object."""
    from _pytest.capture import CaptureResult

    capture = CaptureResult(out="", err="")
    logs = capture_to_logs_pretty(capture)

    assert logs == []


def test_capture_to_logs_pretty_with_logs_parses_correctly(
    capfd: pytest.CaptureFixture[str],
) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=True)
    _ = capfd.readouterr()

    logger.info("test message")
    logger.debug("debug message")

    logs = capsys_to_logs_pretty(capfd)

    assert len(logs) >= 2
    assert any(log["level"] == "INFO" and "test message" in log["message"] for log in logs)
    assert any(log["level"] == "DEBUG" and "debug message" in log["message"] for log in logs)


def test_capture_to_logs_pretty_with_extra_parses_correctly(
    capfd: pytest.CaptureFixture[str],
) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=True)
    _ = capfd.readouterr()

    test_path = Path("/tmp/test/bakefile.py")
    logger.info("test with extra", extra={"bakefile_path": test_path, "count": 42})

    logs = capsys_to_logs_pretty(capfd)

    assert len(logs) == 1
    log = logs[0]
    assert log["level"] == "INFO"
    assert log["message"] == "test with extra"
    assert Path(log["bakefile_path"]) == Path("/tmp/test/bakefile.py")
    assert log["count"] == 42


def test_run_stream_preserves_colors_with_pty(
    capfd: pytest.CaptureFixture[str],
) -> None:
    """With stream=True the PTY keeps colors in the live view; capture is clean text."""
    # Use Python to generate colored output (works on all platforms)
    python_code = """print('\\033[32mGreen text\\033[0m')
print('\\033[1;34mBlue bold text\\033[0m')
print('\\033[33mYellow text\\033[0m')"""
    script = [sys.executable, "-c", python_code]

    result = run(script, stream=True, capture_output=True)

    assert "[32m" not in result.stdout
    assert "Green text" in result.stdout
    assert "Blue bold text" in result.stdout
    assert "Yellow text" in result.stdout

    capture = capfd.readouterr()
    assert "[32m" in capture.out
    assert "[1;34m" in capture.out
    assert "[33m" in capture.out
    assert "Green text" in capture.out
    assert "Blue bold text" in capture.out
    assert "Yellow text" in capture.out


@pytest.mark.parametrize(
    "stream, capture_output",
    [
        (True, True),
        (True, False),
        (False, True),
        # Note: (False, False) is invalid - at least one must be True
    ],
)
def test_run_stderr_is_captured_and_streamed(
    capfd: pytest.CaptureFixture[str],
    stream: bool,
    capture_output: bool,
) -> None:
    # Clear any previous output from capfd
    capfd.readouterr()

    result = run(
        'echo "error message" >&2',
        stream=stream,
        capture_output=capture_output,
        echo=False,
        check=False,
    )

    assert result.returncode == 0
    if capture_output:
        assert isinstance(result.stderr, str)
        assert "error message" in result.stderr, "stderr should be captured"
    else:
        assert result.stderr is None

    capture = capfd.readouterr()
    # capfd captures OS-level fd 1/2, so it captures subprocess output
    # regardless of whether it goes through Python's stderr
    if stream:
        assert "error message" in capture.err
    else:
        assert capture.err == ""


class TestPtyCaptureCleanup:
    pytestmark = pytest.mark.skipif(
        sys.platform == "win32", reason="PTY capture path is POSIX-only"
    )

    def _run_capture(self, child_code: str) -> str:
        result = run(
            [sys.executable, "-c", child_code],
            stream=True,
            capture_output=True,
            echo=False,
        )
        assert isinstance(result.stdout, str)
        return result.stdout

    def test_carriage_return_frames_collapse_to_final_frame(self) -> None:
        """Progress-bar \r frames collapse to the final frame in captured stdout."""
        child = r"""
import sys
sys.stdout.write("\r[##                  ] 10%")
sys.stdout.write("\r[####                ] 20%")
sys.stdout.write("\r[####################] 100%\n")
sys.stdout.write("DONE\n")
"""
        assert self._run_capture(child) == "[####################] 100%\nDONE\n"

    def test_ansi_and_carriage_return_both_cleaned(self) -> None:
        """ANSI color codes are stripped and \r frames collapsed in captured stdout."""
        child = r"""
import sys
sys.stdout.write("\x1b[32m\r[##  ] 10%\x1b[0m")
sys.stdout.write("\r\x1b[32m[####] 100%\x1b[0m\n")
"""
        assert self._run_capture(child) == "[####] 100%\n"

    def test_mid_line_overwrite_keeps_last_segment(self) -> None:
        """A bare \r mid-line keeps only the segment after it, per line."""
        child = r"""
import sys
sys.stdout.write("start\n")
sys.stdout.write("mid\roverwrite\n")
sys.stdout.write("end\n")
"""
        assert self._run_capture(child) == "start\noverwrite\nend\n"

    def test_capture_without_trailing_newline(self) -> None:
        """Collapsed capture with no trailing newline stays unterminated."""
        child = r"""
import sys
sys.stdout.write("\rfoo\rbar")
"""
        assert self._run_capture(child) == "bar"

    def test_trailing_carriage_return_keeps_content(self) -> None:
        """A final bare \r (truncated frame) keeps the preceding content."""
        child = r"""
import sys
sys.stdout.write("partial\r")
"""
        assert self._run_capture(child) == "partial"

    def test_partial_overwrite_keeps_last_segment(self) -> None:
        """Partial overwrite `abc\\rX` keeps `X` (last-wins; terminal would show `Xbc`)."""
        child = r"""
import sys
sys.stdout.write("abc\rX\n")
"""
        assert self._run_capture(child) == "X\n"

    def test_stderr_frames_collapse_too(self) -> None:
        """stderr runs through its own PTY and gets the same cleanup (tqdm writes there)."""
        child = r"""
import sys
sys.stderr.write("\r[##  ] 10%")
sys.stderr.write("\r[####] 100%\n")
"""
        result = run(
            [sys.executable, "-c", child],
            stream=True,
            capture_output=True,
            echo=False,
        )
        assert isinstance(result.stderr, str)
        assert result.stderr == "[####] 100%\n"

    def test_timeout_partial_output_collapses_frames(self) -> None:
        """TimeoutExpired partial output gets the same collapse (truncated frame keeps content)."""
        child = r"""
import sys, time
sys.stdout.write("frame-one\r")
sys.stdout.flush()
time.sleep(10)
"""
        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            run(
                [sys.executable, "-c", child],
                timeout=0.5,
                stream=True,
                capture_output=True,
                echo=False,
            )
        stdout = exc_info.value.stdout
        assert isinstance(stdout, str)
        assert stdout == "frame-one"

    def test_explicit_crlf_survives_onlcr_doubling(self) -> None:
        """Explicit \r\n becomes \r\r\n on the PTY; normalize-then-collapse yields one line."""
        child = r"""
import sys
sys.stdout.write("x\r\n")
"""
        assert self._run_capture(child) == "x\n"

    def test_empty_capture_stays_empty(self) -> None:
        """No output stays the empty string."""
        child = "pass"
        assert self._run_capture(child) == ""

    def test_pipe_capture_keeps_literal_carriage_return(self) -> None:
        """Pipe path (no PTY) must NOT collapse a deliberate literal \r."""
        child = r"""
import sys
sys.stdout.write("a\rb\n")
"""
        result = run(
            [sys.executable, "-c", child],
            stream=False,
            capture_output=True,
            echo=False,
        )
        assert isinstance(result.stdout, str)
        assert result.stdout == "a\rb\n"

    def test_clean_capture_output_false_returns_raw_frames(self) -> None:
        """clean_capture_output=False keeps \r frames and ANSI verbatim in the capture."""
        child = r"""
import sys
sys.stdout.write("\x1b[32m\r[##  ]\x1b[0m")
sys.stdout.write("\r\x1b[32m[####]\x1b[0m\n")
"""
        result = run(
            [sys.executable, "-c", child],
            stream=True,
            capture_output=True,
            clean_capture_output=False,
            echo=False,
        )
        assert isinstance(result.stdout, str)
        assert result.stdout == "\x1b[32m\r[##  ]\x1b[0m\r\x1b[32m[####]\x1b[0m\n"

    def test_clean_capture_output_false_noop_on_pipe(self) -> None:
        """clean_capture_output=False with stream=False is a silent no-op (already raw)."""
        child = r"""
import sys
sys.stdout.write("a\rb\n")
"""
        result = run(
            [sys.executable, "-c", child],
            stream=False,
            capture_output=True,
            clean_capture_output=False,
            echo=False,
        )
        assert isinstance(result.stdout, str)
        assert result.stdout == "a\rb\n"

    def test_clean_capture_output_false_noop_without_capture(self) -> None:
        """clean_capture_output=False without capture_output is a silent no-op."""
        result = run(["echo", "x"], clean_capture_output=False, echo=False)

        assert result.returncode == 0
        assert result.stdout is None


class TestStringCommand:
    @pytest.mark.parametrize(
        "cmd,expected_in_output",
        [
            ("echo hello from shell", "hello from shell"),
            ("echo hello && echo world", ["hello", "world"]),
            ("echo hello | tr h H", "Hello"),
        ],
    )
    def test_shell_features(self, cmd: str, expected_in_output: str | list[str]) -> None:
        result = run(cmd, capture_output=True)

        assert result.returncode == 0
        if isinstance(expected_in_output, str):
            assert expected_in_output in result.stdout
        else:
            for expected in expected_in_output:
                assert expected in result.stdout

    @pytest.mark.parametrize(
        "cmd_type,cmd,shell_override",
        [
            ("str", "echo test", None),  # Auto-detect: shell=True
            ("str", "echo test && echo success", None),  # Auto-detect with chaining
            ("str", "echo test", True),  # Explicit shell=True
            ("list", ["echo", "test"], None),  # Auto-detect: shell=False
            ("list", ["echo", "test"], False),  # Explicit shell=False
        ],
    )
    def test_command_auto_detection(
        self, cmd_type: str, cmd: str | list[str], shell_override: bool | None
    ) -> None:
        result = run(cmd, shell=shell_override, capture_output=True)

        assert result.returncode == 0
        if cmd_type == "str" and "&&" in str(cmd):
            assert "test" in result.stdout
            assert "success" in result.stdout
        else:
            assert "test" in result.stdout

    def test_wildcards(self, tmp_path: Path) -> None:
        """Test wildcards expand in string commands."""
        (tmp_path / "test1.py").write_text("# test1")
        (tmp_path / "test2.py").write_text("# test2")
        (tmp_path / "README.md").write_text("# readme")

        result = run("ls *.py", cwd=tmp_path, capture_output=True)

        assert result.returncode == 0
        assert "test1.py" in result.stdout
        assert "test2.py" in result.stdout
        assert "README.md" not in result.stdout

    def test_redirects(self, tmp_path: Path) -> None:
        result = run("echo test content > test.txt", cwd=tmp_path, capture_output=True)

        assert result.returncode == 0
        content = (tmp_path / "test.txt").read_text()
        assert content.strip() == "test content"

    def test_preserves_colors_with_pty(self, capfd: pytest.CaptureFixture[str]) -> None:
        result = run('printf "\\033[32mGreen\\033[0m\\n"', shell=True, capture_output=True)

        assert result.returncode == 0
        assert "[32m" in capfd.readouterr().out
        assert "[32m" not in result.stdout
        assert "Green" in result.stdout

    @pytest.mark.parametrize(
        "cmd,capture_output",
        [
            ("echo test", False),
            (["echo", "test"], False),
        ],
    )
    def test_capture_output_false(
        self, capfd: pytest.CaptureFixture[str], cmd: str | list[str], capture_output: bool
    ) -> None:
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
        _ = capfd.readouterr()

        result = run(cmd, capture_output=capture_output)

        assert result.returncode == 0
        assert result.stdout is None
        assert result.stderr is None

    def test_explicit_shell_false(self) -> None:
        if sys.platform == "win32":
            # Windows CreateProcess tokenizes string commands into exe + args
            result = run("echo hello", shell=False, capture_output=True)
            assert result.returncode == 0
            assert "hello" in result.stdout
        else:
            result = run("echo hello", shell=True, capture_output=True)
            with pytest.raises(FileNotFoundError):
                run("echo hello", shell=False)


class TestParseShebang:
    """Tests for _parse_shebang internal function."""

    @pytest.mark.parametrize(
        "script,expected,is_partial_match",
        [
            # Direct path cases (covers line 42 in run.py)
            ("#!/usr/bin/python3\nprint('hello')", "/usr/bin/python3", False),
            ("#!  /usr/bin/python3  \nprint('hello')", "/usr/bin/python3", False),
            # /usr/bin/env case (covers line 38-39 in run.py) - just check not None
            ("#!/usr/bin/env python3\nprint('hello')", None, True),
            # No shebang cases (covers line 31-32 in run.py)
            ("print('hello')", None, False),
            ("", None, False),
            ("   \n  \n", None, False),
        ],
    )
    def test_parse_shebang(self, script: str, expected: str | None, is_partial_match: bool) -> None:
        """Test parsing various shebang formats."""
        from bake.ui.run.main import _parse_shebang

        result = _parse_shebang(script)

        if is_partial_match:
            # For env wrapper case, just check it found something
            assert result is not None
        else:
            assert result == expected


class TestResolveInterpreter:
    """Tests for _resolve_interpreter internal function."""

    @pytest.mark.parametrize(
        "interpreter,check_func",
        [
            # Absolute path that exists (covers line 49 in run.py)
            pytest.param(
                "/bin/sh" if sys.platform != "win32" else "C:\\Windows\\System32\\cmd.exe",
                lambda x: x is not None,
                marks=pytest.mark.skipif(
                    sys.platform == "win32",
                    reason="Unix-specific path",
                )
                if sys.platform == "win32"
                else [],
                id="absolute_path_exists",
            ),
            # Absolute path that doesn't exist (covers line 49 -> None)
            pytest.param(
                "/nonexistent/path/to/python",
                lambda x: x is None,
                id="absolute_path_not_exists",
            ),
            # Relative path - searches PATH (covers line 52 in run.py)
            pytest.param(
                "python3",
                lambda x: x is None or os.path.isabs(x),  # Either not found or absolute
                id="relative_path_in_path",
            ),
            # Not in PATH (covers line 52 -> None)
            pytest.param(
                "nonexistent_python_xyz",
                lambda x: x is None,
                id="not_in_path",
            ),
        ],
    )
    def test_resolve_interpreter(self, interpreter: str, check_func) -> None:
        """Test resolving interpreter paths."""
        from bake.ui.run.main import _resolve_interpreter

        result = _resolve_interpreter(interpreter)
        assert check_func(result)


def test_echo_cmd_overrides_all_display_and_logs(capfd: pytest.CaptureFixture[str]) -> None:
    """Test that echo_cmd overrides console echo, [run], [done], and [error] logs."""
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    result = run(["echo", "hello"], echo_cmd="custom command", capture_output=True)

    assert result.returncode == 0
    assert result.stdout == "hello\n"

    capture = capfd.readouterr()
    logs = capture_to_logs(capture)

    # Console echo and debug logs use echo_cmd
    assert "custom command" in capture.err
    assert any("[run] custom command" in log["message"] for log in logs)
    assert any("[done] custom command" in log["message"] for log in logs)

    # Error log also uses echo_cmd
    with pytest.raises(typer.Exit):
        run(["false"], echo_cmd="failing command", check=True)

    capture = capfd.readouterr()
    logs = capture_to_logs(capture)
    assert any("[error] failing command" in log["message"] for log in logs)


def test_echo_cmd_executes_actual_command_not_display_string(
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Test that the actual command is executed, not the echo_cmd string."""
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    result = run(["echo", "test123"], echo_cmd="not a real command", capture_output=True)

    assert result.returncode == 0
    assert result.stdout == "test123\n"

    logs = capsys_to_logs(capfd)
    assert any("[run] not a real command" in log["message"] for log in logs)


@pytest.mark.parametrize(
    "kwargs,expected_log_prefix,expected_stdout,check_console_echo",
    [
        # echo=False: logs use echo_cmd, console echo is suppressed
        ({"echo": False, "echo_cmd": "custom"}, "custom", "hello\n", False),
        # dry_run=True: [dry-run] log uses echo_cmd, no execution
        ({"dry_run": True, "echo_cmd": "custom"}, "[dry-run] custom", "", False),
        # echo_cmd=None: shows actual command in logs and console
        ({"echo_cmd": None}, "echo hello", "hello\n", True),
    ],
)
def test_echo_cmd_edge_cases(
    capfd: pytest.CaptureFixture[str],
    kwargs: dict,
    expected_log_prefix: str,
    expected_stdout: str,
    check_console_echo: bool,
) -> None:
    """Test echo_cmd with echo=False, dry_run=True, and echo_cmd=None."""
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    result = run(["echo", "hello"], **kwargs, capture_output=True)

    assert result.returncode == 0
    assert result.stdout == expected_stdout

    capture = capfd.readouterr()
    logs = capture_to_logs(capture)

    assert any(expected_log_prefix in log["message"] for log in logs)
    if check_console_echo:
        assert "echo hello" in capture.err


class TestCrossPlatformSubprocess:
    """Tests for cross-platform subprocess execution.

    These tests verify that commands with inline environment variables and
    quoted glob patterns work correctly across all platforms (Unix and Windows).

    On Windows CI, these tests reproduce issues with:
    - Inline env vars: `'RUST_BACKTRACE' is not recognized as a command`
    - Quoted patterns: double quotes appear around `'**/tests/**'`
    """

    def test_inline_env_var_with_shell(self) -> None:
        """Test inline environment variables work with shell=True.

        Uses Unix-style syntax `VAR=value command` which should work on all
        platforms when shell=True. On Windows CI, this reproduces the
        `'VAR' is not recognized as a command` error.
        """
        # Test inline env var using Python's os.environ
        cmd = (
            "TEST_VAR=hello_world python -c "
            "\"import os; print(os.environ.get('TEST_VAR', 'NOT_SET'))\""
        )
        result = run(cmd, shell=True, check=False, echo=False, capture_output=True)

        # Should succeed and print the variable value
        assert result.returncode == 0, (
            f"Inline env var command failed. stdout: {result.stdout}, stderr: {result.stderr}"
        )
        assert "hello_world" in result.stdout, (
            f"Expected 'hello_world' in stdout, got: {result.stdout}"
        )

    def test_quoted_glob_pattern_arg(self) -> None:
        """Test quoted glob patterns are passed correctly.

        Verifies that quoted args like `'pattern'` are passed to subprocess
        without extra quotes. On Windows CI, this reproduces the double
        quote issue where `'**/tests/**'` becomes `''**/tests/**''`.
        """
        # Test that quoted args are passed correctly using Python's sys.argv
        cmd = "python -c \"import sys; print(sys.argv[1])\" '**/tests/**'"
        result = run(cmd, shell=True, check=False, echo=False, capture_output=True)

        # Should succeed and print the pattern without extra quotes
        assert result.returncode == 0, (
            f"Quoted glob pattern command failed. stdout: {result.stdout}, stderr: {result.stderr}"
        )

        # The pattern should be printed without double quotes wrapping it
        # Correct: **/tests/**  Wrong: '**/tests/**' or ''**/tests/**''
        stdout_clean = result.stdout.strip()
        assert stdout_clean == "**/tests/**", (
            f"Expected '**/tests/**' in stdout, got: {stdout_clean!r}"
        )
        # Should NOT have extra quotes wrapping it
        assert not stdout_clean.startswith("'"), f"Pattern has leading quote: {stdout_clean!r}"
        assert not stdout_clean.endswith("'"), f"Pattern has trailing quote: {stdout_clean!r}"

    def test_sh_exe_not_found_error(self) -> None:
        """Test that RuntimeError is raised when sh.exe is not found on Windows."""
        # Mock Windows platform and sh.exe not found
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("shutil.which", return_value=None),
            pytest.raises(RuntimeError, match=r"sh\.exe not found"),
        ):
            run("echo test", shell=True, echo=False)

    def test_sh_exe_not_found_multiline_script(self) -> None:
        """Test that RuntimeError is raised for multi-line scripts when sh.exe not found."""
        # Mock Windows platform and sh.exe not found
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("shutil.which", return_value=None),
            pytest.raises(RuntimeError, match=r"sh\.exe not found"),
        ):
            run("echo line1\necho line2", shell=True, echo=False)

    def test_windows_multiline_script_runs_via_sh(self) -> None:
        """Multi-line script on Windows goes to temp file and runs via sh.exe."""
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("shutil.which", return_value="/bin/sh"),
        ):
            result = run("echo plain-ran\necho done", shell=True, capture_output=True, echo=False)

        assert result.returncode == 0
        assert "plain-ran" in result.stdout

    def test_windows_shebang_script_runs_via_interpreter(self) -> None:
        """Shebang script on Windows runs via the shebang interpreter, not sh.exe."""
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("shutil.which", return_value="/bin/sh"),
        ):
            result = run("#!/bin/sh\necho shebang-ran", shell=True, capture_output=True, echo=False)

        assert result.returncode == 0
        assert "shebang-ran" in result.stdout

    def test_use_sh_on_windows_wraps_string_command(self) -> None:
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("shutil.which", return_value="/fake/sh.exe"),
        ):
            cmd, shell = main._use_sh_on_windows(cmd="echo hi", shell=True)

        assert cmd == ["/fake/sh.exe", "-c", "echo hi"]
        assert shell is False


class TestCheckExitCodeStreamFalse:
    """Tests for _check_exit_code showing output when stream=False.

    When stream=False and check=True, the output should be shown before
    exiting if the command fails, since the user didn't see it in real-time.
    """

    def test_stream_false_shows_stderr_on_failure(self, capfd: pytest.CaptureFixture[str]) -> None:
        """When stream=False and command fails with stderr, show stderr before exit."""
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit) as exc_info:
            run(
                ["ls", "/nonexistent_path_xyz"],
                check=True,
                stream=False,
                echo=False,
                capture_output=True,
            )

        assert exc_info.value.exit_code != 0
        capture = capfd.readouterr()
        # stderr should be shown since stream=False
        assert "nonexistent_path_xyz" in capture.err

    def test_stream_false_shows_stdout_when_no_stderr(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """When stream=False, no stderr, but has stdout, show stdout before exit."""
        _ = capfd.readouterr()

        # Create a command that fails with stdout but no stderr
        cmd = [sys.executable, "-c", "import sys; print('output on stdout'); sys.exit(1)"]

        with pytest.raises(typer.Exit) as exc_info:
            run(cmd, check=True, stream=False, echo=False, capture_output=True)

        assert exc_info.value.exit_code == 1
        capture = capfd.readouterr()
        # stdout should be shown since stream=False and no stderr
        assert "output on stdout" in capture.err

    def test_stream_true_does_not_show_duplicate_stderr(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit):
            run(
                ["ls", "/nonexistent_path_xyz"],
                check=True,
                stream=True,
                capture_output=True,
                echo=False,
            )

        capture = capfd.readouterr()
        # stderr appears once (from streaming), not duplicated
        assert "nonexistent_path_xyz" in capture.err
        output = [line for line in capture.err.splitlines() if MARKS.fail not in line]
        assert sum("nonexistent_path_xyz" in line for line in output) == 1


class TestTimeout:
    """Tests for the timeout parameter."""

    @pytest.mark.parametrize("stream", [True, False])
    def test_timeout_raises_timeout_expired(self, stream: bool) -> None:
        """TimeoutExpired is raised when command exceeds timeout."""
        # sleep 10 should exceed 0.1 second timeout
        with pytest.raises(subprocess.TimeoutExpired):
            run("sleep 10", timeout=0.1, stream=stream, echo=False, capture_output=True)

    @pytest.mark.parametrize("stream", [True, False])
    def test_timeout_completes_within_limit(self, stream: bool) -> None:
        """Command completes successfully when within timeout."""
        result = run(["echo", "fast"], timeout=5.0, stream=stream, echo=False, capture_output=True)

        assert result.returncode == 0
        assert "fast" in result.stdout

    @pytest.mark.parametrize("stream", [True, False])
    def test_timeout_none_waits_indefinitely(self, stream: bool) -> None:
        """timeout=None (default) waits for command to complete."""
        # This should complete, not raise timeout
        result = run(
            ["echo", "no timeout"],
            timeout=None,
            stream=stream,
            echo=False,
            capture_output=True,
        )

        assert result.returncode == 0
        assert "no timeout" in result.stdout

    def test_timeout_stream_shows_output_before_timeout(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """When streaming with timeout and capture_output=True, output is shown before timeout."""
        _ = capfd.readouterr()

        # Command that outputs before sleeping
        cmd = 'echo "before timeout" && sleep 10'

        with pytest.raises(subprocess.TimeoutExpired):
            run(cmd, timeout=0.5, stream=True, capture_output=True, echo=False)

        capture = capfd.readouterr()
        # Output should have been streamed before timeout
        assert "before timeout" in capture.out

    def test_timeout_expired_carries_partial_stdout(self) -> None:
        """TimeoutExpired from the split path includes partial stdout captured before the kill."""
        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            run(
                'echo "PARTIAL_START" && sleep 10',
                timeout=0.5,
                stream=True,
                capture_output=True,
                echo=False,
            )

        stdout = exc_info.value.stdout
        assert isinstance(stdout, str)
        assert "PARTIAL_START" in stdout

    def test_timeout_expired_carries_partial_stderr(self) -> None:
        """TimeoutExpired from the split path includes partial stderr captured before the kill."""
        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            run(
                'echo "PARTIAL_ERR" >&2 && sleep 10',
                timeout=0.5,
                stream=True,
                capture_output=True,
                echo=False,
            )

        stderr = exc_info.value.stderr
        assert isinstance(stderr, str)
        assert "PARTIAL_ERR" in stderr

    def test_timeout_without_streaming_keeps_the_partial_output_and_the_given_timeout(self) -> None:
        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            run(
                'echo "PARTIAL_START" && sleep 10',
                timeout=0.5,
                stream=False,
                capture_output=True,
                echo=False,
            )

        assert exc_info.value.timeout == 0.5
        assert exc_info.value.stdout == b"PARTIAL_START\n"

    def test_timeout_kills_process(self) -> None:
        """Timed out process is killed (not left running)."""
        import time

        # Use a long-running command
        start = time.perf_counter()

        with pytest.raises(subprocess.TimeoutExpired):
            run("sleep 60", timeout=0.2, stream=True, echo=False)

        elapsed = time.perf_counter() - start

        # If process wasn't killed, this would take ~60 seconds
        # With kill, it should be near the timeout value
        assert elapsed < 2.0, f"Process may not have been killed, elapsed={elapsed}s"


class TestDrainAfterExit:
    def test_grandchild_output_after_exit_is_captured(self) -> None:
        script = (
            "import subprocess, sys\n"
            "subprocess.Popen([sys.executable, '-c', "
            "\"import time; time.sleep(1.5); print('LATE FROM GRANDCHILD', flush=True)\"])\n"
            "print('main done', flush=True)\n"
        )

        result = run([sys.executable, "-c", script], capture_output=True, stream=True, echo=False)

        assert "main done" in result.stdout
        assert "LATE FROM GRANDCHILD" in result.stdout

    def test_drain_timeout_cap_drops_late_output_and_returns(self) -> None:
        script = (
            "import subprocess, sys\n"
            "subprocess.Popen([sys.executable, '-c', "
            "\"import time; time.sleep(3); print('NEVER SEEN', flush=True)\"])\n"
            "print('main done', flush=True)\n"
        )

        start = time.perf_counter()
        result = run(
            [sys.executable, "-c", script],
            capture_output=True,
            stream=True,
            echo=False,
            drain_timeout=0.5,
        )
        elapsed = time.perf_counter() - start

        assert "main done" in result.stdout
        assert "NEVER SEEN" not in result.stdout
        assert elapsed < 2.5, f"drain cap not honored, elapsed={elapsed}s"

    def test_drain_timeout_default_is_10s(self) -> None:
        assert inspect.signature(run).parameters["drain_timeout"].default == 10.0


class TestSignatureCompatibility:
    """Tests to ensure run wrappers cover run()'s common keyword surface.

    Wrappers take **kwargs: Unpack[RunScriptKwargs]/Unpack[RunUvKwargs], so the
    contract is TypedDict key coverage, not inspect.signature parameters.
    """

    @staticmethod
    def _typed_dict_keys(
        td: type[RunKwargs] | type[RunScriptKwargs] | type[RunUvKwargs],
    ) -> frozenset[str]:
        return frozenset(td.__required_keys__ | td.__optional_keys__)

    def test_run_script_kwargs_covers_common_params(self) -> None:
        """RunScriptKwargs should have all common params from RunKwargs."""
        excluded = {
            "shell",  # always uses shell=True
            "echo_cmd",  # handles its own display
            "_encoding",  # private param
            "interactive",  # only run() and ctx.run offer it
            "input",  # only run() and ctx.run offer it
        }
        run_keys = self._typed_dict_keys(RunKwargs) - excluded
        script_keys = self._typed_dict_keys(RunScriptKwargs)

        missing = run_keys - script_keys
        assert not missing, f"RunScriptKwargs missing params: {missing}"

    def test_run_uv_kwargs_covers_common_params(self) -> None:
        """RunUvKwargs should have all common params from RunKwargs."""
        excluded = {
            "shell",  # always uses shell=False
            "echo_cmd",  # handles its own display
            "interactive",  # only run() and ctx.run offer it
            "input",  # only run() and ctx.run offer it
        }
        run_keys = self._typed_dict_keys(RunKwargs) - excluded
        uv_keys = self._typed_dict_keys(RunUvKwargs)

        missing = run_keys - uv_keys
        assert not missing, f"RunUvKwargs missing params: {missing}"


class TestPopenKwargs:
    """PopenKwargs should stay in sync with subprocess.Popen's signature."""

    # Params Popen accepts but run() must not forward (reasons inline).
    EXCLUDED: ClassVar[frozenset[str]] = frozenset(
        {
            "self",  # bound method
            "args",  # positional cmd, own param
            "shell",  # own param, auto-detected
            "cwd",  # own param
            "env",  # own param, merged internally
            "stdout",  # driven by capture_output/stream internally
            "stderr",  # driven by capture_output/stream internally
            "start_new_session",  # load-bearing for process-tree kill
            "encoding",  # breaks internal bytes decode
            "text",  # breaks internal bytes decode
            "errors",  # breaks internal bytes decode (run() exposes decode_errors)
            "universal_newlines",  # breaks internal bytes decode
            "process_group",  # 3.11+, absent from ty's stubs for our target python
        }
    )

    def test_popen_kwargs_matches_popen_params(self) -> None:
        """PopenKwargs keys should match Popen params minus the exclusion set."""
        popen_params = set(inspect.signature(subprocess.Popen.__init__).parameters.keys())
        kwargs_keys = set(main.PopenKwargs.__annotations__.keys())

        unexpected = kwargs_keys - popen_params
        assert not unexpected, f"PopenKwargs has params Popen doesn't accept: {sorted(unexpected)}"

        missing = (popen_params - self.EXCLUDED) - kwargs_keys
        assert not missing, (
            f"Popen has forwardable params missing from PopenKwargs.\n"
            f"Missing: {sorted(missing)}\n"
            f"If intentional, add to EXCLUDED in this test and the "
            f"exclusion comments in bake/ui/run/main.py."
        )


class TestPrepareSubprocessEnv:
    """Tests for _prepare_subprocess_env internal function."""

    def test_terminal_size_oserror_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """When os.get_terminal_size raises OSError, size falls back and env is still prepared."""
        from bake.ui.run.main import _prepare_subprocess_env

        monkeypatch.delenv("NO_COLOR", raising=False)
        monkeypatch.delenv("COLUMNS", raising=False)
        monkeypatch.delenv("LINES", raising=False)
        with (
            mock.patch("os.get_terminal_size", side_effect=OSError("No terminal")),
            mock.patch.object(main, "_get_parent_terminal_size", return_value=None),
        ):
            env = _prepare_subprocess_env()

            # Should still have color and progress bar settings
            assert "FORCE_COLOR" in env
            assert "CLICOLOR_FORCE" in env
            assert "UV_NO_PROGRESS" in env
            # No tty anywhere: children get the fallback size hint
            assert env["COLUMNS"] == "80"
            assert env["LINES"] == "24"

    def test_custom_env_vars_are_merged(self) -> None:
        """Custom environment variables are merged with system env."""
        from bake.ui.run.main import _prepare_subprocess_env

        custom_env = {"MY_VAR": "my_value", "FORCE_COLOR": "0"}
        env = _prepare_subprocess_env(env=custom_env)

        # Custom vars should be present
        assert env["MY_VAR"] == "my_value"
        # Custom var should override default
        assert env["FORCE_COLOR"] == "0"
        # System defaults should still be present
        assert "UV_NO_PROGRESS" in env

    def test_no_color_suppresses_color_forcing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """NO_COLOR in env prevents FORCE_COLOR/CLICOLOR_FORCE injection."""
        # Hermetic: ambient shells (e.g. Claude Code) may export these already
        monkeypatch.delenv("FORCE_COLOR", raising=False)
        monkeypatch.delenv("CLICOLOR_FORCE", raising=False)
        from bake.ui.run.main import _prepare_subprocess_env

        env = _prepare_subprocess_env(env={"NO_COLOR": "1"})

        assert "FORCE_COLOR" not in env
        assert "CLICOLOR_FORCE" not in env

    def test_none_value_removes_var_even_against_setdefaults(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """None value = remove from merged env, winning over bake's setdefaults."""
        from bake.ui.run.main import _prepare_subprocess_env

        monkeypatch.setenv("FORCE_COLOR", "1")
        monkeypatch.setenv("SOME_SECRET_VAR", "value")
        env = _prepare_subprocess_env(
            env={"FORCE_COLOR": None, "CLICOLOR_FORCE": None, "SOME_SECRET_VAR": None}
        )

        assert "FORCE_COLOR" not in env
        assert "CLICOLOR_FORCE" not in env
        assert "SOME_SECRET_VAR" not in env
        assert "UV_NO_PROGRESS" in env  # unrelated setdefaults survive

    def test_none_value_removes_inherited_var(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """None value removes a var that only exists in the inherited environment."""
        from bake.ui.run.main import _prepare_subprocess_env

        monkeypatch.setenv("ONLY_IN_PARENT", "leak-me-not")
        env = _prepare_subprocess_env(env={"ONLY_IN_PARENT": None})

        assert "ONLY_IN_PARENT" not in env

    def test_str_value_still_overrides(self) -> None:
        """Plain str values keep the existing override semantics."""
        from bake.ui.run.main import _prepare_subprocess_env

        env = _prepare_subprocess_env(env={"MY_VAR": "v", "FORCE_COLOR": "0"})

        assert env["MY_VAR"] == "v"
        assert env["FORCE_COLOR"] == "0"


class TestColorFalse:
    """Tests for the color=False best-effort env handling."""

    def test_removes_inherited_force_vars_and_sets_no_color(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # presence-based CLIs color on var presence, so inherited force vars
        # must be *absent* (empty string would not be enough)
        from bake.ui.run.main import _prepare_subprocess_env

        monkeypatch.setenv("FORCE_COLOR", "1")
        monkeypatch.setenv("CLICOLOR_FORCE", "")
        monkeypatch.delenv("NO_COLOR", raising=False)

        env = _prepare_subprocess_env(color=False)

        assert "FORCE_COLOR" not in env
        assert "CLICOLOR_FORCE" not in env
        assert env["NO_COLOR"] == "1"

    def test_default_color_forces_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from bake.ui.run.main import _prepare_subprocess_env

        monkeypatch.delenv("FORCE_COLOR", raising=False)
        monkeypatch.delenv("CLICOLOR_FORCE", raising=False)
        monkeypatch.delenv("NO_COLOR", raising=False)

        env = _prepare_subprocess_env()

        assert env["FORCE_COLOR"] == "1"
        assert env["CLICOLOR_FORCE"] == "1"

    def test_default_color_skips_injection_when_caller_env_has_no_color(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from bake.ui.run.main import _prepare_subprocess_env

        # clear ambient force vars too — the guard skips *injection*; inherited
        # vars are the user's own choice and survive, so the test must start clean
        monkeypatch.delenv("FORCE_COLOR", raising=False)
        monkeypatch.delenv("CLICOLOR_FORCE", raising=False)
        monkeypatch.delenv("NO_COLOR", raising=False)
        env = _prepare_subprocess_env(env={"NO_COLOR": "1"})

        assert "FORCE_COLOR" not in env
        assert "CLICOLOR_FORCE" not in env

    def test_color_false_respects_inherited_no_color(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from bake.ui.run.main import _prepare_subprocess_env

        monkeypatch.setenv("NO_COLOR", "1")
        env = _prepare_subprocess_env(color=False)

        assert env["NO_COLOR"] == "1"

    def test_caller_env_overrides_color_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # escape hatch: explicit env values win over the color=False sugar
        from bake.ui.run.main import _prepare_subprocess_env

        monkeypatch.delenv("NO_COLOR", raising=False)
        env = _prepare_subprocess_env(env={"FORCE_COLOR": "3"}, color=False)

        assert env["FORCE_COLOR"] == "3"
        assert env["NO_COLOR"] == "1"

    def test_caller_none_removal_wins_over_color_false_no_color(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from bake.ui.run.main import _prepare_subprocess_env

        monkeypatch.delenv("NO_COLOR", raising=False)
        env = _prepare_subprocess_env(env={"NO_COLOR": None}, color=False)

        assert "NO_COLOR" not in env


class TestEncodingParameter:
    """Tests for the _encoding parameter with stream=False."""

    def test_encoding_with_stream_false(self) -> None:
        """When _encoding is set with stream=False, uses encoding parameter."""
        # Test with Latin-1 encoding
        result = run(
            ["echo", "test"],
            stream=False,
            capture_output=True,
            echo=False,
            _encoding="latin-1",
        )

        assert result.returncode == 0
        assert "test" in result.stdout

    def test_encoding_errors_replace_with_invalid_bytes(self) -> None:
        """When _encoding is set, invalid bytes are replaced (errors='replace')."""
        # Create a script that outputs invalid UTF-8 bytes
        cmd = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'\\xff\\xfe')"]

        result = run(
            cmd,
            stream=False,
            capture_output=True,
            echo=False,
            _encoding="utf-8",
        )

        assert result.returncode == 0
        # Invalid bytes should be replaced with replacement character
        assert "\ufffd" in result.stdout


_INVALID_UTF8_CHILD = "import sys; sys.stdout.buffer.write(b'\\xff\\xfe')"

_SURROGATE_SEQUENCE_CHILD = "import sys; sys.stdout.buffer.write(b'\\xed\\xa0\\x80')"


class TestDecodeErrorsParameter:
    """Tests for the decode_errors parameter controlling capture decode."""

    TESTED_HANDLERS: ClassVar[frozenset[str]] = frozenset(
        {
            "strict",
            "ignore",
            "replace",
            "backslashreplace",
            "surrogateescape",
            "surrogatepass",
        }
    )

    def test_every_literal_value_is_tested(self) -> None:
        """Drift guard: DecodeErrors Literal values and tested handlers stay in sync."""
        assert set(get_args(main.DecodeErrors)) == self.TESTED_HANDLERS

    @pytest.mark.parametrize(
        ("decode_errors", "expected"),
        [
            ("ignore", ""),
            ("replace", "��"),
            ("backslashreplace", "\\xff\\xfe"),
            ("surrogateescape", "\udcff\udcfe"),
        ],
    )
    def test_handler_semantics(self, decode_errors: main.DecodeErrors, expected: str) -> None:
        """Each non-raising handler decodes invalid bytes per its codecs contract."""
        result = run(
            [sys.executable, "-c", _INVALID_UTF8_CHILD],
            stream=False,
            capture_output=True,
            echo=False,
            decode_errors=decode_errors,
        )

        assert result.returncode == 0
        assert result.stdout == expected

    @pytest.mark.parametrize("decode_errors", ["strict", "surrogatepass"])
    def test_raising_handlers_raise(self, decode_errors: main.DecodeErrors) -> None:
        """strict and surrogatepass raise UnicodeDecodeError on plain invalid bytes."""
        with pytest.raises(UnicodeDecodeError):
            run(
                [sys.executable, "-c", _INVALID_UTF8_CHILD],
                stream=False,
                capture_output=True,
                echo=False,
                decode_errors=decode_errors,
            )

    def test_surrogatepass_decodes_surrogate_sequence(self) -> None:
        """surrogatepass decodes surrogate-encoded sequences other handlers reject."""
        result = run(
            [sys.executable, "-c", _SURROGATE_SEQUENCE_CHILD],
            stream=False,
            capture_output=True,
            echo=False,
            decode_errors="surrogatepass",
        )

        assert result.stdout == "\ud800"

    def test_surrogateescape_round_trips_invalid_bytes(self) -> None:
        """decode_errors='surrogateescape' preserves raw bytes through capture."""
        result = run(
            [sys.executable, "-c", _INVALID_UTF8_CHILD],
            stream=False,
            capture_output=True,
            echo=False,
            decode_errors="surrogateescape",
        )

        assert result.stdout.encode("utf-8", "surrogateescape") == b"\xff\xfe"

    def test_default_replaces_invalid_bytes(self) -> None:
        """Default decode still replaces invalid bytes with U+FFFD (compat pin)."""
        result = run(
            [sys.executable, "-c", _INVALID_UTF8_CHILD],
            stream=False,
            capture_output=True,
            echo=False,
        )

        assert "�" in result.stdout

    @pytest.mark.skipif(sys.platform == "win32", reason="PTY path is POSIX-only")
    def test_surrogateescape_on_pty_split_path(self) -> None:
        """decode_errors='surrogateescape' also applies on the PTY split path."""
        result = run(
            [sys.executable, "-c", _INVALID_UTF8_CHILD],
            capture_output=True,
            echo=False,
            decode_errors="surrogateescape",
        )

        assert result.stdout.encode("utf-8", "surrogateescape") == b"\xff\xfe"

    @pytest.mark.skipif(sys.platform == "win32", reason="PTY path is POSIX-only")
    def test_default_replaces_invalid_bytes_on_split_path(self) -> None:
        """Default decode on the PTY split path still replaces invalid bytes."""
        result = run([sys.executable, "-c", _INVALID_UTF8_CHILD], capture_output=True, echo=False)

        assert "�" in result.stdout


class TestOutputSplitterErrorPaths:
    """Tests for OSError handling in OutputSplitter."""

    def test_try_select_read_oserror_returns_false(self) -> None:
        """When select.select raises OSError, _try_select_read returns (False, False)."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        with mock.patch("select.select", side_effect=OSError("Not a socket")):
            success, has_data = splitter._try_select_read(1, 0.1)

            assert success is False
            assert has_data is False

    def test_read_pty_eio_safe_returns_none_on_eio(self) -> None:
        """When os.read raises EIO error, _read_pty_eio_safe returns None."""
        import errno

        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        eio_error = OSError("I/O error")
        eio_error.errno = errno.EIO

        with mock.patch("os.read", side_effect=eio_error):
            result = splitter._read_pty_eio_safe(1)

            assert result is None

    def test_read_pty_eio_safe_raises_on_other_oserror(self) -> None:
        """When os.read raises non-EIO OSError, _read_pty_eio_safe reraises."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        other_error = OSError("Some other error")
        other_error.errno = 2  # ENOENT or something else

        with (
            mock.patch("os.read", side_effect=other_error),
            pytest.raises(OSError, match="Some other error"),
        ):
            splitter._read_pty_eio_safe(1)

    def test_read_and_handle_returns_false_on_oserror(self) -> None:
        """When os.read raises OSError, _read_and_handle returns False."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        with mock.patch("os.read", side_effect=OSError("Read error")):
            result = splitter._read_and_handle(1, sys.stdout, [])

            assert result is False

    def test_drain_pty_oserror_is_caught(self) -> None:
        """When drain_pty encounters OSError, it exits gracefully."""
        import subprocess

        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        # Create a mock process
        proc = mock.Mock(spec=subprocess.Popen)
        proc.poll.return_value = 1  # Process has exited

        # Create a fake PTY fd that will raise OSError on read
        fake_pty_fd = 999

        with mock.patch("os.read", side_effect=OSError("PTY error")):
            # Should not raise, just exit gracefully
            splitter._drain_pty(fake_pty_fd, sys.stdout, [])

    def test_handle_timeout_returns_true_on_successful_direct_read(self) -> None:
        """When direct read succeeds, _handle_timeout returns (True, 0)."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        # Mock os.read to return some data (success)
        with mock.patch("os.read", return_value=b"some data"):
            should_continue, timeout_count = splitter._handle_timeout(
                pty_fd=1,
                target=sys.stdout,
                output_list=[],
                select_works=False,
                consecutive_timeouts=0,
            )

            assert should_continue is True
            assert timeout_count == 0  # Reset after successful read

    def test_handle_timeout_returns_false_on_failed_direct_read(self) -> None:
        """When direct read fails (EOF), _handle_timeout returns (False, 0)."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        # Mock os.read to return empty bytes (EOF)
        with mock.patch("os.read", return_value=b""):
            should_continue, timeout_count = splitter._handle_timeout(
                pty_fd=1,
                target=sys.stdout,
                output_list=[],
                select_works=False,
                consecutive_timeouts=0,
            )

            assert should_continue is False
            assert timeout_count == 0

    def test_handle_timeout_increments_when_select_works(self) -> None:
        """When select works and timeout < 2, _handle_timeout increments counter."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        # When select_works=True and consecutive_timeouts < 2, increment
        should_continue, timeout_count = splitter._handle_timeout(
            pty_fd=1,
            target=sys.stdout,
            output_list=[],
            select_works=True,
            consecutive_timeouts=1,
        )

        assert should_continue is True
        assert timeout_count == 2

    def test_drain_pty_when_select_fails_uses_direct_read(self) -> None:
        """When select fails, _drain_pty falls back to direct reads."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        # Mock select to fail, then os.read to return data, then EOF
        call_count = [0]

        def mock_select(*_, **__):
            raise OSError("Not a socket")

        def mock_read(*_, **__):
            call_count[0] += 1
            if call_count[0] == 1:
                return b"data"  # First call returns data
            return b""  # Second call returns EOF

        with (
            mock.patch("select.select", side_effect=mock_select),
            mock.patch("os.read", side_effect=mock_read),
        ):
            splitter._drain_pty(1, sys.stdout, [])

    def test_drain_pty_exits_on_eof_when_select_reports_no_data(self) -> None:
        """select reporting no data forever is bounded by the drain deadline."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True, drain_timeout=0.2)

        with (
            mock.patch("select.select", return_value=([], [], [])),
            mock.patch("os.read", return_value=b""),
        ):
            splitter._drain_pty(1, sys.stdout, [])

    def test_drain_pty_when_select_works_becomes_false(self) -> None:
        """When select fails once, select_works becomes False and ready is set to False."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        call_count = [0]

        def mock_select_raises_oserror(*_, **__):
            # First call raises OSError (select_works becomes False)
            if call_count[0] == 0:
                call_count[0] += 1
                raise OSError("Not a socket")
            return ([], [], [])

        def mock_read_eof(*_, **__):
            return b""  # EOF

        with (
            mock.patch("select.select", side_effect=mock_select_raises_oserror),
            mock.patch("os.read", side_effect=mock_read_eof),
        ):
            # Should handle OSError and continue with select_works=False
            splitter._drain_pty(1, sys.stdout, [])

    def test_drain_pty_select_works_false_branch(self) -> None:
        """When _try_select_read returns (False, False), select_works becomes False."""
        from bake.ui.run.splitter import OutputSplitter

        splitter = OutputSplitter(stream=True, capture=True)

        # Make _try_select_read return (False, False) first (OSError on select)
        # Then make os.read return EOF on direct read attempt

        def mock_select_oserror(*_, **__):
            # select.select raises OSError, causing _try_select_read to return (False, False)
            raise OSError("Not a socket")

        def mock_read_eof(*_, **__):
            return b""  # EOF

        with (
            mock.patch("select.select", side_effect=mock_select_oserror),
            mock.patch("os.read", side_effect=mock_read_eof),
        ):
            splitter._drain_pty(1, sys.stdout, [])


class TestKeyboardInterrupt:
    """Tests for KeyboardInterrupt handling during command execution."""

    def test_ctrl_c_with_stream_true_kills_process_tree(self) -> None:
        """Test that KeyboardInterrupt during run() with stream=True calls _kill_process_tree."""
        mock_proc = mock.Mock(spec=subprocess.Popen)
        mock_proc.wait.side_effect = KeyboardInterrupt()
        mock_proc.pid = 12345
        mock_proc.stdout = 1
        mock_proc.stderr = 2
        mock_proc.returncode = None

        with (
            mock.patch.object(main.subprocess, "Popen", return_value=mock_proc),
            mock.patch.object(main, "_kill_process_tree") as mock_kill,
        ):
            with pytest.raises(KeyboardInterrupt):
                run(["echo", "test"], stream=True, capture_output=True, echo=False)

            mock_kill.assert_called_once_with(mock_proc)

    def test_ctrl_c_with_stream_false_kills_process_tree(self) -> None:
        """Test that KeyboardInterrupt during run() with stream=False
        waits for proc and re-raises."""
        mock_proc = mock.Mock(spec=subprocess.Popen, stdout=mock.Mock())
        mock_proc.communicate.side_effect = KeyboardInterrupt()
        mock_proc.pid = 12345
        mock_proc.wait.return_value = None
        mock_proc.returncode = None

        with (
            mock.patch.object(main.subprocess, "Popen", return_value=mock_proc),
            mock.patch.object(main, "_kill_process_tree") as mock_kill,
        ):
            with pytest.raises(KeyboardInterrupt):
                run(["echo", "test"], stream=False, capture_output=True, echo=False)

            mock_kill.assert_called_once_with(mock_proc)
            mock_proc.wait.assert_called_once()

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    @pytest.mark.parametrize(
        "options",
        ["stream=True", "capture_output=True", "stream=False, capture_output=True"],
    )
    def test_ctrl_c_kills_the_command_and_its_helpers(self, tmp_path: Path, options: str) -> None:
        code, ended = signal_bake_while_it_runs(signal.SIGINT, f"run(COMMAND, {options})", tmp_path)

        # Python ends itself by SIGINT after an uncaught KeyboardInterrupt
        assert (code, ended) == (-signal.SIGINT, [True, True])

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    @pytest.mark.parametrize("capture_output", [False, True])
    def test_a_second_ctrl_c_leaves_the_command_its_cleanup(
        self, tmp_path: Path, capture_output: bool
    ) -> None:
        ready, stopping, cleaned = (tmp_path / name for name in ("ready", "stopping", "cleaned"))
        script = (
            f"trap 'touch {stopping}; sleep 1; touch {cleaned}; exit 0' TERM; "
            f"touch {ready}; sleep 20 & wait"
        )

        def interrupt_twice() -> None:
            for reached in (ready, stopping):
                if wait_until(reached.exists):
                    os.kill(os.getpid(), signal.SIGINT)

        interrupter = threading.Thread(target=interrupt_twice, daemon=True)
        interrupter.start()
        with pytest.raises(KeyboardInterrupt):
            run(["sh", "-c", script], stream=True, capture_output=capture_output, echo=False)
        interrupter.join(timeout=20)

        assert cleaned.exists()

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    def test_ctrl_c_while_a_timed_out_command_is_killed_is_kept(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        kill = main._kill_process_tree
        ctrl_c = threading.Timer(0.3, lambda: os.kill(os.getpid(), signal.SIGINT))

        def kill_and_interrupt(proc: subprocess.Popen[bytes], once: InterruptOnce) -> None:
            ctrl_c.start()
            kill(proc, once)

        monkeypatch.setattr(main, "_kill_process_tree", kill_and_interrupt)
        ignores_sigterm = ["sh", "-c", "trap '' TERM; sleep 8 & sleep 8"]

        started = time.monotonic()

        with pytest.raises(KeyboardInterrupt):
            run(ignores_sigterm, timeout=0.3, stream=False, capture_output=True, echo=False)

        ctrl_c.join()
        # the kill gives a command 5 seconds to end by itself, unless a signal comes
        assert time.monotonic() - started < 4


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
class TestSigterm:
    @pytest.mark.parametrize(
        "options",
        ["capture_output=True", "echo=False", "stream=False, capture_output=True"],
    )
    def test_sigterm_kills_the_command_and_its_helpers(self, tmp_path: Path, options: str) -> None:
        code, ended = sigterm_bake_while_it_runs(f"run(COMMAND, {options})", tmp_path)

        assert (code, ended) == (143, [True, True])

    def test_sigterm_during_a_collapsed_command_kills_it_and_its_helpers(
        self, tmp_path: Path
    ) -> None:
        code, ended = sigterm_bake_while_it_runs("run(COMMAND, collapse=True)", tmp_path)

        assert (code, ended) == (143, [True, True])

    def test_sigterm_ends_an_interactive_command_alone(self, tmp_path: Path) -> None:
        code, ended = sigterm_bake_while_it_runs("run(COMMAND, interactive=True)", tmp_path)

        # the helper shares bake's process group, so only the command is signalled
        assert (code, ended) == (143, [True, False])

    def test_an_unsplit_command_is_killed_before_the_interrupt_goes_on(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen, pid=12345, returncode=None, stdout=mock.Mock())
        mock_proc.communicate.side_effect = SigtermInterrupt()

        with (
            mock.patch.object(main.subprocess, "Popen", return_value=mock_proc),
            mock.patch.object(main, "_kill_process_tree") as mock_kill,
            pytest.raises(SigtermInterrupt),
        ):
            run(["echo", "test"], stream=False, capture_output=True, echo=False)

        mock_kill.assert_called_once_with(mock_proc)

    def test_an_interactive_command_that_ignores_sigterm_is_killed(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen, pid=12345, returncode=None)
        mock_proc.wait.side_effect = [
            SigtermInterrupt(),
            subprocess.TimeoutExpired("test", 5),
            None,
        ]

        with (
            mock.patch.object(main.subprocess, "Popen", return_value=mock_proc),
            mock.patch("os.killpg") as mock_killpg,
            pytest.raises(SigtermInterrupt),
        ):
            run(["echo", "test"], interactive=True, echo=False)

        mock_proc.terminate.assert_called_once_with()
        mock_proc.kill.assert_called_once_with()
        mock_killpg.assert_not_called()

    def test_sigterm_while_a_kill_waits_is_raised_after_the_sigkill(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen, pid=12345)
        mock_proc.poll.return_value = None
        mock_proc.wait.side_effect = SigtermInterrupt()

        with (
            mock.patch("os.getpgid", return_value=12345),
            mock.patch("os.killpg") as mock_killpg,
            pytest.raises(SigtermInterrupt),
        ):
            main._kill_process_tree(mock_proc)

        assert mock_killpg.call_args_list == [
            mock.call(12345, signal.SIGTERM),
            mock.call(12345, signal.SIGKILL),
        ]

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    @pytest.mark.parametrize(
        ("signum", "ends_with"),
        [(signal.SIGINT, KeyboardInterrupt), (signal.SIGTERM, SystemExit)],
    )
    def test_a_signal_before_the_command_is_set_up_starts_no_command(
        self,
        signum: signal.Signals,
        ends_with: type[BaseException],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        look_up = main.current_sigterm_handler

        def signalled_look_up() -> object:
            # the last moment at which no handler holds the signal back
            handler = look_up()
            signal.raise_signal(signum)
            return handler

        monkeypatch.setattr(main, "current_sigterm_handler", signalled_look_up)
        started = tmp_path / "started"

        with pytest.raises(ends_with), sigterm_interrupts():
            run(["touch", str(started)], capture_output=True, echo=False)

        assert not started.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
class TestSecondSignal:
    @pytest.mark.parametrize(
        ("first", "second", "ends_with"),
        [
            pytest.param(signal.SIGINT, signal.SIGINT, KeyboardInterrupt, id="int int"),
            pytest.param(signal.SIGINT, signal.SIGTERM, SystemExit, id="int term"),
            pytest.param(signal.SIGTERM, signal.SIGINT, SystemExit, id="term int"),
        ],
    )
    @pytest.mark.parametrize(
        ("wait", "start"),
        [
            pytest.param(
                "_wait_no_reap",
                lambda cmd: run(cmd, stream=True, capture_output=True, echo=False),
                id="split",
            ),
            pytest.param(
                "_communicate",
                lambda cmd: run(cmd, stream=False, capture_output=True, echo=False),
                id="unsplit",
            ),
            pytest.param(
                "_wait_in_slices",
                lambda cmd: main._run_collapsed(cmd, False, None, True, on_line=lambda _: None),
                id="collapsed",
            ),
        ],
    )
    def test_a_second_signal_at_any_point_after_the_first_cannot_skip_the_kill(
        self,
        wait: str,
        start: Callable[[list[str]], object],
        first: signal.Signals,
        second: signal.Signals,
        ends_with: type[BaseException],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        spawned: list[subprocess.Popen[bytes]] = []
        events_left = 0

        def signal_again(_frame: object, _event: str, _arg: object) -> None:
            nonlocal events_left
            events_left -= 1
            if events_left == 0:
                signal.raise_signal(second)

        def receive_first(
            waited: subprocess.Popen[bytes] | types.MethodType, *args: object
        ) -> None:
            # `_wait_in_slices` takes the method `proc.wait`, the other waits take `proc`
            proc = waited.__self__ if isinstance(waited, types.MethodType) else waited
            assert isinstance(proc, subprocess.Popen)
            spawned.append(proc)
            once = args[-1]
            assert isinstance(once, InterruptOnce)
            signal.raise_signal(first)
            sys.setprofile(signal_again)
            once.raise_recorded()

        monkeypatch.setattr(main, wait, receive_first)

        # the kill starts within the first events after the signal
        for events_before_second in range(1, 61):
            events_left = events_before_second
            with pytest.raises(ends_with) as raised, sigterm_interrupts():
                try:
                    start(["sleep", "20"])
                finally:
                    sys.setprofile(None)
            proc = spawned.pop()
            returncode = proc.returncode
            proc.kill()
            proc.wait()

            assert events_left <= 0
            assert returncode == -signal.SIGTERM, events_before_second
            assert getattr(raised.value, "code", 143) == 143

    def test_ctrl_c_on_entry_to_the_sigterm_handler_keeps_exit_code_143(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def interrupt_the_handler(frame: types.FrameType, event: str, _arg: object) -> None:
            if event == "call" and frame.f_code.co_name == "__call__":
                sys.setprofile(None)
                # as Python delivers it: with the frame it interrupted
                on_sigint = signal.getsignal(signal.SIGINT)
                assert callable(on_sigint)
                on_sigint(signal.SIGINT, frame)

        def receive_sigterm(*_args: object) -> None:
            handler = signal.getsignal(signal.SIGTERM)
            assert callable(handler)
            sys.setprofile(interrupt_the_handler)
            handler(signal.SIGTERM, None)

        monkeypatch.setattr(main, "_wait_no_reap", receive_sigterm)

        with pytest.raises((SystemExit, KeyboardInterrupt)) as raised, sigterm_interrupts():
            run(["sleep", "20"], stream=True, capture_output=True, echo=False)

        assert getattr(raised.value, "code", None) == 143

    @pytest.mark.parametrize(
        "start",
        [
            pytest.param(lambda cmd: run(cmd, capture_output=True, echo=False), id="pty"),
            pytest.param(lambda cmd: run(cmd, echo=False), id="pipe"),
            pytest.param(
                lambda cmd: run(cmd, stream=False, capture_output=True, echo=False), id="unsplit"
            ),
            pytest.param(
                lambda cmd: main._run_collapsed(cmd, False, None, True, on_line=lambda _: None),
                id="collapsed",
            ),
        ],
    )
    def test_ctrl_c_during_the_spawn_kills_the_command(
        self, start: Callable[[list[str]], object], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        spawned: list[subprocess.Popen[Any]] = []
        popen = subprocess.Popen

        def spawn(*args: Any, **kwargs: Any) -> subprocess.Popen[Any]:
            spawned.append(popen(*args, **kwargs))
            signal.raise_signal(signal.SIGINT)
            signal.raise_signal(signal.SIGINT)
            return spawned[0]

        monkeypatch.setattr(main.subprocess, "Popen", spawn)

        try:
            with pytest.raises(KeyboardInterrupt):
                start(["sleep", "20"])
        finally:
            [proc] = spawned
            returncode = proc.returncode
            proc.kill()
            proc.wait()

        assert returncode == -signal.SIGTERM


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(
    "start",
    [
        pytest.param(lambda cmd: run(cmd, capture_output=True, echo=False), id="pty"),
        pytest.param(lambda cmd: run(cmd, echo=False), id="pipe"),
        pytest.param(
            lambda cmd: run(cmd, stream=False, capture_output=True, echo=False), id="unsplit"
        ),
        pytest.param(
            lambda cmd: main._run_collapsed(cmd, False, None, True, on_line=lambda _: None),
            id="collapsed",
        ),
        pytest.param(lambda cmd: run(cmd, interactive=True, echo=False), id="interactive"),
    ],
)
class TestIgnoredSigint:
    def test_it_stays_ignored_for_bake_and_the_command(
        self, start: Callable[[list[str]], object], tmp_path: Path
    ) -> None:
        seen = tmp_path / "seen"
        script = (
            "import os, pathlib, signal\n"
            "os.kill(os.getppid(), signal.SIGINT)\n"
            "ignored = signal.getsignal(signal.SIGINT) == signal.SIG_IGN\n"
            f"pathlib.Path({str(seen)!r}).write_text(str(ignored))\n"
        )
        signal.signal(signal.SIGINT, signal.SIG_IGN)

        try:
            start([sys.executable, "-c", script])
        except KeyboardInterrupt:
            pytest.fail("an ignored Ctrl-C ended the run")

        assert seen.read_text() == "True"
        assert signal.getsignal(signal.SIGINT) == signal.SIG_IGN

    def test_sigterm_still_ends_the_command(
        self, start: Callable[[list[str]], object], tmp_path: Path
    ) -> None:
        pid = tmp_path / "pid"
        script = f"echo $$ > {pid}; kill -TERM $PPID; exec sleep 20"
        signal.signal(signal.SIGINT, signal.SIG_IGN)

        with pytest.raises(SystemExit) as raised, sigterm_interrupts():
            start(["sh", "-c", script])

        assert raised.value.code == 143
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    def test_sigterm_during_the_spawn_ends_the_command(
        self, start: Callable[[list[str]], object], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        spawned: list[subprocess.Popen[Any]] = []
        popen = subprocess.Popen

        def spawn(*args: Any, **kwargs: Any) -> subprocess.Popen[Any]:
            spawned.append(popen(*args, **kwargs))
            signal.raise_signal(signal.SIGTERM)
            return spawned[0]

        monkeypatch.setattr(main.subprocess, "Popen", spawn)
        signal.signal(signal.SIGINT, signal.SIG_IGN)

        try:
            with pytest.raises(SystemExit) as raised, sigterm_interrupts():
                start(["sleep", "20"])
        finally:
            [proc] = spawned
            returncode = proc.returncode
            proc.kill()
            proc.wait()

        assert raised.value.code == 143
        assert returncode == -signal.SIGTERM


def _interrupt_then_raise(error: Exception) -> None:
    signal.raise_signal(signal.SIGINT)
    raise error


class TestSigintGuard:
    @pytest.mark.usefixtures("default_sigint")
    def test_sigint_guard_raises_in_place_of_the_handler_before(self) -> None:
        handler = mock.Mock()
        signal.signal(signal.SIGINT, handler)

        with pytest.raises(KeyboardInterrupt), main._sigint_guard():
            signal.raise_signal(signal.SIGINT)

        assert signal.getsignal(signal.SIGINT) is handler
        handler.assert_not_called()

    @pytest.mark.usefixtures("default_sigint")
    def test_ctrl_c_during_a_spawn_that_fails_wins_over_the_spawn_error(self) -> None:
        error = FileNotFoundError("no such command")

        with pytest.raises(KeyboardInterrupt) as raised, main._sigint_guard():
            # no wait runs before the error, so only the end of the guard can raise the signal
            _interrupt_then_raise(error)

        assert raised.value.__context__ is error

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    def test_a_later_ctrl_c_does_not_replace_the_sigterm_on_its_way_out(self) -> None:
        with (
            pytest.raises(SystemExit),
            sigterm_interrupts(),
            pytest.raises(KeyboardInterrupt) as raised,
            main._sigint_guard() as once,
        ):
            signal.raise_signal(signal.SIGTERM)
            signal.raise_signal(signal.SIGINT)
            once.raise_recorded()

        assert isinstance(raised.value, SigtermInterrupt)

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    def test_a_sigterm_after_the_guard_raises_at_once(self) -> None:
        went_on: list[bool] = []

        with pytest.raises(SystemExit), sigterm_interrupts():
            with main._sigint_guard():
                pass
            signal.raise_signal(signal.SIGTERM)
            went_on.append(True)

        assert went_on == []

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    def test_a_sigterm_after_an_inner_guard_is_recorded_by_the_outer_one(self) -> None:
        went_on: list[bool] = []

        with pytest.raises(SystemExit), sigterm_interrupts(), main._sigint_guard() as outer:
            with main._sigint_guard():
                pass
            signal.raise_signal(signal.SIGTERM)
            went_on.append(True)
            with pytest.raises(SigtermInterrupt):
                outer.raise_recorded()

        assert went_on == [True]

    def test_sigint_guard_restores_old_handler(self) -> None:
        old_handler = mock.Mock()
        call_order = []

        def mock_signal_fn(sig, handler):
            call_order.append(("install", sig, handler))
            return old_handler

        with mock.patch.object(main, "signal") as mock_signal:
            mock_signal.SIGINT = signal.SIGINT
            mock_signal.signal.side_effect = mock_signal_fn

            with main._sigint_guard():
                pass

        assert call_order[0][0] == "install"
        assert call_order[1][0] == "install"
        assert call_order[1][2] is old_handler

    def test_sigint_guard_restores_handler_on_exception(self) -> None:
        old_handler = mock.Mock()

        with mock.patch.object(main, "signal") as mock_signal:
            mock_signal.signal.return_value = old_handler

            with pytest.raises(RuntimeError), main._sigint_guard():
                raise RuntimeError("test")

            last_call = mock_signal.signal.call_args_list[-1]
            assert last_call[0][1] is old_handler


class TestKillProcessTree:
    def test_returns_early_if_process_already_dead(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen)
        mock_proc.poll.return_value = 0

        main._kill_process_tree(mock_proc)

        mock_proc.kill.assert_not_called()

    def test_windows_uses_taskkill(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen)
        mock_proc.poll.return_value = None
        mock_proc.pid = 12345

        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("subprocess.run") as mock_run,
        ):
            main._kill_process_tree(mock_proc)

            mock_run.assert_called_once_with(
                ["taskkill", "/F", "/T", "/PID", "12345"],
                capture_output=True,
                timeout=5,
            )
        mock_proc.kill.assert_not_called()

    @pytest.mark.skipif(sys.platform == "win32", reason="Unix-only")
    def test_unix_sends_sigterm_then_sigkill(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen)
        mock_proc.poll.return_value = None
        mock_proc.pid = 12345
        mock_proc.wait.side_effect = subprocess.TimeoutExpired("cmd", 5)

        with (
            mock.patch("os.getpgid", return_value=12345),
            mock.patch("os.killpg") as mock_killpg,
        ):
            main._kill_process_tree(mock_proc)

            assert mock_killpg.call_count == 2
            mock_killpg.assert_any_call(12345, signal.SIGTERM)
            mock_killpg.assert_any_call(12345, signal.SIGKILL)

    @pytest.mark.skipif(sys.platform == "win32", reason="Unix-only")
    def test_unix_no_sigkill_if_process_exits_gracefully(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen)
        mock_proc.poll.return_value = None
        mock_proc.pid = 12345
        mock_proc.wait.return_value = 0

        with (
            mock.patch("os.getpgid", return_value=12345),
            mock.patch("os.killpg") as mock_killpg,
        ):
            main._kill_process_tree(mock_proc)

            mock_killpg.assert_called_once_with(12345, signal.SIGTERM)

    @pytest.mark.skipif(sys.platform == "win32", reason="Unix-only")
    def test_unix_second_ctrl_c_escalates_to_sigkill(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen)
        mock_proc.poll.return_value = None
        mock_proc.pid = 12345
        mock_proc.wait.side_effect = KeyboardInterrupt()

        with (
            mock.patch("os.getpgid", return_value=12345),
            mock.patch("os.killpg") as mock_killpg,
        ):
            main._kill_process_tree(mock_proc)

            assert mock_killpg.call_count == 2
            mock_killpg.assert_any_call(12345, signal.SIGTERM)
            mock_killpg.assert_any_call(12345, signal.SIGKILL)

    @pytest.mark.skipif(sys.platform == "win32", reason="Unix-only")
    def test_unix_fallback_to_proc_kill_on_permission_error(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen)
        mock_proc.poll.return_value = None
        mock_proc.pid = 12345

        with mock.patch("os.getpgid", side_effect=ProcessLookupError):
            main._kill_process_tree(mock_proc)
            mock_proc.kill.assert_called_once()

    @pytest.mark.skipif(sys.platform == "win32", reason="Unix-only")
    def test_unix_sigkill_fallback_on_permission_error(self) -> None:
        mock_proc = mock.Mock(spec=subprocess.Popen)
        mock_proc.poll.return_value = None
        mock_proc.pid = 12345
        mock_proc.wait.side_effect = subprocess.TimeoutExpired("cmd", 5)

        def killpg_side_effect(pgid, sig):
            _ = pgid
            if sig == signal.SIGKILL:
                raise PermissionError("not allowed")

        with (
            mock.patch("os.getpgid", return_value=12345),
            mock.patch("os.killpg", side_effect=killpg_side_effect),
        ):
            main._kill_process_tree(mock_proc)
            mock_proc.kill.assert_called_once()


class TestRedact:
    """redact=True keeps secret argv/output out of DEBUG logs."""

    SECRET = "SECRETVALUE-do-not-log-123"

    def _logged(self, caplog: pytest.LogCaptureFixture) -> str:
        # message text + all record extras (caplog.text misses extras)
        return "\n".join(
            [r.getMessage() for r in caplog.records]
            + [str(v) for r in caplog.records for v in vars(r).values()]
        )

    def test_secrets_absent_from_debug_logs(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.DEBUG, logger="bake.ui.run.main"):
            result = main.run(
                ["echo", self.SECRET],
                stream=False,
                capture_output=True,
                check=False,
                echo=False,
                redact=True,
            )
        assert result.stdout is not None and self.SECRET in result.stdout  # caller gets value
        logged = self._logged(caplog)
        assert self.SECRET not in logged
        assert "<redacted>" in logged
        # censor-all: not even the binary name survives (env-prefixed shell
        # form `VAR=secret cmd` puts the secret in the first token)
        assert "echo" not in logged

    def test_failure_generic_error_without_output_dump(
        self, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture
    ) -> None:
        script = f'echo "{self.SECRET}"; exit 3'
        with (
            caplog.at_level(logging.DEBUG, logger="bake.ui.run.main"),
            pytest.raises(typer.Exit),
        ):
            main.run(script, stream=False, capture_output=True, check=True, echo=False, redact=True)
        captured = capsys.readouterr()
        assert self.SECRET not in captured.out + captured.err
        assert self.SECRET not in self._logged(caplog)

    def test_without_redact_debug_logs_carry_full_detail(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger="bake.ui.run.main"):
            main.run(
                ["echo", self.SECRET],
                stream=False,
                capture_output=True,
                check=False,
                echo=False,
            )
        assert self.SECRET in self._logged(caplog)

    def test_redact_with_explicit_echo_cmd_shows_it_verbatim(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        # caller-provided echo_cmd wins as-is (they vouch it's secret-free);
        # auto-masking is only the fallback when echo_cmd is None
        with caplog.at_level(logging.DEBUG, logger="bake.ui.run.main"):
            result = main.run(
                ["echo", self.SECRET],
                stream=False,
                capture_output=True,
                check=False,
                echo=False,
                redact=True,
                echo_cmd="fnox get ***",
            )
        assert self.SECRET not in self._logged(caplog)
        assert "fnox get ***" in self._logged(caplog)
        assert "<redacted>" not in self._logged(caplog)
        _ = result

    def test_dry_run_debug_log_redacted_too(self, caplog: pytest.LogCaptureFixture) -> None:
        # dry-run used to recompute the display from the raw argv, bypassing
        # _redacted_cmd — the [dry-run] DEBUG line leaked the full command
        with caplog.at_level(logging.DEBUG, logger="bake.ui.run.main"):
            main.run(
                ["echo", self.SECRET],
                dry_run=True,
                echo=False,
                redact=True,
            )
        logged = self._logged(caplog)
        assert self.SECRET not in logged
        assert "<redacted>" in logged


class TestInput:
    SECRET = "SECRETVALUE-do-not-log-123"
    READ_STDIN = (sys.executable, "-c", "import sys; print(ascii(sys.stdin.buffer.read()))")

    def test_input_reaches_whole_a_command_that_reads_it_late(self) -> None:
        read_late = "import sys, time; time.sleep(0.5); print(len(sys.stdin.read()))"

        result = run(
            [sys.executable, "-c", read_late],
            input="x" * 1_000_000,
            stream=False,
            capture_output=True,
            echo=False,
        )

        assert result.stdout is not None
        assert result.stdout.strip() == "1000000"

    @pytest.mark.parametrize(
        ("value", "received"),
        [
            ("", "b''"),
            ("-dash 'single' \"double\"", "b'-dash \\'single\\' \"double\"'"),
            ("one\ntwo\r\n", "b'one\\ntwo\\r\\n'"),
            ("\u00e9", "b'\\xc3\\xa9'"),
        ],
        ids=["empty", "quotes", "lines", "non-ascii"],
    )
    def test_the_command_reads_it_unchanged(self, value: str, received: str) -> None:
        result = main.run(
            self.READ_STDIN, input=value, stream=False, capture_output=True, echo=False
        )
        assert result.stdout is not None
        assert result.stdout.strip() == received

    # the command ends at once, and its helper reads the input later
    LEAVE_A_READER = (
        "import subprocess, sys; print('left', flush=True); "
        "subprocess.Popen([sys.executable, '-c', {helper!r}], "
        "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"
    )

    def test_input_reaches_whole_a_helper_that_reads_it_after_the_command(
        self, tmp_path: Path
    ) -> None:
        received = tmp_path / "received"
        helper = (
            "import pathlib, sys, time; time.sleep(0.5); size = len(sys.stdin.read()); "
            f"new = pathlib.Path({str(received)!r} + '.new'); new.write_text(str(size)); "
            f"new.replace({str(received)!r})"
        )
        command = [sys.executable, "-c", self.LEAVE_A_READER.format(helper=helper)]
        # in a process of its own: bake must not exit before the input is written
        script = (
            "from bake.ui import run\n"
            f"run({command!r}, input='x' * 1_000_000, stream=False, capture_output=True)\n"
        )

        subprocess.run([sys.executable, "-c", script], check=True, timeout=60)

        assert wait_until(received.exists)
        assert received.read_text() == "1000000"

    def test_a_timeout_while_a_helper_has_yet_to_read_the_input(self, tmp_path: Path) -> None:
        stop = tmp_path / "stop"
        helper = (
            "import os, time\n"
            "for _ in range(600):\n"
            f"    if os.path.exists({str(stop)!r}): break\n"
            "    time.sleep(0.05)"
        )
        command = [sys.executable, "-c", self.LEAVE_A_READER.format(helper=helper)]

        try:
            with pytest.raises(subprocess.TimeoutExpired) as raised:
                # long enough for a slow Windows runner to start the command and its helper
                main._run_without_split(
                    command, False, None, capture_output=True, input="x" * 1_000_000, timeout=5
                )
        finally:
            stop.touch()

        assert raised.value.timeout == 5
        assert raised.value.stdout is not None
        assert raised.value.stdout.strip() == b"left"

    def test_a_large_value_for_a_command_that_never_reads_it(self) -> None:
        result = main.run(
            (sys.executable, "-c", ""),
            input="x" * 1_000_000,
            stream=False,
            capture_output=True,
            echo=False,
            timeout=60,
        )
        assert result.returncode == 0

    @pytest.mark.parametrize("options", [{}, {"dry_run": True}], ids=["failure", "dry-run"])
    @pytest.mark.parametrize("redact", [True, False])
    def test_it_is_never_shown_or_logged(
        self,
        caplog: pytest.LogCaptureFixture,
        capfd: pytest.CaptureFixture[str],
        redact: bool,
        options: dict[str, Any],
    ) -> None:
        command = (sys.executable, "-c", "import sys; sys.stdin.read(); sys.exit(3)")
        with (
            caplog.at_level(logging.DEBUG),
            contextlib.nullcontext() if options else pytest.raises(typer.Exit),
        ):
            main.run(
                command,
                input=self.SECRET,
                stream=False,
                capture_output=True,
                redact=redact,
                **options,
            )
        assert caplog.records
        assert self.SECRET not in str([vars(record) for record in caplog.records])
        captured = capfd.readouterr()
        assert self.SECRET not in captured.out + captured.err

    @pytest.mark.parametrize(
        ("options", "message"),
        [
            ({"stream": True, "capture_output": True}, "stream=False"),
            ({"interactive": True}, "stream=False"),
            ({"stream": False, "capture_output": True, "stdin": subprocess.DEVNULL}, "stdin"),
        ],
        ids=["stream", "interactive", "stdin"],
    )
    def test_it_is_refused_where_it_cannot_be_fed(
        self, options: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message) as caught:
            main.run(self.READ_STDIN, input=self.SECRET, **options)
        assert self.SECRET not in str(caught.value)


class TestRunLines:
    def test_hands_merged_lines_in_written_order_and_returns_exit_code(
        self, tmp_path: Path
    ) -> None:
        lines: list[str] = []

        code = main.run_lines(
            "echo out; echo err >&2; printf 'cr\\r\\n'; pwd; exit 3",
            on_line=lines.append,
            cwd=tmp_path,
        )

        assert code == 3
        assert lines == ["out", "err", "cr", str(tmp_path.resolve())]

    def test_hands_the_process_to_on_start_before_any_line(self) -> None:
        seen: list[object] = []

        code = main.run_lines("echo hi", on_line=seen.append, on_start=seen.append)

        assert code == 0
        assert isinstance(seen[0], subprocess.Popen)
        assert seen[1:] == ["hi"]

    def test_kills_the_command_when_the_line_handler_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        killed: list[subprocess.Popen] = []

        def _kill(proc: subprocess.Popen) -> None:
            killed.append(proc)
            proc.kill()

        monkeypatch.setattr(main, "_kill_process_tree", _kill)

        def _boom(_line: str) -> None:
            raise RuntimeError("stop")

        with pytest.raises(RuntimeError, match="stop"):
            main.run_lines("echo hi; sleep 30", on_line=_boom)

        (proc,) = killed
        assert proc.returncode is not None


class TestRunRelayed:
    def test_child_writes_to_a_terminal_and_bake_relays_it(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        cmd = [sys.executable, "-c", "import sys; print(sys.stdout.isatty()); sys.exit(3)"]

        code = main.run_relayed(cmd, on_first_output=lambda: None)

        assert code == 3
        assert capfd.readouterr().out.strip() == "True"

    def test_hook_runs_once_before_the_first_output(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        def _mark() -> None:
            sys.stdout.buffer.write(b"<first>")
            sys.stdout.buffer.flush()

        main.run_relayed("echo out; echo err >&2; echo again", on_first_output=_mark)

        captured = capfd.readouterr()
        assert (captured.out + captured.err).count("<first>") == 1
        assert captured.out.startswith("<first>")

    def test_hook_never_runs_for_a_quiet_command(self) -> None:
        calls: list[None] = []

        code = main.run_relayed("true", on_first_output=lambda: calls.append(None))

        assert code == 0
        assert calls == []


class TestFailedCommandResultLine:
    FAIL = f"{MARKS.fail} "

    def _err(self, capfd: pytest.CaptureFixture[str]) -> list[str]:
        return [line for line in strip_ansi(capfd.readouterr().err).splitlines() if line]

    def test_pass_ends_with_result_line(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()

        run(["true"], capture_output=True)

        err = self._err(capfd)
        assert err[0] == f"{MARKS.cmd} true"
        assert re.fullmatch(rf"{MARKS.ok} true  \d+\.\ds", err[1])
        assert len(err) == 2

    def test_check_false_failure_ends_with_result_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        result = run("exit 3", check=False)

        assert result.returncode == 3
        assert re.fullmatch(rf"{MARKS.fail} exit 3  exit 3  \d+\.\ds", self._err(capfd)[-1])

    @pytest.mark.parametrize("cmd", ["true", "exit 3"])
    def test_echo_false_prints_nothing_without_check(
        self, capfd: pytest.CaptureFixture[str], cmd: str
    ) -> None:
        _ = capfd.readouterr()

        run(cmd, echo=False, check=False)

        assert self._err(capfd) == []

    def test_dry_run_prints_only_the_command_line(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()

        run("exit 3", dry_run=True)

        assert self._err(capfd) == [f"{MARKS.cmd} exit 3"]

    def test_long_command_is_cut_in_result_line(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()
        cmd = "echo " + "x" * 200

        run(cmd)

        result = self._err(capfd)[-1]
        assert result.startswith(f"{MARKS.ok} echo xxx")
        assert MARKS.ellipsis in result
        assert len(result) < 100

    def test_streamed_failure_ends_with_result_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit) as exc_info:
            run("echo boom; exit 3", capture_output=True)

        assert exc_info.value.exit_code == 3
        err = self._err(capfd)
        assert err[0] == f"{MARKS.cmd} echo boom; exit 3"
        assert re.fullmatch(rf"{MARKS.fail} echo boom; exit 3  exit 3  \d+\.\ds", err[-1])

    def test_captured_failure_ends_with_result_line_after_its_output(
        self, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # under `bake test` FORCE_COLOR makes the console interactive: a slow run drew two frames
        monkeypatch.setattr(main.console.err, "is_interactive", False)
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit) as exc_info:
            run("echo boom; exit 3", stream=False, capture_output=True)

        assert exc_info.value.exit_code == 3
        err = self._err(capfd)
        assert re.fullmatch(rf"{MARKS.fail} echo boom; exit 3  exit 3  \d+\.\ds", err[1])
        assert err[2:] == [f"  {MARKS.gutter} boom"]

    def test_captured_failure_without_output_prints_only_result_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit) as exc_info:
            run("exit 42", stream=False, capture_output=True, echo=False)

        assert exc_info.value.exit_code == 42
        err = self._err(capfd)
        assert len(err) == 1
        assert re.fullmatch(rf"{MARKS.fail} exit 42  exit 42  \d+\.\ds", err[0])

    def test_redacted_failure_shows_redacted_command(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit):
            run("echo SECRET-123; exit 2", capture_output=True, stream=False, redact=True)

        err = self._err(capfd)
        assert "SECRET-123" not in "\n".join(err)
        assert re.fullmatch(rf"{MARKS.fail} <redacted>  exit 2  \d+\.\ds", err[-1])

    def test_multi_line_script_shows_its_first_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit):
            run("echo one\nexit 4", capture_output=True, echo=False)

        err = self._err(capfd)
        assert re.fullmatch(
            rf"{MARKS.fail} echo one {re.escape(MARKS.ellipsis)}  exit 4  \d+\.\ds", err[-1]
        )

    @pytest.mark.parametrize(("redact", "shown"), [(False, "#!/bin/sh …"), (True, "<redacted>")])
    def test_shebang_script_shows_the_script_not_its_temp_file(
        self, capfd: pytest.CaptureFixture[str], redact: bool, shown: str
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit):
            run("#!/bin/sh\nexit 5", capture_output=True, echo=False, redact=redact)

        shown = shown.replace("…", MARKS.ellipsis)
        assert re.fullmatch(
            rf"{MARKS.fail} {re.escape(shown)}  exit 5  \d+\.\ds", self._err(capfd)[-1]
        )


class _FakeLive:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def start(self) -> None:
        self.events.append("spin")

    def stop(self) -> None:
        self.events.append("stop")


class TestRunSpinner:
    @pytest.fixture
    def spin(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        events: list[str] = []
        monkeypatch.setattr(main, "_can_spin", lambda: True)
        monkeypatch.setattr(main.console.err, "is_interactive", True)
        monkeypatch.setattr(main, "_make_live", lambda _frame: _FakeLive(events))
        return events

    def _err(self, capfd: pytest.CaptureFixture[str]) -> list[str]:
        return [line for line in strip_ansi(capfd.readouterr().err).splitlines() if line]

    def test_quiet_command_ends_as_one_result_line(
        self, spin: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("true")

        assert spin[0] == "spin"
        err = self._err(capfd)
        assert len(err) == 1
        assert re.fullmatch(rf"{MARKS.ok} true  \d+\.\ds", err[0])

    def test_first_output_replaces_spinner_with_command_line(
        self, spin: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("echo hello")

        assert spin[:2] == ["spin", "stop"]
        captured = capfd.readouterr()
        err = [line for line in strip_ansi(captured.err).splitlines() if line]
        assert err[0] == f"{MARKS.cmd} echo hello"
        assert re.fullmatch(rf"{MARKS.ok} echo hello  \d+\.\ds", err[-1])
        assert "hello" in captured.out

    def test_captured_command_spins_without_command_line(
        self, spin: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit):
            run("echo boom; exit 3", stream=False, capture_output=True)

        assert spin[0] == "spin"
        err = self._err(capfd)
        assert re.fullmatch(rf"{MARKS.fail} echo boom; exit 3  exit 3  \d+\.\ds", err[0])
        assert err[1:] == [f"  {MARKS.gutter} boom"]

    def test_echo_false_never_spins(
        self, spin: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("true", echo=False)

        assert spin == []
        assert self._err(capfd) == []


class _WindowLive(_FakeLive):
    # renders the frame as the live area stops, while the entry still runs
    def __init__(self, events: list[str], frame: Any) -> None:
        super().__init__(events)
        self.frame = frame

    def stop(self) -> None:
        buf = io.StringIO()
        Console(file=buf, width=80, height=24, color_system=None).print(self.frame)
        self.events.append(buf.getvalue())
        super().stop()


class TestRunCollapse:
    @pytest.fixture
    def live(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        events: list[str] = []
        # collapse needs a live area only, not the pty relay of the spinner
        monkeypatch.setattr(main, "_can_spin", lambda: False)
        monkeypatch.setattr(main.console.err, "is_interactive", True)
        monkeypatch.setattr(main, "_make_live", lambda frame: _WindowLive(events, frame))
        return events

    def _err(self, capfd: pytest.CaptureFixture[str]) -> list[str]:
        return [line for line in strip_ansi(capfd.readouterr().err).splitlines() if line]

    def test_pass_leaves_only_the_result_line(
        self, live: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("echo one; echo two", collapse=True)

        assert live[0] == "spin"
        captured = capfd.readouterr()
        err = [line for line in strip_ansi(captured.err).splitlines() if line]
        assert len(err) == 1
        assert re.fullmatch(rf"{MARKS.ok} echo one; echo two  \d+\.\ds", err[0])
        assert "one" not in captured.out

    def test_output_lines_reach_the_window_while_it_runs(
        self, live: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("echo one; echo two >&2", collapse=True)

        window = live[1].splitlines()[1:]
        assert sorted(window) == [f"  {MARKS.gutter} one", f"  {MARKS.gutter} two"]

    @pytest.mark.usefixtures("live")
    def test_failure_leaves_the_result_line_and_full_output(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()
        cmd = "for i in $(seq 1 12); do echo line $i; done; echo boom >&2; exit 3"

        with pytest.raises(typer.Exit) as exc_info:
            run(cmd, collapse=True)

        assert exc_info.value.exit_code == 3
        err = self._err(capfd)
        assert err[0].startswith(f"{MARKS.fail} for i in")
        assert re.search(r"  exit 3  \d+\.\ds$", err[0])
        assert sorted(err[1:]) == sorted(
            [f"  {MARKS.gutter} line {i}" for i in range(1, 13)] + [f"  {MARKS.gutter} boom"]
        )

    def test_failure_is_shown_even_with_echo_false_and_check_false(
        self, live: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        result = run("echo boom; exit 2", collapse=True, echo=False, check=False)

        assert result.returncode == 2
        assert live == []
        err = self._err(capfd)
        assert re.fullmatch(rf"{MARKS.fail} echo boom; exit 2  exit 2  \d+\.\ds", err[0])
        assert err[1:] == [f"  {MARKS.gutter} boom"]

    def test_pass_with_echo_false_prints_nothing(
        self, live: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("echo hello", collapse=True, echo=False)

        assert live == []
        assert self._err(capfd) == []

    @pytest.mark.usefixtures("live")
    def test_redacted_failure_prints_the_result_line_only(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit):
            run("echo SECRET-123; exit 2", collapse=True, redact=True)

        err = self._err(capfd)
        assert re.fullmatch(rf"{MARKS.fail} <redacted>  exit 2  \d+\.\ds", "\n".join(err))

    @pytest.mark.usefixtures("live")
    def test_capture_output_keeps_stdout_and_stderr_apart(self) -> None:
        result = run("echo out; echo err >&2", collapse=True, capture_output=True)

        assert result.stdout == "out\n"
        assert result.stderr == "err\n"

    @pytest.mark.usefixtures("live")
    def test_without_capture_output_returns_none(self) -> None:
        result = run("echo out", collapse=True)

        assert result.stdout is None
        assert result.stderr is None

    @pytest.mark.usefixtures("live")
    def test_timeout_kills_the_command(self) -> None:
        start = time.monotonic()

        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            run("sleep 5", collapse=True, timeout=0.3)

        assert exc_info.value.timeout == 0.3
        assert time.monotonic() - start < 3

    def test_needs_stream(self) -> None:
        with pytest.raises(ValueError, match="stream=True"):
            run("true", collapse=True, stream=False, capture_output=True)

    def test_without_an_interactive_terminal_streams_as_usual(
        self, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(main.console.err, "is_interactive", False)
        _ = capfd.readouterr()

        run("echo hello", collapse=True)

        captured = capfd.readouterr()
        err = [line for line in strip_ansi(captured.err).splitlines() if line]
        assert err[0] == f"{MARKS.cmd} echo hello"
        assert re.fullmatch(rf"{MARKS.ok} echo hello  \d+\.\ds", err[-1])
        assert "hello" in captured.out


class TestCollapseThroughWrappers:
    def test_run_uv_streams_when_it_collapses(self, monkeypatch: pytest.MonkeyPatch) -> None:
        uv = importlib.import_module("bake.ui.run.uv")
        calls: list[dict] = []
        monkeypatch.setattr(uv, "find_uv_bin", lambda: "uv")
        monkeypatch.setattr(uv, "run", lambda _cmd, **kwargs: calls.append(kwargs))

        uv.run_uv(["sync"], collapse=True)
        uv.run_uv(["sync"])

        assert [c["stream"] for c in calls] == [True, False]

    @pytest.mark.parametrize(("collapse", "echo_cmd"), [(True, "Build"), (False, None)])
    def test_run_script_names_the_window_by_its_title(
        self, monkeypatch: pytest.MonkeyPatch, collapse: bool, echo_cmd: str | None
    ) -> None:
        script = importlib.import_module("bake.ui.run.script")
        calls: list[dict] = []
        monkeypatch.setattr(script, "run", lambda _cmd, **kwargs: calls.append(kwargs))

        script.run_script("Build", "set -e\necho hi", collapse=collapse, echo=False)

        assert calls[0]["echo_cmd"] == echo_cmd


class TestWaitInSlices:
    def test_it_returns_when_the_process_exits(self) -> None:
        proc = subprocess.Popen(["sleep", "0.3"])

        main._wait_in_slices(proc.wait, None, InterruptOnce())

        assert proc.returncode == 0

    def test_it_raises_with_the_given_timeout(self) -> None:
        proc = subprocess.Popen(["sleep", "5"])
        try:
            with pytest.raises(subprocess.TimeoutExpired) as exc_info:
                main._wait_in_slices(proc.wait, 0.25, InterruptOnce())
            assert exc_info.value.timeout == 0.25
        finally:
            proc.kill()
            proc.wait()

    @pytest.mark.parametrize(("capture_output", "seconds"), [(False, 0.005), (True, 0.1)])
    def test_only_a_command_with_no_pipe_to_read_gets_the_short_slices(
        self, capture_output: bool, seconds: float, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        communicate = subprocess.Popen.communicate
        slices: list[float] = []

        def record(proc: subprocess.Popen[bytes], *, timeout: float) -> object:
            slices.append(timeout)
            return communicate(proc, timeout=timeout)

        monkeypatch.setattr(subprocess.Popen, "communicate", record)

        run(["true"], stream=not capture_output, capture_output=capture_output, echo=False)

        assert set(slices) == {seconds}

    def test_join_waits_in_slices_until_the_thread_ends(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        release = threading.Event()
        thread = threading.Thread(target=release.wait, args=(5,))
        thread.start()
        slices: list[float | None] = []
        join = thread.join

        # a timer could free the thread before _join starts waiting, so the first slice frees it
        def join_then_release(timeout: float | None = None) -> None:
            slices.append(timeout)
            release.set()
            join(timeout)

        monkeypatch.setattr(thread, "join", join_then_release)

        main._join(thread, InterruptOnce())

        assert slices[0] == main._WAIT_SLICE
        assert not thread.is_alive()

    def testwait_interruptibly_retries_until_the_wait_ends(self) -> None:
        slices: list[float] = []

        def _wait(timeout: float) -> None:
            slices.append(timeout)
            if len(slices) < 3:
                raise TimeoutError

        main.wait_interruptibly(_wait, InterruptOnce())

        assert slices == [main._WAIT_SLICE] * 3


_TIOCSCTTY = {"darwin": 0x20007461, "linux": 0x540E}.get(sys.platform)
_END = "<<script-ended>>"
# macOS can drop pty output still unread when the child exits, so the child waits to be killed
_HOLD_THE_TERMINAL = (
    f"import atexit, time\natexit.register(lambda: (print({_END!r}, flush=True), time.sleep(30)))\n"
)


def _run_on_a_terminal(script: str, *, ctrl_c_after: bytes | None = None) -> str:
    # bake runs as a session leader on a pty, the way a terminal emulator starts a shell
    request = _TIOCSCTTY
    if request is None:
        pytest.skip(f"no TIOCSCTTY constant for {sys.platform}")
    mfd, sfd = pty.openpty()

    def make_session_leader_with_ctty() -> None:
        os.setsid()
        fcntl.ioctl(sfd, request, 0)

    proc = subprocess.Popen(
        [sys.executable, "-c", _HOLD_THE_TERMINAL + script],
        stdin=sfd,
        stdout=sfd,
        stderr=sfd,
        preexec_fn=make_session_leader_with_ctty,
    )
    os.close(sfd)
    out = b""
    deadline = time.time() + 15
    sent = False
    try:
        while time.time() < deadline:
            readable, _, _ = select.select([mfd], [], [], 0.2)
            if readable:
                try:
                    data = os.read(mfd, 4096)
                except OSError:
                    break
                if not data:
                    break
                out += data
                if _END.encode() in out:
                    break
            if ctrl_c_after is not None and not sent and ctrl_c_after in out:
                os.write(mfd, b"\x03")
                sent = True
            if not readable and proc.poll() is not None:
                break
    finally:
        proc.kill()
        proc.wait()
        os.close(mfd)
    text = strip_ansi(out.decode(errors="replace")).replace("\r", "")
    return text.replace(f"{_END}\n", "")


# `true`, not `:`: a failed redirection on a special builtin exits dash, Ubuntu's sh
_OPENS_TTY = "{ true < /dev/tty; } 2>/dev/null && echo has /dev/tty || echo no /dev/tty"
# the sleeper prints the marker: a ^C landing before the shell execs it can be lost
_READY_THEN_SLEEPS = (
    f"{shlex.quote(sys.executable)} -c "
    "\"import time; print('ready-%d' % 42, flush=True); time.sleep(30)\""
)


class TestInteractive:
    def _err(self, capfd: pytest.CaptureFixture[str]) -> list[str]:
        return [line for line in strip_ansi(capfd.readouterr().err).splitlines() if line]

    def test_command_runs_on_bake_s_own_terminal(self) -> None:
        text = _run_on_a_terminal(
            "from bake.ui import run\n"
            f"run({_OPENS_TTY!r}, interactive=True)\n"
            f"run({_OPENS_TTY!r}, echo=False)\n"
        )

        lines = text.splitlines()
        assert lines[0] == f"{MARKS.cmd} {_OPENS_TTY}"
        assert lines[1] == "has /dev/tty"
        assert re.fullmatch(rf"{MARKS.ok} .+  \d+\.\ds", lines[2])
        assert lines[3:] == ["no /dev/tty"]  # the default path still leaves the command without one

    @pytest.mark.usefixtures("default_sigint")
    def test_ctrl_c_reaches_the_command_and_ends_bake_with_keyboard_interrupt(self) -> None:
        text = _run_on_a_terminal(
            "import os\n"
            "from bake.ui import run\n"
            "try:\n"
            f"    run({_READY_THEN_SLEEPS!r}, interactive=True)\n"
            "except KeyboardInterrupt:\n"
            "    try:\n"
            "        os.waitpid(-1, os.WNOHANG)\n"
            "        print('child left behind')\n"
            "    except ChildProcessError:\n"
            "        print('interrupted, no child')\n",
            ctrl_c_after=b"ready-42",
        )

        assert "interrupted, no child" in text

    def test_pass_and_fail_print_the_command_and_result_lines(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("echo hi", interactive=True)
        result = run("exit 3", interactive=True, check=False)

        assert result.returncode == 3
        assert result.stdout is None
        err = self._err(capfd)
        assert err[0] == f"{MARKS.cmd} echo hi"
        assert re.fullmatch(rf"{MARKS.ok} echo hi  \d+\.\ds", err[1])
        assert err[2] == f"{MARKS.cmd} exit 3"
        assert re.fullmatch(rf"{MARKS.fail} exit 3  exit 3  \d+\.\ds", err[3])

    def test_check_raises_on_failure(self) -> None:
        with pytest.raises(typer.Exit) as exc_info:
            run("exit 3", interactive=True, echo=False)

        assert exc_info.value.exit_code == 3

    def test_no_spinner_while_the_command_owns_the_terminal(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        events: list[str] = []
        monkeypatch.setattr(main, "_can_spin", lambda: True)
        monkeypatch.setattr(main.console.err, "is_interactive", True)
        monkeypatch.setattr(main, "_make_live", lambda _frame: _FakeLive(events))

        run("true", interactive=True)

        assert events == []

    def test_dry_run_prints_the_command_only(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()

        result = run("exit 3", interactive=True, dry_run=True)

        assert result.returncode == 0
        assert self._err(capfd) == [f"{MARKS.cmd} exit 3"]

    @pytest.mark.parametrize(
        "kwargs",
        [{"capture_output": True}, {"stream": False}, {"collapse": True}, {"redact": True}],
    )
    def test_options_that_read_the_output_raise(self, kwargs: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="interactive"):
            run("true", interactive=True, **kwargs)

    def test_command_exiting_130_raises_keyboard_interrupt(self) -> None:
        with pytest.raises(KeyboardInterrupt):
            run("exit 130", interactive=True)

    @pytest.mark.usefixtures("default_sigint")
    def test_command_keeps_the_default_ctrl_c_handling(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run(
            [sys.executable, "-c", "import signal; print(signal.getsignal(signal.SIGINT))"],
            interactive=True,
        )

        assert "default_int_handler" in capfd.readouterr().out

    def test_timeout_kills_the_command(self) -> None:
        start = time.monotonic()

        with pytest.raises(subprocess.TimeoutExpired):
            run("sleep 5", interactive=True, timeout=0.3)

        assert time.monotonic() - start < 3

    # lost its output after ^C once on a macOS runner, cause not reproduced locally
    @flaky_on_macos_ci()
    @pytest.mark.usefixtures("default_sigint")
    def test_ctrl_c_is_kept_until_the_command_ends_even_when_it_exits_1(self) -> None:
        cmd = "trap 'kill $!; exit 1' INT; echo ready-$((40 + 2)); sleep 30 & wait"
        text = _run_on_a_terminal(
            "from bake.ui import run\n"
            "try:\n"
            f"    run({cmd!r}, interactive=True)\n"
            "except KeyboardInterrupt:\n"
            "    print('interrupted')\n",
            ctrl_c_after=b"ready-42",
        )

        assert "interrupted" in text

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    def test_ctrl_c_during_a_command_that_exits_0_raises_keyboard_interrupt(self) -> None:
        handler = signal.getsignal(signal.SIGINT)

        with pytest.raises(KeyboardInterrupt):
            run(f"kill -INT {os.getpid()}", interactive=True)

        assert signal.getsignal(signal.SIGINT) is handler

    def test_runs_outside_the_main_thread_without_touching_signals(self) -> None:
        results: list[int] = []
        thread = threading.Thread(
            target=lambda: results.append(run("true", interactive=True, echo=False).returncode)
        )
        thread.start()
        thread.join()

        assert results == [0]


class TestNestedBake:
    # a child prints whether it was marked nested, read from its real environment
    SHOW: ClassVar[list[str]] = [
        sys.executable,
        "-c",
        "import os; print(os.environ.get('_BAKE_NESTED', 'top'))",
    ]

    @pytest.fixture(autouse=True)
    def top_level(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("_BAKE_NESTED", raising=False)
        monkeypatch.setattr(main.bake_settings, "bake_nested", False)

    def captured(self, **kwargs: Any) -> str:
        result = run(self.SHOW, capture_output=True, echo=False, **kwargs)
        assert result.stdout is not None
        return result.stdout.strip()

    def test_a_command_whose_output_bake_holds_is_nested(self) -> None:
        lines: list[str] = []
        main.run_lines(self.SHOW, on_line=lines.append)
        assert lines == ["1"]
        assert self.captured() == "1"

    def test_a_streamed_command_at_the_top_level_is_not_nested(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        run(self.SHOW, echo=False)
        assert capfd.readouterr().out.strip() == "top"

    def test_a_streamed_command_inside_a_step_is_nested(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        with run_step("outer"):
            run(self.SHOW, echo=False)
        assert "1" in capfd.readouterr().out.splitlines()

    def test_a_nested_bake_passes_it_on_even_to_a_streamed_command(
        self, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(main.bake_settings, "bake_nested", True)
        run(self.SHOW, echo=False)
        assert capfd.readouterr().out.strip() == "1"

    def test_the_caller_env_can_take_it_off(self) -> None:
        lines: list[str] = []
        main.run_lines(self.SHOW, on_line=lines.append, env={"_BAKE_NESTED": None})
        assert lines == ["top"]


class TestDanglingOutputLine:
    DANGLING: ClassVar[list[str]] = ["sh", "-c", r"printf 'last line\n\033[0m'"]

    @pytest.fixture
    def github_actions(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(main.bake_settings, "github_actions", True)
        monkeypatch.setattr(main.bake_settings, "bake_nested", False)

    @pytest.mark.usefixtures("github_actions")
    def test_github_actions_ends_a_quiet_commands_dangling_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        run(self.DANGLING, echo=False)
        assert capfd.readouterr().out == "last line\n\x1b[0m\n"

    @pytest.mark.usefixtures("github_actions")
    def test_github_actions_adds_nothing_after_a_finished_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        run(["sh", "-c", r"printf 'last line\n'"], echo=False)
        assert capfd.readouterr().out == "last line\n"

    def test_a_streamed_capture_ends_the_dangling_line_but_keeps_the_capture(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        result = run(["sh", "-c", "printf 50%%"], echo=False, capture_output=True)
        assert result.stdout == "50%"
        assert capfd.readouterr().out == "50%\n"
