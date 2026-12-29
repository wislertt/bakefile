import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX terminals", allow_module_level=True)

import pty

PRINTS = """
import subprocess, sys
from pathlib import Path

if sys.argv[1] == "rich":
    import bake.ui.console
from bake import run
from bake.ui.plain_lines import is_interactive, print_parts, width

run(["true"])
run("true", echo_cmd="a [bold]name[/bold] :smile: 12 'text' https://example.com " + "x" * 150)
run("true\\necho $HOME\\n\\ntrue")
run("true # \\u65e5\\u672c")
run("exit 3", check=False)
run("true", dry_run=True)
"""
TIMES_OUT = """
try:
    run("exec sleep 9", timeout=0.1)
except subprocess.TimeoutExpired:
    pass
"""
TELLS = """
styles = ("bold", "bold green", "dim", "red", "green", "yellow", "blue", "")
print_parts([(f"{style}, ", style) for style in styles] + [("", "red"), ("end", "")])
Path(sys.argv[2]).write_text(f"{is_interactive()} {width()} {'rich' in sys.modules}")
"""
NEEDS_RICH = """
run("true # \\t tab", dry_run=True)
run("true # \\t tab, trailing  ")
run("echo a; exit 3", check=False, stream=False)
"""


def _variables() -> dict[str, str]:
    dropped = ("CI", "GITHUB_ACTIONS", "NO_COLOR", "FORCE_COLOR", "COLUMNS", "LINES")
    return {name: value for name, value in os.environ.items() if name not in dropped}


def _played(script: str, how: str, env: dict[str, str], on_terminal: bool, told: str) -> bytes:
    command = [sys.executable, "-c", script, how, told]
    variables = {**_variables(), "TERM": "xterm-256color", **env}
    if not on_terminal:
        ended = subprocess.run(command, env=variables, capture_output=True, check=True, timeout=30)
        return ended.stderr
    leader, follower = pty.openpty()
    process = subprocess.Popen(command, env=variables, stdout=follower, stderr=follower)
    os.close(follower)
    screen = b""
    try:
        while data := os.read(leader, 65536):
            screen += data
    # how Linux tells that nobody holds the terminal open any more
    except OSError:
        pass
    finally:
        os.close(leader)
    assert process.wait(30) == 0
    return screen


# rich is slow to load, so the plain lines are written without it: nobody may see a difference
@pytest.mark.parametrize(
    "on_terminal",
    [True, pytest.param(False, marks=pytest.mark.slow)],
    ids=["terminal", "pipe"],
)
@pytest.mark.parametrize(
    "env",
    [
        {},
        pytest.param({"NO_COLOR": "1"}, marks=pytest.mark.slow),
        pytest.param({"FORCE_COLOR": "1"}, marks=pytest.mark.slow),
        pytest.param({"TERM": "dumb"}, marks=pytest.mark.slow),
        pytest.param({"GITHUB_ACTIONS": "true"}, marks=pytest.mark.slow),
        pytest.param({"COLUMNS": "40"}, marks=pytest.mark.slow),
        pytest.param({"TTY_COMPATIBLE": "1"}, marks=pytest.mark.slow),
        pytest.param({"TTY_INTERACTIVE": "0"}, marks=pytest.mark.slow),
    ],
    ids=lambda env: " ".join(env) or "nothing",
)
def test_a_line_without_rich_looks_as_with_it(
    env: dict[str, str], on_terminal: bool, tmp_path: os.PathLike[str]
) -> None:
    script = PRINTS + TIMES_OUT + TELLS + NEEDS_RICH

    _assert_looks_as_with_rich(script, env, on_terminal, tmp_path)


def test_a_line_in_a_pipe_without_rich_looks_as_with_it(tmp_path: os.PathLike[str]) -> None:
    _assert_looks_as_with_rich(PRINTS + TELLS, {}, False, tmp_path)


def _assert_looks_as_with_rich(
    script: str, env: dict[str, str], on_terminal: bool, tmp_path: os.PathLike[str]
) -> None:
    def seen(how: str) -> tuple[bytes, str, str]:
        told = os.path.join(tmp_path, how)
        text = _without_times(_played(script, how, env, on_terminal, told))
        with open(told, encoding="utf-8") as file:
            interactive, width, has_rich = file.read().split()
        assert has_rich == str(how == "rich")
        return text, interactive, width

    with ThreadPoolExecutor() as pool:
        light, rich = pool.map(seen, ("light", "rich"))

    assert light == rich


def _without_times(screen: bytes) -> bytes:
    return re.sub(rb"\d+\.\ds", b"T", screen)


# as a program without a console, one that closed its stderr, and one with a log in its place
@pytest.mark.parametrize("stderr", ["None", "closed", "Log()"])
def test_a_command_runs_where_stderr_is_no_real_one(stderr: str) -> None:
    script = f"""
import io, sys
from bake import run

class Log:
    def write(self, text): print("logged", text.split()[1])
    def flush(self): pass

closed = io.StringIO()
closed.close()
sys.stderr = {stderr}
run("true", echo_cmd="name", stream=False)
print("ran")
"""
    command = [sys.executable, "-c", script]
    ended = subprocess.run(command, env=_variables(), capture_output=True, text=True)

    said = "logged name\n" * 2 if stderr == "Log()" else ""
    assert (ended.returncode, ended.stdout, ended.stderr) == (0, f"{said}ran\n", "")


@pytest.mark.parametrize("stderr", ["None", "closed"])
def test_nothing_redraws_where_stderr_is_gone_with_or_without_rich(stderr: str) -> None:
    script = f"""
import io, sys
from bake.ui.plain_lines import is_interactive

closed = io.StringIO()
closed.close()
sys.stderr = {stderr}
light = is_interactive(), "rich" in sys.modules
from bake.ui import console
print(*light, console.err.is_interactive)
"""
    command = [sys.executable, "-c", script]
    env = {**_variables(), "TERM": "xterm-256color", "TTY_INTERACTIVE": "1"}
    ended = subprocess.run(command, env=env, capture_output=True, text=True, check=True)

    assert ended.stdout == "False False False\n"
