# choke point for typer's private/vendored imports (typer._click, typer.core)

import typer.core
from typer import Abort, Exit, echo
from typer._click.core import Command as ClickCommand
from typer._click.core import Context as ClickContext
from typer._click.exceptions import (
    BadArgumentUsage,
    BadParameter,
    ClickException,
    NoSuchOption,
    UsageError,
)
from typer._click.formatting import HelpFormatter
from typer._click.globals import get_current_context, pop_context, push_context
from typer._click.utils import PacifyFlushWrapper, _expand_args
from typer.core import HAS_RICH, MarkupMode, TyperCommand, TyperGroup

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
    "NoSuchOption",
    "PacifyFlushWrapper",
    "TyperCommand",
    "TyperGroup",
    "UsageError",
    "_expand_args",
    "echo",
    "get_current_context",
    "pop_context",
    "print_help_panel",
    "push_context",
    "uses_rich_help",
]


def uses_rich_help(markup_mode: MarkupMode) -> bool:
    # read at call time, as typer does, so a test can turn rich off
    return typer.core.HAS_RICH and markup_mode is not None


def print_help_panel(title: str, lines: list[str]) -> None:
    from rich.panel import Panel
    from rich.text import Text
    from typer import rich_utils

    from bake.ui.look import defuse_commands

    rich_utils._get_rich_console().print(
        Panel(
            defuse_commands(Text("\n".join(lines))),
            border_style=rich_utils.STYLE_OPTIONS_PANEL_BORDER,
            title=title,
            title_align=rich_utils.ALIGN_OPTIONS_PANEL,
        )
    )
