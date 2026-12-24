from typing import Any

from rich.text import Text

from bake._typer_compat import (
    ClickContext,
    ClickException,
    Exit,
    TyperGroup,
    uses_rich_help,
)
from bake.ui.look import defuse_commands
from bake.ui.rows import echo_line


class DebugCommandError(ClickException):
    """An error whose message may hold commands to copy, each alone on a line."""

    debug_commands: tuple[str, ...] = ()
    already_shown: bool = False


class DebugCommandGroup(TyperGroup):
    def invoke(self, ctx: ClickContext) -> Any:
        try:
            return super().invoke(ctx)
        except DebugCommandError as e:
            if e.already_shown:
                raise Exit(e.exit_code) from e
            if not e.debug_commands or not uses_rich_help(self.rich_markup_mode):
                raise
            _show_commands_below_the_panel(e)
            raise Exit(e.exit_code) from e


def _show_commands_below_the_panel(error: DebugCommandError) -> None:
    from typer import rich_utils

    # typer's panel breaks a long line, so a command inside it cannot be copied
    lines = error.format_message().splitlines()
    told = "\n".join(line for line in lines if line not in error.debug_commands)
    rich_utils.rich_format_error(ClickException(told))
    for command in dict.fromkeys(error.debug_commands):
        echo_line(defuse_commands(Text(command)), stderr=True)
