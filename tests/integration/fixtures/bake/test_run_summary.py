import os
import shutil
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path

import pytest

from bake.utils.constants import DEFAULT_FILE_NAME

if sys.platform == "win32":
    pytest.skip("POSIX pipes", allow_module_level=True)

BAKEFILE = Path(__file__).parents[3] / "utils" / "bakefiles" / "run_summary.py"
BAKE = [sys.executable, "-c", "from bake.cli.bake.main import main; main()"]


@contextmanager
def _bake_on_a_full_pipe(
    command: str, here: Path
) -> Generator[tuple[subprocess.Popen[bytes], int]]:
    shutil.copy(BAKEFILE, here / DEFAULT_FILE_NAME)
    reader, writer = os.pipe()
    os.set_blocking(writer, False)
    with suppress(BlockingIOError):
        while True:
            os.write(writer, b"x")
    os.set_blocking(writer, True)
    with subprocess.Popen(
        [*BAKE, command], cwd=here, stdout=subprocess.DEVNULL, stderr=writer
    ) as program:
        os.close(writer)
        try:
            yield program, reader
        finally:
            program.kill()
            os.close(reader)


@pytest.mark.parametrize(
    ("command", "code"), [("interrupt", 130), ("terminate", 143), ("terminate-caught", 143)]
)
def test_a_stopped_bake_does_not_wait_for_a_pipe_that_nobody_reads(
    command: str, code: int, tmp_path: Path
) -> None:
    with _bake_on_a_full_pipe(command, tmp_path) as (program, _):
        assert program.wait(timeout=30) == code


# `less` reads on only when you scroll
def test_a_bake_that_was_not_stopped_waits_for_a_pipe_whose_reader_pauses(tmp_path: Path) -> None:
    with _bake_on_a_full_pipe("inner", tmp_path) as (program, reader):
        with pytest.raises(subprocess.TimeoutExpired):
            program.wait(timeout=5)
        with open(reader, "rb", closefd=False) as pipe:
            assert pipe.read().decode().endswith("inner entry\n")
        assert program.wait(timeout=30) == 0


def test_a_bake_that_caught_a_sigterm_prints_its_summary_to_a_reader(tmp_path: Path) -> None:
    shutil.copy(BAKEFILE, tmp_path / DEFAULT_FILE_NAME)

    result = subprocess.run(
        [*BAKE, "terminate-caught"], cwd=tmp_path, capture_output=True, timeout=60, check=False
    )

    assert result.returncode == 143
    assert result.stderr.decode().endswith("caught entry\n")
