import os
import shutil
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

import pytest

from bake.utils.constants import DEFAULT_FILE_NAME

BAKEFILE = Path(__file__).parents[3] / "utils" / "bakefiles" / "run_summary.py"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX pipes")
@pytest.mark.parametrize(("command", "code"), [("interrupt", 130), ("terminate", 143)])
def test_a_stopped_bake_does_not_wait_for_a_pipe_that_nobody_reads(
    command: str, code: int, tmp_path: Path
) -> None:
    shutil.copy(BAKEFILE, tmp_path / DEFAULT_FILE_NAME)
    reader, writer = os.pipe()
    os.set_blocking(writer, False)
    with suppress(BlockingIOError):
        while True:
            os.write(writer, b"x")
    os.set_blocking(writer, True)
    bake = [sys.executable, "-c", "from bake.cli.bake.main import main; main()"]
    with subprocess.Popen(
        [*bake, command], cwd=tmp_path, stdout=subprocess.DEVNULL, stderr=writer
    ) as program:
        os.close(writer)
        try:
            assert program.wait(timeout=30) == code
        finally:
            program.kill()
            os.close(reader)
