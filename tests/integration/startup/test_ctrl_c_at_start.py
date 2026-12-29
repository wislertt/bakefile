import signal
import subprocess
import sys
from pathlib import Path

import pytest

from _bake_launcher import reinvoke
from tests.utils.startup_trace import CHILD_ENCODING

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")

# Python drops the KeyboardInterrupt of a Ctrl-C that arrives in this callback of its import code
_CTRL_C_IN_IMPORT = """\
import os, signal, sys

def stop_in_callback(frame, event, _arg):
    code = frame.f_code
    if event == "call" and code.co_name == "cb" and "importlib" in code.co_filename:
        if {module!r} in sys.modules:
            sys.setprofile(None)
            os.kill(os.getpid(), signal.SIGINT)

sys.setprofile(stop_in_callback)
"""
_ENTRY_POINT = "from _bake_launcher.cli import bake\nbake()\n"
BAKEFILE = """\
import signal

from bake import Bakebook, console

print(f"bakefile: {signal.getsignal(signal.SIGINT)!r}")
bakebook = Bakebook()


@bakebook.command()
def job():
    console.echo("the command ran")
"""


def _bake(tmp_path: Path, code: str, *args: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "bakefile.py").write_text(BAKEFILE, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-P", "-c", code, *args, "job"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding=CHILD_ENCODING,
        check=False,
    )


@pytest.mark.usefixtures("default_sigint")
@posix_only
@pytest.mark.parametrize(
    ("module", "code", "args"),
    [
        pytest.param("_bake_launcher.trace", _ENTRY_POINT, [], id="launcher"),
        pytest.param("bake.cli.common.obj", _ENTRY_POINT, [], id="bake"),
        pytest.param(
            "bake.cli.common.obj", reinvoke.BOOTSTRAP, ["bake.cli.bake"], id="re-invoked bake"
        ),
    ],
)
def test_ctrl_c_during_bakes_own_imports_is_not_lost(
    tmp_path: Path, module: str, code: str, args: list[str]
) -> None:
    result = _bake(tmp_path, _CTRL_C_IN_IMPORT.format(module=module) + code, *args)

    assert result.returncode == -signal.SIGINT
    assert result.stdout + result.stderr == ""


@pytest.mark.usefixtures("default_sigint")
@posix_only
@pytest.mark.parametrize(
    ("code", "args"),
    [
        pytest.param(_ENTRY_POINT, [], id="entry point"),
        pytest.param(reinvoke.BOOTSTRAP, ["bake.cli.bake"], id="re-invoked"),
    ],
)
@pytest.mark.parametrize(
    ("inherited", "expected"),
    [
        (signal.default_int_handler, repr(signal.default_int_handler)),
        (signal.SIG_IGN, repr(signal.SIG_IGN)),
    ],
    ids=["default", "ignored"],
)
def test_the_bakefile_finds_the_sigint_handler_as_python_sets_it(
    tmp_path: Path, inherited: signal.Handlers, expected: str, code: str, args: list[str]
) -> None:
    signal.signal(signal.SIGINT, inherited)

    result = _bake(tmp_path, code, *args)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [f"bakefile: {expected}", "the command ran"]
