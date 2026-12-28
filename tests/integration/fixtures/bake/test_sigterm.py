import subprocess
import sys
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("no fork on Windows", allow_module_level=True)

FORK_IN_A_COMMAND = """
import hashlib, multiprocessing, os, time
from bake.utils._sigterm import sigterm_interrupts

def spin_in_c(ready):
    ready.set()
    hashlib.pbkdf2_hmac("sha256", b"x", b"y", 40_000_000)

def sleep(ready):
    ready.set()
    time.sleep(20)

fork = multiprocessing.get_context("fork")
with sigterm_interrupts():
    with fork.Pool(2) as pool:
        print(pool.map(abs, [-1, -2]))
    for target in (sleep, spin_in_c):
        ready = fork.Event()
        child = fork.Process(target=target, args=(ready,))
        child.start()
        try:
            assert ready.wait(20)
            child.terminate()
            child.join(2)
            print(target.__name__, child.exitcode)
        finally:
            child.kill()
            child.join()
"""


FORK_WHILE_RECORDING = FORK_IN_A_COMMAND.replace(
    "bake.utils._sigterm import sigterm_interrupts", "bake.ui.run.stopping import Asks"
).replace("with sigterm_interrupts():", "asks = Asks()\nasks.open()\nif True:")


@pytest.mark.parametrize(
    "source", [FORK_IN_A_COMMAND, FORK_WHILE_RECORDING], ids=["command", "recorder"]
)
def test_sigterm_ends_a_forked_child_as_it_would_without_bake(tmp_path: Path, source: str) -> None:
    script = tmp_path / "fork_in_a_command.py"
    script.write_text(source, encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-W", "ignore::DeprecationWarning", str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["[1, 2]", "sleep -15", "spin_in_c -15"]
    assert result.stderr == ""
