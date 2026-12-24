import io
import os
import select
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
import typer
from _pytest.capture import CaptureFixture

from bake.cli.bake.main import main as bake_main
from bake.cli.bakefile.main import main as bakefile_main
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.constants import CMD_BAKE, CMD_BAKEFILE
from bake.utils.settings import bake_settings

COMMANDS: dict[str, Callable[[], None]] = {
    CMD_BAKE: bake_main,
    CMD_BAKEFILE: bakefile_main,
}


def flat(text: str) -> str:
    # the error box wraps a sentence at any space, by how long the test's own paths are
    return " ".join(strip_ansi(text).replace("│", " ").split())


def record_terminal(*, coloured: bool) -> tuple[io.StringIO, console.Console]:
    shown = io.StringIO()
    return shown, console.Console(
        file=shown,
        force_terminal=True,
        force_interactive=False,
        color_system="standard" if coloured else None,
        no_color=not coloured,
        width=20,
        legacy_windows=False,
    )


def record_live_terminal(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    shown, terminal = record_terminal(coloured=False)
    terminal.is_interactive = True
    terminal.width = 200
    monkeypatch.setattr(console, "err", terminal)
    return shown


def shows_spinner(shown: str, name: str) -> bool:
    return any(f"{frame} {name}" in shown for frame in MARKS.spinner)


class CaptureOutput(NamedTuple):
    out: str
    err: str
    exit_code: int

    def stripped(self) -> "CaptureOutput":
        """Return a new CaptureOutput with ANSI codes stripped from out and err."""
        return CaptureOutput(
            out=strip_ansi(self.out),
            err=strip_ansi(self.err),
            exit_code=self.exit_code,
        )


class RunCli:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> None:
        self.monkeypatch = monkeypatch
        self.capfd: CaptureFixture[str] = capfd

    def __call__(
        self,
        command: str,
        dir_path: Path | None,
        args: list[str],
        columns: int | None = None,
    ) -> CaptureOutput:
        main_func = COMMANDS[command]
        argv: list[str] = [command, "-C", str(dir_path), *args] if dir_path else [command, *args]
        self.monkeypatch.setattr(sys, "argv", argv)
        if columns is not None:
            # Rich wraps help text at the detected terminal width, which varies
            # by platform (legacy Windows consoles report one column less), so
            # assertions on multi-word help lines must pin a wide width.
            self.monkeypatch.setenv("COLUMNS", str(columns))

        _ = self.capfd.readouterr()

        with pytest.raises(SystemExit) as exc_info:
            main_func()

        code = exc_info.value.code

        if not isinstance(code, int):
            raise TypeError("Invalid type of exit code")

        captured = self.capfd.readouterr()
        return CaptureOutput(out=captured.out, err=captured.err, exit_code=code).stripped()


@pytest.fixture
def run_cli(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> RunCli:
    return RunCli(monkeypatch, capfd)


def get_error_label(github_actions: bool | None = None) -> str:
    """Get the error label based on current environment or provided value."""
    if github_actions is None:
        github_actions = bake_settings.github_actions
    return f"{MARKS.fail} " if not github_actions else "::error::"


def get_warning_label(github_actions: bool | None = None) -> str:
    """Get the warning label based on current environment or provided value."""
    if github_actions is None:
        github_actions = bake_settings.github_actions
    return f"{MARKS.warn} " if not github_actions else "::warning::"


def exit_code(run: Callable[[], object]) -> int:
    try:
        run()
    except typer.Exit as e:
        return e.exit_code
    return 0


def read_terminal(fd: int, *, until: bytes = b"", seconds: float = 30) -> bytes:
    shown = b""
    deadline = time.monotonic() + seconds
    while not (until and until in shown):
        if not select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]:
            break
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        shown += chunk
    return shown
