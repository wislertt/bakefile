import os
import subprocess
import sys
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX shells", allow_module_level=True)

from tests.utils.interrupt import wait_until
from tests.utils.terminal import on_an_unread_terminal

CLOSED = {"stdout": ">&-", "stderr": "2>&-", "both": ">&- 2>&-"}
CALLS = {
    "plain": "",
    "quiet": "stream=False",
    "captured": "capture_output=True",
    "shown": "capture_output=True, stream=True",
    "collapsed": "collapse=True",
    "redacted": "redact=True",
    "fed": "capture_output=True, stream=True, input='fed'",
}
REPLACE = """
import sys
class Bare:
    def write(self, text): return len(text)
    def flush(self): pass
class Gone(Bare):
    encoding = "utf-8"
    def isatty(self): raise ValueError("I/O operation on closed file")
def closed():
    file = open("/dev/null", "w")
    file.close()
    return file
"""
OBJECTS = {"bare": "Bare()", "raises": "Gone()", "closed": "closed()", "none": "None"}

# told through a file: the streams may be closed
ASK = """
from pathlib import Path
import subprocess
from bake import run
said = []
for code in 0, 3:
    try:
        done = run(f"cat; echo out; echo err >&2; exit {{code}}", {options})
    except subprocess.CalledProcessError as error:
        done = error
    said.append((done.returncode, done.stdout))
Path({told!r}).write_text(repr(said))
"""


