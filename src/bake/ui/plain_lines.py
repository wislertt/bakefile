import builtins
import os
import sys
from collections.abc import Sequence
from types import ModuleType
from typing import Any, TextIO

from bake.ui.line_parts import Part
from bake.ui.open_lines import open_lines
from bake.ui.run.output import unlocked
from bake.utils.environment import environment

_CODES = {
    "bold": "1",
    "bold green": "1;32",
    "dim": "2",
    "red": "31",
    "green": "32",
    "yellow": "33",
    "blue": "34",
}


# prints what `console.err` would, byte for byte, and loads rich only for a line that needs it
def print_parts(parts: list[Part], below: Sequence[str] = ()) -> None:
    if below or _console() is not None or needs_rich("".join(text for text, _ in parts)):
        _print_with_rich(parts, below)
        return
    stream = _stream()
    if stream is None:
        return
    is_styled = environment.allows_colors and _is_terminal(stream) and not _is_dumb()
    line = "".join(
        f"\x1b[{_CODES[style]}m{text}\x1b[0m" if text and style and is_styled else text
        for text, style in parts
    )
    open_lines.close(2)
    # one write, so no command gets in between
    unlocked(stream).write(f"{line}\n")
    stream.flush()


# whether bake may redraw lines on stderr
def is_interactive() -> bool:
    console = _console() or (_load_console() if _is_unusual_terminal() else None)
    if console is not None:
        return console.err.is_interactive
    stream = sys.stderr
    return may_redraw(stream, is_tty=isatty(stream), is_terminal=_is_terminal(stream))


def may_redraw(stream: TextIO | None, *, is_tty: bool, is_terminal: bool) -> bool:
    if stream is None or getattr(stream, "closed", False):
        return False
    # a forced terminal in GitHub Actions is still a log
    if environment.github_actions:
        return False
    asked = os.environ.get("TTY_INTERACTIVE")
    if asked in ("0", "1"):
        return asked == "1"
    # FORCE_COLOR makes a pipe count as a terminal: right for colour, not redrawing
    if asked is None and not is_tty:
        return False
    return is_terminal and not _is_dumb()


def width() -> int:
    console = _console() or (_load_console() if _is_unusual_terminal() else None)
    if console is not None:
        return console.err.size.width
    columns, lines = os.environ.get("COLUMNS", ""), os.environ.get("LINES", "")
    stream = _stream()
    is_dumb = stream is not None and _is_dumb() and _is_terminal(stream)
    if columns.isdigit() and (lines.isdigit() or not is_dumb):
        return int(columns)
    if is_dumb:
        return 80
    for fd in range(3):
        try:
            return os.get_terminal_size(fd).columns or 80
        except OSError:
            continue
    return 80


# once loaded it prints everything, as a live area of its own may be open
def _console() -> Any:
    console = sys.modules.get("bake.ui.console")
    return console if hasattr(console, "err") else None


def _load_console() -> ModuleType:
    from bake.ui import console  # pre-3.15-lazy

    return console


def _print_with_rich(parts: list[Part], below: Sequence[str]) -> None:
    from rich.text import Text  # pre-3.15-lazy

    from bake.ui.look import gutter_block, print_lines  # pre-3.15-lazy

    print_lines(_load_console().err, [Text.assemble(*parts), *gutter_block([*below])])


# rich cleans control characters, and keeps GitHub from reading a control line in the text
def needs_rich(text: str) -> bool:
    lines = text.split("\n")
    return (
        _is_unusual_terminal()
        or "##[" in text
        or any(line != line.rstrip() or not line.isprintable() for line in lines)
        or any(line.lstrip().startswith("::") for line in lines[1:])
    )


# a notebook, IDLE, and the console of Windows each take colour in their own way
def _is_unusual_terminal() -> bool:
    return (
        hasattr(builtins, "get_ipython")
        or type(sys.stdin).__module__.startswith("idlelib")
        or (sys.platform == "win32" and isatty(sys.stderr))
    )


def _stream() -> TextIO | None:
    # typed as always there, but a program without a console has none
    stream: TextIO | None = sys.stderr
    return None if stream is None or getattr(stream, "closed", False) else stream


def _is_terminal(stream: TextIO | None) -> bool:
    if environment.github_actions:
        return True
    compatible = os.environ.get("TTY_COMPATIBLE")
    if compatible in ("0", "1"):
        return compatible == "1"
    forced = os.environ.get("FORCE_COLOR")
    return isatty(stream) if forced is None else forced != ""


def _is_dumb() -> bool:
    return os.environ.get("TERM", "").lower() in ("dumb", "unknown")


def isatty(stream: TextIO | None) -> bool:
    try:
        return stream is not None and stream.isatty()
    except (AttributeError, ValueError):
        return False
