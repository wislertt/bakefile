import os
import subprocess
import sys
from pathlib import Path

import pytest

# both lines print in one fresh process, so bake's console reads the same environment
_BOTH = """
import sys
from pathlib import Path
from _bake_launcher.output import print_using
from _bake_launcher.settings import read_settings

settings = read_settings()
print_using(
    Path(sys.argv[1]),
    colors_enabled=settings.colors_enabled,
    github_actions=settings.github_actions,
)
sys.stderr.write("|\\n")
sys.stderr.flush()

from bake.ui import console

# as bakefile's own callback prints it
console.echo(
    f"Using: {Path(sys.argv[1])}",
    stderr=True,
    soft_wrap=True,
    markup=False,
    highlight=False,
    style="dim",
)
"""

_CLEAN = {
    k: v
    for k, v in os.environ.items()
    if k not in {"FORCE_COLOR", "TTY_COMPATIBLE", "NO_COLOR", "GITHUB_ACTIONS", "TERM"}
}


def _printed(path: str, env: dict[str, str]) -> tuple[str, str]:
    result = subprocess.run(
        [sys.executable, "-c", _BOTH, path],
        env={**_CLEAN, **env},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    launcher, _, bake = result.stderr.partition("|\n")
    return launcher, bake


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"FORCE_COLOR": "1"},
        {"FORCE_COLOR": ""},
        {"TTY_COMPATIBLE": "1"},
        {"TTY_COMPATIBLE": "0", "FORCE_COLOR": "1"},
        {"FORCE_COLOR": "1", "NO_COLOR": "1"},
        {"FORCE_COLOR": "1", "TERM": "dumb"},
        {"GITHUB_ACTIONS": "true"},
    ],
    ids=lambda env: " ".join(f"{k}={v}" for k, v in env.items()) or "(plain)",
)
@pytest.mark.parametrize("path", ["/work/bakefile.py", "/work/:rocket:/bakefile.py"])
def test_launcher_prints_using_as_bakefile_does(env: dict[str, str], path: str) -> None:
    launcher, bake = _printed(path, env)

    assert launcher == bake
    assert "Using: " in launcher


def test_launcher_prints_using_plain_off_a_terminal() -> None:
    launcher, _ = _printed("/work/bakefile.py", {})

    assert launcher == f"Using: {Path('/work/bakefile.py')}\n"


@pytest.mark.skipif(
    sys.platform == "win32", reason="rich renders piped stderr via legacy Win32 calls, so no ANSI"
)
def test_launcher_prints_using_dim_when_colour_is_forced() -> None:
    launcher, _ = _printed("/work/bakefile.py", {"FORCE_COLOR": "1"})

    assert launcher == f"\x1b[2mUsing: {Path('/work/bakefile.py')}\x1b[0m\n"