def _ask(
    here: Path, options: str, *, before: str = "", redirect: str = ""
) -> tuple[list[tuple[int, str | None]], "subprocess.CompletedProcess[str]"]:
    told = here / "told"
    if "input" not in options:
        options = f"{options}, stdin=subprocess.DEVNULL".lstrip(", ")
    code = before + ASK.format(options=options, told=str(told))
    done = subprocess.run(
        ["/bin/sh", "-c", f'exec "$0" -c "$1" {redirect}', sys.executable, code],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert told.exists(), done.stderr
    assert done.returncode == 0
    return eval(told.read_text()), done


def _expected(options: str) -> list[tuple[int, str | None]]:
    text = None
    if "capture_output" in options:
        text = "fedout\n" if "input" in options else "out\n"
    return [(0, text), (3, text)]


@pytest.mark.parametrize("closed", CLOSED)
@pytest.mark.parametrize("call", CALLS)
def test_a_command_runs_with_a_closed_stream(call: str, closed: str, tmp_path: Path) -> None:
    said, done = _ask(tmp_path, CALLS[call], redirect=CLOSED[closed])

    assert said == _expected(CALLS[call])
    # what can be shown still is
    is_live = call in ("plain", "shown", "collapsed", "fed")
    assert ("out\n" in done.stdout) == (is_live and closed == "stderr")
    assert ("exit 3" in done.stderr) == (closed == "stdout")


@pytest.mark.parametrize("name", ["stdout", "stderr"])
@pytest.mark.parametrize("kind", OBJECTS)
@pytest.mark.parametrize("is_early", [True, False], ids=["before bake", "after bake"])
@pytest.mark.parametrize("call", ["plain", "captured", "collapsed", "redacted"])
def test_a_command_runs_with_a_replaced_stream(
    call: str, is_early: bool, kind: str, name: str, tmp_path: Path
) -> None:
    loads = "" if is_early else "from bake import run; run('true', echo=False)\n"
    before = f"{REPLACE}{loads}sys.{name} = {OBJECTS[kind]}\n"

    said, done = _ask(tmp_path, CALLS[call], before=before)

    assert said == _expected(CALLS[call])
    # the command writes to the real streams, as under subprocess.run
    assert ("out\n" in done.stdout) == (call in ("plain", "collapsed"))
    assert ("exit 3" in done.stderr) == (name == "stdout")


@pytest.mark.parametrize("closed", CLOSED)
@pytest.mark.parametrize(
    "use",
    [
        "run('exit 3', dry_run=True)",
        "with console.step('a step'): run('true')",
        "with console.step('a step', collapse=True): run('true')",
        "run_script('a script', 'true')",
    ],
)
def test_the_other_ways_run_with_a_closed_stream(use: str, closed: str, tmp_path: Path) -> None:
    before = f"from bake import console, run, run_script\n{use}\n"

    said, _ = _ask(tmp_path, "", before=before, redirect=CLOSED[closed])

    assert said == _expected("")


def test_a_file_that_took_the_number_of_a_closed_stdout_gets_no_output(tmp_path: Path) -> None:
    kept = tmp_path / "kept"
    before = f"file = open({str(kept)!r}, 'w')\nassert file.fileno() == 1\n"

    said, _ = _ask(tmp_path, CALLS["shown"], before=before, redirect=CLOSED["stdout"])

    assert said == _expected(CALLS["shown"])
    assert kept.read_text() == ""


@pytest.mark.parametrize("name", ["stdout", "stderr"])
@pytest.mark.parametrize("kind", OBJECTS)
def test_the_other_ways_run_with_a_replaced_stream(kind: str, name: str, tmp_path: Path) -> None:
    before = f"""{REPLACE}
from bake import console, run, run_script
sys.{name} = {OBJECTS[kind]}
run("exit 3", dry_run=True)
run_script("a script", "true")
for folds in False, True:
    with console.step("a step", collapse=folds):
        run("true")
"""

    said, _ = _ask(tmp_path, "", before=before)

    assert said == _expected("")


STOP = """
import os, signal, subprocess, sys, threading
for name in ("CI", "GITHUB_ACTIONS"): os.environ.pop(name, None)
os.environ["TERM"] = "xterm-256color"
from bake import run
from bake.ui.run import CliTask, ParallelCliTaskRunner, SequentialCliTaskRunner
def fill():
    os.set_blocking(2, False)
    try:
        while True: os.write(2, b"x" * 1024)
    except BlockingIOError: os.set_blocking(2, True)
signal.signal(signal.SIGINT, signal.default_int_handler)
def ask(): threading.Timer(2, os.kill, (os.getpid(), signal.SIGINT)).start()
fills = "head -c 300000 /dev/zero >&2; sleep 60"
tasks = [CliTask("a", "echo a"), CliTask("b", "echo b; sleep 60")]
try: {call}
except KeyboardInterrupt: sys.exit(7)
except subprocess.TimeoutExpired: sys.exit(8)
"""
Unread = Callable[[str], AbstractContextManager["subprocess.Popen[bytes]"]]
STOPPED = {
    "plain": ("run(fills, timeout=1)", 8),
    "quiet": ("run(fills, stream=False, timeout=1)", 8),
    "captured": ("run(fills, capture_output=True, timeout=1)", 8),
    "collapsed": ("run(fills, collapse=True, timeout=1)", 8),
    "asked": ("ask(); run(fills)", 7),
    "parallel": ("fill(); ask(); ParallelCliTaskRunner(tasks).run()", 7),
    "one-by-one": ("fill(); ask(); SequentialCliTaskRunner(tasks, stream=False).run()", 7),
}


@contextmanager
def _on_an_unread_pipe(script: str) -> Generator["subprocess.Popen[bytes]"]:
    reader, writer = os.pipe()
    program = subprocess.Popen([sys.executable, "-c", script], stderr=writer)
    os.close(writer)
    try:
        yield program
    finally:
        program.kill()
        os.close(reader)
        program.wait()


@pytest.mark.parametrize("unread", [_on_an_unread_pipe, on_an_unread_terminal])
@pytest.mark.parametrize("way", STOPPED)
def test_a_program_whose_stderr_nobody_reads_ends_after_a_stop(way: str, unread: Unread) -> None:
    call, code = STOPPED[way]

    with unread(STOP.replace("{call}", call)) as program:
        assert wait_until(lambda: program.poll() is not None, timeout=30)
        assert program.returncode == code
