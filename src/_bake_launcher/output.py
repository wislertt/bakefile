import os
import re
import sys
from pathlib import Path
from typing import TextIO

from _bake_launcher.lazy_imports import defuse_commands

# rich reads `:name:` as an emoji code even with markup off
_EMOJI_CODE = re.compile(r":[^:\s]*:")


def print_using(path: Path, *, colors_enabled: bool, github_actions: bool) -> None:
    line = f"Using: {path}"
    if _prints_plain(line, sys.stderr, github_actions=github_actions):
        sys.stderr.write(line + "\n")
        sys.stderr.flush()
        return
    _print_dim(line, colors_enabled=colors_enabled, github_actions=github_actions)


def _prints_plain(line: str, stream: TextIO, *, github_actions: bool) -> bool:
    # rich's is_terminal: off a terminal, bake's console prints the line unstyled
    if github_actions or _EMOJI_CODE.search(line):
        return False
    tty_compatible = os.environ.get("TTY_COMPATIBLE", "")
    if tty_compatible in ("0", "1"):
        return tty_compatible == "0"
    force_color = os.environ.get("FORCE_COLOR")
    if force_color is not None:
        return force_color == ""
    try:
        return not stream.isatty()
    except ValueError:
        return True


def _print_dim(line: str, *, colors_enabled: bool, github_actions: bool) -> None:
    # bake.ui.console.err's settings, without importing bake
    from rich.console import Console
    from rich.control import strip_control_codes

    if github_actions:
        # rich drops these codes as it prints, which could join a command back together
        line = defuse_commands(strip_control_codes(line))

    console = Console(
        stderr=True,
        no_color=not colors_enabled,
        color_system="auto" if colors_enabled else None,
        force_terminal=True if github_actions else None,
        force_interactive=False,
        legacy_windows=False if github_actions else None,
    )
    console.print(
        line,
        style="dim",
        soft_wrap=True,
        markup=False,
        highlight=False,
        overflow="ignore",
        crop=False,
    )
