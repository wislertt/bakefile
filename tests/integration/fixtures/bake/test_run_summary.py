import os
import shutil
import subprocess
import sys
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
        try:
            yield program, reader
        finally:
            program.kill()
            os.close(reader)


@pytest.mark.parametrize(
    ("command", "code"),
    [
        ("interrupt", 130),
        ("terminate", 143),
        ("terminate-caught", 143),
        ("terminate-caught-crash", 143),
    ],
)
def test_a_stopped_bake_does_not_wait_for_a_pipe_that_nobody_reads(
    command: str, code: int, tmp_path: Path
) -> None:
    with _bake_on_a_full_pipe(command, tmp_path) as (program, _):
        assert program.wait(timeout=30) == code


@pytest.mark.parametrize(
    ("command", "body"),
    [("-c terminate-caught inner", "inner body\n"), ("terminate-caught-in-step", "")],
)
def test_a_bake_that_caught_a_sigterm_goes_on_past_a_pipe_that_nobody_reads(
    command: str, body: str, tmp_path: Path
) -> None:
    with _bake_on_a_full_pipe(command, tmp_path, is_filled_by_command=True) as (program, _):
        assert program.wait(timeout=30) == 143
        assert program.stdout is not None
        assert program.stdout.read().decode() == body


# `less` reads on only when you scroll
@pytest.mark.parametrize(
    ("command", "code", "end"),
    [
        ("inner", 0, f"\n{MARKS.ok} inner entry\n"),
        ("crash", 1, f"RuntimeError: crash boom\n\n{MARKS.start} crash entry\n"),
    ],
)
def test_a_bake_that_was_not_stopped_waits_for_a_pipe_whose_reader_pauses(
    command: str, code: int, end: str, tmp_path: Path
) -> None:
    with _bake_on_a_full_pipe(command, tmp_path) as (program, reader):
        assert program.stdout is not None
        assert program.stdout.readline().decode() == f"{command} body\n"
        with pytest.raises(subprocess.TimeoutExpired):
            program.wait(timeout=4)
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
        # the end row ends with its time
        ("terminate-caught-in-step", f"s\n\n{MARKS.start} caught entry\n"),
        (
            "-c terminate-caught inner",
            f"{MARKS.cmd} bake inner\n\n{MARKS.start} caught entry\n{MARKS.ok} inner entry\n",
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
    assert result.stderr.decode().endswith(end)
