import contextlib
import fcntl
import importlib
import io
import logging
import os
import pty
import re
import select
import shlex
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

import pytest
from loguru import logger
from rich.console import Console

from bake.ui import console, run, run_script
from bake.ui.logger import (
    capsys_to_logs,
    capsys_to_logs_pretty,
    capture_to_logs,
    capture_to_logs_pretty,
    setup_logging,
)
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import RunError, core, main, output, stopping, window
from bake.ui.run.core import Command, Display, End
from bake.ui.run.result import HIDDEN_OUTPUT
from bake.ui.run.step import step as run_step
from bake.utils._sigterm import sigterm_interrupts
from bake.utils.settings import bake_settings
from tests.unit.bake.ui.run.time_out import time_out_once
from tests.utils.interrupt import (
    ctrl_c_once,
    has_ended,
    signal_bake_while_it_runs,
    sigterm_bake_while_it_runs,
    wait_until,
)
from tests.utils.misc import flaky_on_macos_ci
from tests.utils.relay import run_collapsed
from tests.utils.terminal import on_a_terminal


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


def test_run_with_elapsed_time_in_logs(capfd: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    run(["echo", "test"])

    logs = capsys_to_logs(capfd)
    done_log = next(log for log in logs if "[done]" in log["message"])
    assert "elapsed_seconds" in done_log
    assert done_log["elapsed_seconds"] >= 0


def test_run_capture_omitted_returns_none_stdout_stderr() -> None:
    result = run(["echo", "hello"])

    assert result.returncode == 0
    assert result.stdout is None
    assert result.stderr is None


@pytest.mark.skipif(sys.platform == "win32", reason="/dev/fd is POSIX-only")
def test_run_failed_spawn_does_not_leak_fds() -> None:
    def fd_count() -> int:
        return len(os.listdir("/dev/fd"))

    before = fd_count()
    for _ in range(3):
        with contextlib.suppress(FileNotFoundError):
            run(["bake-nonexistent-cmd-xyz"])

    assert fd_count() == before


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


@pytest.mark.parametrize("code", [0, 3])
def test_a_quiet_command_shows_its_output_only_when_it_fails(
    code: int, capfd: pytest.CaptureFixture[str]
) -> None:
    _ = capfd.readouterr()

    with contextlib.suppress(RunError):
        run(f"echo said; exit {code}", stream=False, echo_cmd="quiet")

    printed = capfd.readouterr()
    assert printed.out == ""
    assert ("said" in printed.err) is (code != 0)


def test_run_returncode_in_logs(capfd: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    _ = capfd.readouterr()

    run(["true"])

    logs = capsys_to_logs(capfd)
    done_log = next(log for log in logs if "[done]" in log["message"])
    assert "returncode" in done_log
    assert done_log["returncode"] == 0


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

    def test_a_capture_keeps_the_colors_a_command_prints(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        cmd = 'printf "\\033[32mGreen\\033[0m\\n"'

        result = run(cmd, capture_output=True, stream=True)

        assert result.stdout == "\033[32mGreen\033[0m\n"
        assert capfd.readouterr().out == result.stdout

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
    with pytest.raises(RunError):
        run(["false"], echo_cmd="failing command", check=True)

    capture = capfd.readouterr()
    logs = capture_to_logs(capture)
    assert any("[error] failing command" in log["message"] for log in logs)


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
        """Test inline environment variables work in a string command.

        Uses Unix-style syntax `VAR=value command` which should work on all
        platforms. On Windows CI, this reproduces the
        `'VAR' is not recognized as a command` error.
        """
        # Test inline env var using Python's os.environ
        cmd = (
            "TEST_VAR=hello_world python -c "
            "\"import os; print(os.environ.get('TEST_VAR', 'NOT_SET'))\""
        )
        result = run(cmd, check=False, echo=False, capture_output=True)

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
        result = run(cmd, check=False, echo=False, capture_output=True)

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
            run("echo test", echo=False)

    def test_sh_exe_not_found_multiline_script(self) -> None:
        """Test that RuntimeError is raised for multi-line scripts when sh.exe not found."""
        # Mock Windows platform and sh.exe not found
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("shutil.which", return_value=None),
            pytest.raises(RuntimeError, match=r"sh\.exe not found"),
        ):
            run("echo line1\necho line2", echo=False)

    @pytest.fixture
    def posix_core(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # the core stops a command by the means of the real system
        platform = sys.platform
        execute = main.execute

        def on_this_system(command: Command, display: Display) -> End:
            with mock.patch("sys.platform", platform):
                return execute(command, display)

        monkeypatch.setattr(main, "execute", on_this_system)

    @pytest.mark.usefixtures("posix_core")
    def test_windows_multiline_script_runs_via_sh(self) -> None:
        """Multi-line script on Windows goes to temp file and runs via sh.exe."""
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("shutil.which", return_value="/bin/sh"),
        ):
            result = run("echo plain-ran\necho done", capture_output=True, echo=False)

        assert result.returncode == 0
        assert "plain-ran" in result.stdout


class TestCheckExitCodeStreamFalse:
    """Tests for _check_exit_code showing output when stream=False.

    When stream=False and check=True, the output should be shown before
    exiting if the command fails, since the user didn't see it in real-time.
    """

    def test_stream_false_shows_stderr_on_failure(self, capfd: pytest.CaptureFixture[str]) -> None:
        """When stream=False and command fails with stderr, show stderr before exit."""
        _ = capfd.readouterr()

        with pytest.raises(RunError) as exc_info:
            run(
                ["ls", "/nonexistent_path_xyz"],
                check=True,
                stream=False,
                echo=False,
                capture_output=True,
            )

        assert exc_info.value.returncode != 0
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

        with pytest.raises(RunError) as exc_info:
            run(cmd, check=True, stream=False, echo=False, capture_output=True)

        assert exc_info.value.returncode == 1
        capture = capfd.readouterr()
        # stdout should be shown since stream=False and no stderr
        assert "output on stdout" in capture.err

    def test_stream_true_does_not_show_duplicate_stderr(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError):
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
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When streaming with timeout and capture_output=True, output is shown before timeout."""
        _ = capfd.readouterr()

        # Command that outputs before sleeping
        said = tmp_path / "said"
        cmd = f'echo "before timeout" && touch {said} && sleep 60'
        timeout = time_out_once(said.exists, monkeypatch)

        with pytest.raises(subprocess.TimeoutExpired):
            run(cmd, timeout=timeout, stream=True, capture_output=True, echo=False)

        capture = capfd.readouterr()
        # Output should have been streamed before timeout
        assert "before timeout" in capture.out

    def test_timeout_expired_carries_partial_stdout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """TimeoutExpired from the split path includes partial stdout captured before the kill."""
        said = tmp_path / "said"
        timeout = time_out_once(said.exists, monkeypatch)

        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            run(
                f'echo "PARTIAL_START" && touch {said} && sleep 60',
                timeout=timeout,
                stream=True,
                capture_output=True,
                echo=False,
            )

        stdout = exc_info.value.stdout
        assert isinstance(stdout, str)
        assert "PARTIAL_START" in stdout

    @pytest.mark.slow
    def test_timeout_expired_carries_partial_stderr(self) -> None:
        """TimeoutExpired from the split path includes partial stderr captured before the kill."""
        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            run(
                'echo "PARTIAL_ERR" >&2 && sleep 10',
                timeout=1.5,
                stream=True,
                capture_output=True,
                echo=False,
            )

        stderr = exc_info.value.stderr
        assert isinstance(stderr, str)
        assert "PARTIAL_ERR" in stderr

    def test_timeout_without_streaming_keeps_the_partial_output_and_the_given_timeout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = tmp_path / "said"
        timeout = time_out_once(said.exists, monkeypatch)

        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            run(
                f'echo "PARTIAL_START" && touch {said} && sleep 60',
                timeout=timeout,
                stream=False,
                capture_output=True,
                echo=False,
            )

        assert exc_info.value.timeout == timeout
        assert exc_info.value.stdout == "PARTIAL_START\n"

    def test_timeout_kills_process(self) -> None:
        """Timed out process is killed (not left running)."""
        import time

        # Use a long-running command
        start = time.perf_counter()

        with pytest.raises(subprocess.TimeoutExpired):
            run("sleep 60", timeout=0.2, stream=True, echo=False)

        elapsed = time.perf_counter() - start

        # If process wasn't killed, this would take ~60 seconds
        assert elapsed < 15, f"Process may not have been killed, elapsed={elapsed}s"


class TestDrainAfterExit:
    def test_grandchild_output_after_exit_is_captured(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(output, "SETTLE_LIMIT", 0.1)
        script = (
            "import subprocess, sys\n"
            "subprocess.Popen([sys.executable, '-c', "
            "\"import time; time.sleep(0.3); print('LATE FROM GRANDCHILD', flush=True)\"])\n"
            "print('main done', flush=True)\n"
        )

        result = run([sys.executable, "-c", script], capture_output=True, stream=True, echo=False)

        assert "main done" in result.stdout
        assert "LATE FROM GRANDCHILD" in result.stdout


class TestKeyboardInterrupt:
    """Tests for KeyboardInterrupt handling during command execution."""

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    @pytest.mark.parametrize(
        "options",
        [
            pytest.param("stream=True", marks=pytest.mark.slow),
            pytest.param("capture_output=True", marks=pytest.mark.slow),
            "stream=True, capture_output=True",
        ],
    )
    def test_ctrl_c_kills_the_command_and_its_helpers(self, tmp_path: Path, options: str) -> None:
        code, ended = signal_bake_while_it_runs(signal.SIGINT, f"run(COMMAND, {options})", tmp_path)

        # Python ends itself by SIGINT after an uncaught KeyboardInterrupt
        assert (code, ended) == (-signal.SIGINT, [True, True])

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    @pytest.mark.parametrize("capture_output", [False, True])
    @pytest.mark.slow
    def test_a_second_ctrl_c_leaves_the_command_its_cleanup(
        self, tmp_path: Path, capture_output: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ready, cleaned = tmp_path / "ready", tmp_path / "cleaned"
        monkeypatch.setattr(stopping, "STEPS_APART", 2)
        # a later signal must not restart the clean-up: the kill comes 4 s after press two
        cleanup = f'trap "" INT TERM; sleep 1; : > {cleaned}; exit 0'
        script = f"trap '{cleanup}' INT TERM; : > {ready}; sleep 20 & wait"

        ctrl_c_once(ready.exists, times=2)
        with pytest.raises(KeyboardInterrupt):
            run(["sh", "-c", script], stream=True, capture_output=capture_output, echo=False)

        assert cleaned.exists()

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    @pytest.mark.slow
    def test_ctrl_c_while_a_timed_out_command_is_killed_is_kept(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stop = core.stop
        ctrl_c = threading.Timer(0.3, lambda: os.kill(os.getpid(), signal.SIGINT))

        def stop_and_interrupt(*args: Any) -> None:
            ctrl_c.start()
            stop(*args)

        monkeypatch.setattr(core, "stop", stop_and_interrupt)
        ignores_signals = ["sh", "-c", "trap '' INT TERM; sleep 8 & sleep 8"]

        started = time.monotonic()

        with pytest.raises(KeyboardInterrupt):
            run(ignores_signals, timeout=1, stream=False, capture_output=True, echo=False)

        ctrl_c.join()
        # the kill gives a command 5 seconds to end by itself, unless a signal comes
        assert time.monotonic() - started < 4.5


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
class TestSigterm:
    @pytest.mark.parametrize(
        "options",
        [
            "capture_output=True",
            pytest.param("echo=False", marks=pytest.mark.slow),
            pytest.param("stream=False, capture_output=True", marks=pytest.mark.slow),
        ],
    )
    def test_sigterm_kills_the_command_and_its_helpers(self, tmp_path: Path, options: str) -> None:
        code, ended = sigterm_bake_while_it_runs(f"run(COMMAND, {options})", tmp_path)

        assert (code, ended) == (143, [True, True])

    @pytest.mark.usefixtures("quick_stops")
    def test_sigterm_ends_the_helper_of_a_collapsed_command(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(stopping, "TERM_AT", 0.1)
        monkeypatch.setattr(stopping, "KILL_AT", 10)
        pids = tmp_path / "pids"
        script = f"sleep 20 & echo $$ $! > {pids}; kill -TERM $PPID; wait"
        started = time.monotonic()

        with pytest.raises(SystemExit) as raised, sigterm_interrupts():
            run_collapsed(["sh", "-c", script])

        assert raised.value.code == 143
        # only SIGTERM can end them this early
        assert time.monotonic() - started < 5
        for pid in pids.read_text().split():
            assert wait_until(lambda pid=int(pid): has_ended(pid), timeout=2)

    @pytest.mark.slow
    def test_sigterm_during_a_collapsed_command_kills_it_and_its_helpers(
        self, tmp_path: Path
    ) -> None:
        code, ended = sigterm_bake_while_it_runs("run(COMMAND, collapse=True)", tmp_path)

        assert (code, ended) == (143, [True, True])

    @pytest.mark.slow
    def test_sigterm_ends_an_interactive_command_alone(self, tmp_path: Path) -> None:
        code, ended = sigterm_bake_while_it_runs("run(COMMAND, interactive=True)", tmp_path)

        # the helper shares bake's process group, so only the command is signalled
        assert (code, ended) == (143, [True, False])

    @pytest.mark.slow
    def test_an_interactive_command_that_ignores_sigterm_is_killed(self, tmp_path: Path) -> None:
        body = """run(["sh", "-c", "trap '' TERM; " + COMMAND[2]], interactive=True)"""

        code, ended = sigterm_bake_while_it_runs(body, tmp_path)

        # the helper shares bake's process group, so only the command is killed
        assert (code, ended) == (143, [True, False])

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
        open_recorder = stopping.recorder.open

        def signalled_open(user: stopping.Asks) -> bool:
            # the last moment at which no handler holds the signal back
            signal.raise_signal(signum)
            return open_recorder(user)

        monkeypatch.setattr(stopping.recorder, "open", signalled_open)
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
    @pytest.mark.slow
    def test_a_second_signal_while_a_stubborn_command_is_stopped_cannot_skip_the_kill(
        self,
        first: signal.Signals,
        second: signal.Signals,
        ends_with: type[BaseException],
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        pid = tmp_path / "pid"
        stop = core.stop
        again = threading.Timer(0.4, lambda: os.kill(os.getpid(), second))

        def stop_and_signal(*args: Any) -> None:
            again.start()
            stop(*args)

        monkeypatch.setattr(core, "stop", stop_and_signal)
        script = f"trap '' INT TERM; echo $$ > {pid}; kill -{first.value} $PPID; exec sleep 20"

        with pytest.raises(ends_with) as raised, sigterm_interrupts():
            run(["sh", "-c", script], capture_output=True, echo=False)

        assert getattr(raised.value, "code", 143) == 143
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    @pytest.mark.parametrize(
        "start",
        [
            pytest.param(
                lambda cmd: run(cmd, stream=True, capture_output=True, echo=False),
                id="shown-capture",
            ),
            pytest.param(lambda cmd: run(cmd, echo=False), id="pipe", marks=pytest.mark.slow),
            pytest.param(
                lambda cmd: run(cmd, stream=False, capture_output=True, echo=False),
                id="unsplit",
                marks=pytest.mark.slow,
            ),
            pytest.param(run_collapsed, id="collapsed"),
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

        assert returncode in (-signal.SIGINT, -signal.SIGTERM)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(
    "start",
    [
        pytest.param(
            lambda cmd: run(cmd, stream=True, capture_output=True, echo=False),
            id="shown-capture",
            marks=pytest.mark.slow,
        ),
        pytest.param(lambda cmd: run(cmd, echo=False), id="pipe"),
        pytest.param(
            lambda cmd: run(cmd, stream=False, capture_output=True, echo=False),
            id="unsplit",
            marks=pytest.mark.slow,
        ),
        pytest.param(run_collapsed, id="collapsed"),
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
            pytest.raises(RunError),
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
        read_late = "import sys, time; time.sleep(0.3); print(len(sys.stdin.read()))"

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
            "import pathlib, sys, time; time.sleep(0.2); size = len(sys.stdin.read()); "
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

    @pytest.mark.slow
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
                run(command, capture_output=True, echo=False, input=b"x" * 1_000_000, timeout=5)
        finally:
            stop.touch()

        assert raised.value.timeout == 5
        assert raised.value.stdout is not None
        assert raised.value.stdout.strip() == "left"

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
            contextlib.nullcontext() if options else pytest.raises(RunError),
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
            ({"interactive": True}, "interactive"),
            ({"stdin": subprocess.DEVNULL}, "stdin"),
        ],
        ids=["interactive", "stdin"],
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

    def test_kills_the_command_when_the_line_handler_raises(self) -> None:
        seen: list[str] = []

        def _boom(line: str) -> None:
            seen.append(line)
            raise RuntimeError("stop")

        with pytest.raises(RuntimeError, match="stop"):
            main.run_lines("echo $$; echo again; exec sleep 30", on_line=_boom)

        [pid] = seen
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid), 0)

    def test_a_sigterm_ends_the_command_and_reaches_the_programs_own_handler(self) -> None:
        seen: list[str] = []

        def _terminated(line: str) -> None:
            seen.append(line)
            signal.raise_signal(signal.SIGTERM)

        before = signal.getsignal(signal.SIGTERM)
        with pytest.raises(SystemExit) as exit_info, sigterm_interrupts():
            main.run_lines("echo $$; exec sleep 30", on_line=_terminated)

        assert exit_info.value.code == 143
        with pytest.raises(ProcessLookupError):
            os.kill(int(seen[0]), 0)
        assert signal.getsignal(signal.SIGTERM) == before

    def test_what_the_line_handler_raises_on_the_last_line_is_raised(self) -> None:
        def _boom(_line: str) -> None:
            raise RuntimeError("stop")

        with pytest.raises(RuntimeError, match="stop"):
            main.run_lines("printf last", on_line=_boom)

    def test_a_missing_command_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            main.run_lines(["no-such-command-xyz"], on_line=print)

    def test_a_helper_left_behind_does_not_hold_it(self) -> None:
        lines: list[str] = []
        started = time.monotonic()

        code = main.run_lines("sleep 6 & echo done", on_line=lines.append)

        assert (code, lines) == (0, ["done"])
        assert time.monotonic() - started < 4

    def test_an_exception_as_it_begins_leaves_no_signal_handler_behind(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = [signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)]
        really_open = stopping.Asks.open

        def _open_and_raise(asks: stopping.Asks) -> None:
            really_open(asks)
            raise TimeoutError("from the caller's signal handler")

        monkeypatch.setattr(stopping.Asks, "open", _open_and_raise)

        with pytest.raises(TimeoutError):
            main.run_lines("echo a", on_line=print)

        after = [signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)]
        assert after == before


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

        with pytest.raises(RunError) as exc_info:
            run("echo boom; exit 3", stream=True, capture_output=True)

        assert exc_info.value.returncode == 3
        err = self._err(capfd)
        assert err[0] == f"{MARKS.cmd} echo boom; exit 3"
        assert re.fullmatch(rf"{MARKS.fail} echo boom; exit 3  exit 3  \d+\.\ds", err[-1])

    def test_captured_failure_ends_with_result_line_after_its_output(
        self, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # under `bake test` FORCE_COLOR makes the console interactive: a slow run drew two frames
        monkeypatch.setattr(console.err, "is_interactive", False)
        _ = capfd.readouterr()

        with pytest.raises(RunError) as exc_info:
            run("echo boom; exit 3", stream=False, capture_output=True)

        assert exc_info.value.returncode == 3
        err = self._err(capfd)
        assert re.fullmatch(rf"{MARKS.fail} echo boom; exit 3  exit 3  \d+\.\ds", err[1])
        assert err[2:] == [f"  {MARKS.gutter} boom"]

    def test_captured_failure_without_output_prints_only_result_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError) as exc_info:
            run("exit 42", stream=False, capture_output=True, echo=False)

        assert exc_info.value.returncode == 42
        err = self._err(capfd)
        assert len(err) == 1
        assert re.fullmatch(rf"{MARKS.fail} exit 42  exit 42  \d+\.\ds", err[0])

    def test_redacted_failure_shows_redacted_command(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError):
            run("echo SECRET-123; exit 2", capture_output=True, stream=False, redact=True)

        err = self._err(capfd)
        assert "SECRET-123" not in "\n".join(err)
        assert re.fullmatch(rf"{MARKS.fail} <redacted>  exit 2  \d+\.\ds", err[1])
        assert err[2:] == [f"  {MARKS.gutter} {HIDDEN_OUTPUT}"]

    def test_multi_line_script_shows_its_first_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError):
            run("echo one\nexit 4", stream=True, capture_output=True, echo=False)

        err = self._err(capfd)
        assert re.fullmatch(
            rf"{MARKS.fail} echo one {re.escape(MARKS.ellipsis)}  exit 4  \d+\.\ds", err[-1]
        )

    @pytest.mark.parametrize("redact", [False, True])
    def test_a_script_shows_its_title_not_its_temp_file(
        self, capfd: pytest.CaptureFixture[str], redact: bool
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError):
            run_script("Build", "#!/bin/sh\nexit 5", capture_output=True, redact=redact)

        assert re.fullmatch(
            rf"{MARKS.fail} Build  exit 5  \d+\.\ds", self._err(capfd)[-2 if redact else -1]
        )


class _FakeLive:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def start(self) -> None:
        self.events.append("spin")

    def stop(self) -> None:
        self.events.append("stop")


class TestNoSpinner:
    @pytest.fixture
    def spin(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        events: list[str] = []
        monkeypatch.setattr(console.err, "is_interactive", True)
        monkeypatch.setattr(window, "_make_live", lambda _frame: _FakeLive(events))
        return events

    def _err(self, capfd: pytest.CaptureFixture[str]) -> list[str]:
        return [line for line in strip_ansi(capfd.readouterr().err).splitlines() if line]

    def test_a_plain_command_without_output_prints_its_two_lines(
        self, spin: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("true")

        assert spin == []
        err = self._err(capfd)
        assert err[0] == f"{MARKS.cmd} true"
        assert re.fullmatch(rf"{MARKS.ok} true  \d+\.\ds", err[1])
        assert len(err) == 2

    def test_the_output_comes_between_the_two_lines(
        self, spin: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("echo hello")

        assert spin == []
        captured = capfd.readouterr()
        err = [line for line in strip_ansi(captured.err).splitlines() if line]
        assert err[0] == f"{MARKS.cmd} echo hello"
        assert re.fullmatch(rf"{MARKS.ok} echo hello  \d+\.\ds", err[-1])
        assert "hello" in captured.out

    def test_a_quiet_capture_that_fails_shows_its_output_after_its_two_lines(
        self, spin: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError):
            run("echo boom; exit 3", stream=False, capture_output=True)

        assert spin == []
        err = self._err(capfd)
        assert err[0] == f"{MARKS.cmd} echo boom; exit 3"
        assert re.fullmatch(rf"{MARKS.fail} echo boom; exit 3  exit 3  \d+\.\ds", err[1])
        assert err[2:] == [f"  {MARKS.gutter} boom"]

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
        monkeypatch.setattr(console.err, "is_interactive", True)
        monkeypatch.setattr(os, "isatty", lambda _fd: True)
        monkeypatch.setattr(window, "_make_live", lambda frame: _WindowLive(events, frame))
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

        with pytest.raises(RunError) as exc_info:
            run(cmd, collapse=True)

        assert exc_info.value.returncode == 3
        err = self._err(capfd)
        assert err[0].startswith(f"{MARKS.fail} for i in")
        assert re.search(r"  exit 3  \d+\.\ds$", err[0])
        assert sorted(err[1:]) == sorted(
            [f"  {MARKS.gutter} line {i}" for i in range(1, 13)] + [f"  {MARKS.gutter} boom"]
        )

    def test_a_stdout_that_is_no_terminal_gets_the_output_without_a_window(
        self, live: list[str], monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(os, "isatty", lambda fd: fd != 1)
        _ = capfd.readouterr()

        run("echo hi", collapse=True)

        assert live == []
        assert capfd.readouterr().out == "hi\n"

    def test_with_echo_false_the_output_is_shown_live_without_a_window(
        self, live: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        result = run("echo boom; exit 2", collapse=True, echo=False, check=False)

        assert result.returncode == 2
        assert live == []
        printed = capfd.readouterr()
        assert (printed.out, printed.err) == ("boom\n", "")

    def test_pass_with_echo_false_prints_nothing(
        self, live: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("echo hello", collapse=True, echo=False)

        assert live == []
        assert self._err(capfd) == []

    @pytest.mark.usefixtures("live")
    def test_it_works_beside_a_capture_without_stream(
        self, live: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        result = run("echo out", collapse=True, capture_output=True)

        assert result.stdout == "out\n"
        assert live
        assert capfd.readouterr().out == ""

    @pytest.mark.usefixtures("live")
    def test_capture_output_keeps_stdout_and_stderr_apart(self) -> None:
        result = run("echo out; echo err >&2", collapse=True, stream=True, capture_output=True)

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

    @pytest.mark.usefixtures("live")
    def test_a_timeout_shows_the_result_line_and_the_output(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cmd = "echo boom; touch said; exec sleep 60"
        timeout = time_out_once((tmp_path / "said").exists, monkeypatch)
        _ = capfd.readouterr()

        with pytest.raises(subprocess.TimeoutExpired):
            run(cmd, collapse=True, timeout=timeout, cwd=tmp_path)

        err = self._err(capfd)
        assert re.fullmatch(rf"{MARKS.fail} {cmd}  timed out  \d+\.\ds", err[0])
        assert err[1:] == [f"  {MARKS.gutter} boom"]

    @pytest.mark.usefixtures("live", "default_sigint")
    def test_a_ctrl_c_is_no_failure_of_the_command(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()

        with pytest.raises(KeyboardInterrupt):
            run(f"echo boom; kill -INT {os.getpid()}; exec sleep 5", collapse=True)

        assert self._err(capfd) == []

    @pytest.mark.usefixtures("live")
    def test_the_live_area_goes_when_a_line_cannot_be_read(
        self, live: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(window, "line_text", mock.Mock(side_effect=ValueError))

        run("echo one", collapse=True)

        assert live[-1] == "stop"

    @pytest.mark.usefixtures("live")
    def test_a_helper_left_behind_does_not_hold_it(self) -> None:
        started = time.monotonic()

        run("sleep 6 & echo done", collapse=True)

        assert time.monotonic() - started < 4

    def test_without_an_interactive_terminal_streams_as_usual(
        self, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(console.err, "is_interactive", False)
        _ = capfd.readouterr()

        run("echo hello", collapse=True)

        captured = capfd.readouterr()
        err = [line for line in strip_ansi(captured.err).splitlines() if line]
        assert err[0] == f"{MARKS.cmd} echo hello"
        assert re.fullmatch(rf"{MARKS.ok} echo hello  \d+\.\ds", err[-1])
        assert "hello" in captured.out


class TestCollapseThroughWrappers:
    def test_run_uv_passes_collapse_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        uv = importlib.import_module("bake.ui.run.uv")
        calls: list[dict] = []
        monkeypatch.setattr(uv, "find_uv_bin", lambda: "uv")
        monkeypatch.setattr(uv, "run", lambda _cmd, **kwargs: calls.append(kwargs))

        uv.run_uv(["sync"], collapse=True)

        assert calls == [{"capture_output": True, "echo_cmd": "uv sync", "collapse": True}]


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
# many short sleeps: Python raises a Ctrl-C that comes just before a sleep only once that sleep ends
_READY_THEN_SLEEPS = (
    f"{shlex.quote(sys.executable)} -c "
    "\"import time; print('ready-%d' % 42, flush=True); [time.sleep(0.1) for _ in range(300)]\""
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

    def test_check_raises_on_failure(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError) as exc_info:
            run("exit 3", interactive=True, echo=False)

        assert exc_info.value.returncode == 3
        [said] = self._err(capfd)
        assert said.startswith(f"{MARKS.fail} exit 3")

    def test_no_spinner_while_the_command_owns_the_terminal(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        events: list[str] = []
        monkeypatch.setattr(console.err, "is_interactive", True)
        monkeypatch.setattr(window, "_make_live", lambda _frame: _FakeLive(events))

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

    def test_code_130_without_a_ctrl_c_is_a_failure(self) -> None:
        with pytest.raises(RunError) as raised:
            run("exit 130", interactive=True)

        assert raised.value.exit_code == 130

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

    def test_a_timeout_ends_with_its_result_line(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()

        with pytest.raises(subprocess.TimeoutExpired):
            run("sleep 5", interactive=True, timeout=0.3)

        assert re.fullmatch(rf"{MARKS.fail} sleep 5  timed out  \d+\.\ds", self._err(capfd)[-1])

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
        monkeypatch.setattr(bake_settings, "bake_nested", False)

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
        monkeypatch.setattr(bake_settings, "bake_nested", True)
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
        monkeypatch.setattr(bake_settings, "github_actions", True)
        monkeypatch.setattr(bake_settings, "bake_nested", False)

    @pytest.mark.usefixtures("github_actions")
    def test_github_actions_adds_nothing_to_a_quiet_commands_dangling_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        run(self.DANGLING, echo=False)
        captured = capfd.readouterr()
        assert (captured.out, captured.err) == ("last line\n\x1b[0m", "")

    @pytest.mark.usefixtures("github_actions")
    def test_github_actions_adds_nothing_after_a_finished_line(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        run(["sh", "-c", r"printf 'last line\n'"], echo=False)
        assert capfd.readouterr().out == "last line\n"

    @pytest.mark.usefixtures("github_actions")
    def test_github_actions_ends_the_dangling_line_of_a_shown_capture(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        result = run(["sh", "-c", "printf 50%%"], echo=False, capture_output=True, stream=True)
        assert result.stdout == "50%"
        captured = capfd.readouterr()
        assert (captured.out, captured.err) == ("50%", "\n")

    @pytest.mark.skipif(sys.platform == "win32", reason="needs a pty")
    def test_a_shown_capture_ends_the_dangling_line_on_a_terminal(self) -> None:
        script = (
            "from bake.ui.run import run\n"
            "cmd = ['sh', '-c', 'printf 50%%']\n"
            "result = run(cmd, echo=False, capture_output=True, stream=True)\n"
            "assert result.stdout == '50%'\n"
        )

        with on_a_terminal(script) as run_of:
            assert run_of.program.wait(20) == 0
            assert wait_until(lambda: b"50%\r\n" in run_of.screen, timeout=5)

    def test_a_shown_capture_adds_nothing_to_a_stdout_that_is_no_terminal(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        result = run(["sh", "-c", "printf 50%%"], echo=False, capture_output=True, stream=True)

        captured = capfd.readouterr()
        assert (result.stdout, captured.out, captured.err) == ("50%", "50%", "")
