import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

from bake.ui.look import MARKS
from bake.utils.constants import DEFAULT_FILE_NAME
from tests.utils.bakefiles.run_summary import fill

if sys.platform == "win32":
    pytest.skip("POSIX pipes", allow_module_level=True)

BAKEFILE = Path(__file__).parents[3] / "utils" / "bakefiles" / "run_summary.py"
BAKE = [sys.executable, "-c", "from bake.cli.bake.main import main; main()"]
# the limit keeps a hook that calls itself again from starting thousands of threads
COUNTS_THREAD_ERRORS = """
import atexit, threading
from bake.cli.bake.main import main
print_error, calls = threading.excepthook, []
def count(args):
    calls.append(args)
    if len(calls) < 5:
        print_error(args)
threading.excepthook = count
atexit.register(lambda: print("calls", len(calls)))
main()
"""
PRINTS_LATE_BESIDE_A_STUCK_STDOUT = """
import sys, threading, time
from bake.cli.bake.main import main
from bake.ui.run.output import unlocked
print_error = threading.excepthook
def print_late(args):
    time.sleep(0.3)
    print_error(args)
threading.excepthook = print_late
threading.Thread(target=lambda: unlocked(sys.stdout).write("x"), daemon=True).start()
# longer than a stopped bake waits for a stuck stream
time.sleep(1.1)
main()
"""


@pytest.fixture(autouse=True)
def no_forced_traceback_colour(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PY_COLORS", raising=False)


@contextmanager
def _bake_on_a_full_pipe(
    command: str, here: Path, *, is_filled_by_command: bool = False
) -> Generator[tuple[subprocess.Popen[bytes], int]]:
    shutil.copy(BAKEFILE, here / DEFAULT_FILE_NAME)
    reader, writer = os.pipe()
    env = os.environ | {"FILLS_STDERR": "1"} if is_filled_by_command else None
    if not is_filled_by_command:
        fill(writer)
    with subprocess.Popen(
        [*BAKE, *command.split()], cwd=here, env=env, stdout=subprocess.PIPE, stderr=writer
    ) as program:
        os.close(writer)
        time_limit = threading.Timer(60, program.kill)
        time_limit.start()
        try:
            yield program, reader
        finally:
            time_limit.cancel()
            program.kill()
            os.close(reader)


@pytest.mark.parametrize(
    ("command", "code"),
    [
        ("interrupt", 130),
        ("terminate", 143),
        ("terminate-caught", 143),
        ("terminate-caught-crash", 143),
        ("stop-in-thread INT", 130),
        ("stop-in-thread TERM", 143),
    ],
)
def test_a_stopped_bake_does_not_wait_for_a_pipe_that_nobody_reads(
    command: str, code: int, tmp_path: Path
) -> None:
    with _bake_on_a_full_pipe(command, tmp_path) as (program, _):
        assert program.wait(timeout=30) == code


def test_a_thread_error_that_nobody_can_read_is_tried_once(tmp_path: Path) -> None:
    shutil.copy(BAKEFILE, tmp_path / DEFAULT_FILE_NAME)
    reader, writer = os.pipe()
    os.close(reader)
    try:
        result = subprocess.run(
            [sys.executable, "-c", COUNTS_THREAD_ERRORS, "stop-in-thread", "TERM"],
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=writer,
            timeout=30,
        )
    finally:
        os.close(writer)

    assert result.stdout.split()[-2:] == [b"calls", b"1"]


def test_a_stuck_stdout_costs_no_thread_error_on_stderr(tmp_path: Path) -> None:
    shutil.copy(BAKEFILE, tmp_path / DEFAULT_FILE_NAME)
    reader, writer = os.pipe()
    fill(writer)
    try:
        result = subprocess.run(
            [sys.executable, "-c", PRINTS_LATE_BESIDE_A_STUCK_STDOUT, "stop-in-thread", "TERM"],
            cwd=tmp_path,
            stdout=writer,
            stderr=subprocess.PIPE,
            timeout=30,
        )
    finally:
        os.close(writer)
        os.close(reader)

    assert result.returncode == 143
    assert result.stderr.endswith(b"\nKeyboardInterrupt\n")


def test_a_step_that_caught_a_sigterm_ends_past_a_pipe_that_nobody_reads(tmp_path: Path) -> None:
    command = "terminate-caught-in-step"
    with _bake_on_a_full_pipe(command, tmp_path, is_filled_by_command=True) as (program, _):
        assert program.wait(timeout=30) == 143


# `less` reads on only when you scroll
@pytest.mark.parametrize(
    ("command", "code", "end"),
    [
        ("inner", 0, f"\n{MARKS.ok} inner entry\n"),
        ("crash", 1, f"RuntimeError: crash boom\n\n{MARKS.start} crash entry\n"),
        ("leave-in-thread", 0, "\nKeyboardInterrupt\n"),
    ],
)
def test_a_bake_that_was_not_stopped_waits_for_a_pipe_whose_reader_pauses(
    command: str, code: int, end: str, tmp_path: Path
) -> None:
    with _bake_on_a_full_pipe(command, tmp_path) as (program, reader):
        assert program.stdout is not None
        assert program.stdout.readline().decode() == f"{command} body\n"
        with pytest.raises(subprocess.TimeoutExpired):
            program.wait(timeout=2)
        with open(reader, "rb", closefd=False) as pipe:
            assert pipe.read().decode().endswith(end)
        assert program.wait(timeout=30) == code


@pytest.mark.parametrize(
    ("command", "end"),
    [
        ("terminate-caught", f"\n{MARKS.start} caught entry\n"),
        (
            "terminate-caught-crash",
            f"RuntimeError: crash boom\n\n{MARKS.start} caught entry\n",
        ),
        (
            "terminate-caught-in-step",
            rf"\n{MARKS.ok} a step +[\d.]+s\n\n{MARKS.start} caught entry\n",
        ),
        (
            "-c terminate-caught inner",
            f"{MARKS.cmd} bake terminate-caught\n\n{MARKS.start} caught entry\n",
        ),
    ],
)
def test_a_bake_that_caught_a_sigterm_prints_the_rest_to_a_reader(
    command: str, end: str, tmp_path: Path
) -> None:
    shutil.copy(BAKEFILE, tmp_path / DEFAULT_FILE_NAME)

    result = subprocess.run(
        [*BAKE, *command.split()], cwd=tmp_path, capture_output=True, timeout=60, check=False
    )

    assert result.returncode == 143
    assert result.stdout == b""
    assert re.search(rf"{end}\Z", result.stderr.decode())


def test_a_crash_with_a_closed_stderr_ends_in_a_system_exit(tmp_path: Path) -> None:
    shutil.copy(BAKEFILE, tmp_path / DEFAULT_FILE_NAME)
    program = """
from bake.cli.bake.main import main
try:
    main()
except SystemExit as error:
    print("exit", error.code)
"""

    result = subprocess.run(
        ["/bin/sh", "-c", 'exec "$@" 2>&-', "sh", sys.executable, "-c", program, "crash"],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        timeout=60,
        check=False,
    )

    assert result.stdout.decode() == "crash body\nexit 1\n"
