# choke point for typer's private/vendored imports (typer._click, typer.core)

from functools import cache
from typing import TYPE_CHECKING, Any, ClassVar

import typer.core
from typer import Abort, Exit, echo
from typer._click.core import Command as ClickCommand
from typer._click.core import Context as ClickContext
from typer._click.exceptions import (
    BadArgumentUsage,
    BadParameter,
    ClickException,
    NoArgsIsHelpError,
    NoSuchOption,
    UsageError,
)
from typer._click.formatting import HelpFormatter
from typer._click.globals import get_current_context, pop_context, push_context
from typer._click.utils import PacifyFlushWrapper, _expand_args
from typer.core import HAS_RICH, MarkupMode, TyperCommand, TyperGroup

from bake.ui.style import BOLD_CYAN, BOLD_GREEN, CYAN

if TYPE_CHECKING:
    from rich.console import Group, RenderableType

__all__ = [
    "HAS_RICH",
    "Abort",
    "BadArgumentUsage",
    "BadParameter",
    "ClickCommand",
    "ClickContext",
    "ClickException",
    "Exit",
    "HelpFormatter",
    "MarkupMode",
    "NoArgsIsHelpError",
    "NoSuchOption",
    "PacifyFlushWrapper",
    "TyperCommand",
    "TyperGroup",
    "UsageError",
    "_expand_args",
    "echo",
    "get_current_context",
    "give_help_bake_look",
    "pop_context",
    "print_help_section",
    "push_context",
    "uses_rich_help",
]


def uses_rich_help(markup_mode: MarkupMode) -> bool:
    # read at call time, as typer does, so a test can turn rich off
    return typer.core.HAS_RICH and markup_mode is not None


# typer has no option for the look of its help: it reads these names each time it prints one
@cache
def give_help_bake_look() -> None:
    # pre-3.15-lazy
    try:
        from typer import rich_utils
        from typer.rich_utils import OptionHighlighter
    except ImportError:
        return

    class HelpHighlighter(OptionHighlighter):
        highlights: ClassVar = [
            *OptionHighlighter.highlights,
            r"^Usage: [^\[<{A-Z]*(?P<types>[\[<{A-Z](?s:.*))",
        ]

    look: dict[str, Any] = {
        "STYLE_USAGE": BOLD_GREEN,
        "STYLE_USAGE_COMMAND": BOLD_CYAN,
        "STYLE_OPTION": BOLD_CYAN,
        "STYLE_SWITCH": BOLD_CYAN,
        "STYLE_NEGATIVE_OPTION": BOLD_CYAN,
        "STYLE_NEGATIVE_SWITCH": BOLD_CYAN,
        "STYLE_COMMANDS_TABLE_FIRST_COLUMN": BOLD_CYAN,
        # the usage line is bold
        "STYLE_TYPES": f"not bold {CYAN}",
        "STYLE_TYPES_SEPARATOR": CYAN,
        "STYLE_OPTION_ENVVAR": "dim",
        "STYLE_REQUIRED_SHORT": "bold",
        "STYLE_REQUIRED_LONG": "dim",
        "STYLE_DEPRECATED": "yellow",
        "highlighter": HelpHighlighter(),
        "Panel": _help_section,
    }
    # a later typer may rename one: then help keeps typer's whole look, not a mix
    if not all(hasattr(rich_utils, name) for name in look):
        return
    for name, value in look.items():
        setattr(rich_utils, name, value)


def _help_section(content: "RenderableType", *, title: str, **_panel_options: Any) -> "Group":
    # pre-3.15-lazy
    from rich.console import Group
    from rich.padding import Padding
    from rich.text import Text

    heading = Text.from_markup(title, style=BOLD_GREEN)
    return Group(Padding(heading, (0, 0, 0, 1), expand=False), Padding(content, (0, 1, 1, 3)))


def print_help_section(title: str, lines: list[str]) -> None:
    # pre-3.15-lazy
    from rich.console import Console
    from rich.text import Text

    from bake.ui.look import defuse_commands

    try:
        from typer.rich_utils import _get_rich_console
    except ImportError:
        console = Console()
    else:
        console = _get_rich_console()
    section = _help_section(defuse_commands(Text("\n".join(lines))), title=title)
    console.print(section)
