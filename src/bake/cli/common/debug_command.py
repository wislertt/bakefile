from typing import Any

from bake._typer_compat import (
    ClickContext,
    ClickException,
    Exit,
    TyperGroup,
    uses_rich_help,
)
from bake.ui import console


class DebugCommandError(ClickException):
    """An error whose message may end with a command to copy, alone on its last line."""

    debug_command: str | None = None


class DebugCommandGroup(TyperGroup):
    def invoke(self, ctx: ClickContext) -> Any:
        try:
            return super().invoke(ctx)
        except DebugCommandError as e:
            if e.debug_command is None or not uses_rich_help(self.rich_markup_mode):
                raise
            _show_command_below_the_panel(e, e.debug_command)
            raise Exit(e.exit_code) from e


def _show_command_below_the_panel(error: DebugCommandError, command: str) -> None:
    from typer import rich_utils

    # typer's panel breaks a long line, so a command inside it cannot be copied
    told = error.format_message().removesuffix(command).rstrip()
    rich_utils.rich_format_error(ClickException(told))
    console.err.print(command, soft_wrap=True, **console.VERBATIM)
