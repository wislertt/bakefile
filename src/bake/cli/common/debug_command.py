from bake._typer_compat import ClickException
from bake.cli.common.cli_group import CliGroup, print_cli_error
from bake.ui import console


class DebugCommandError(ClickException):
    """An error whose message may hold commands to copy, each alone on a line."""

    debug_commands: tuple[str, ...] = ()
    already_shown: bool = False


class DebugCommandGroup(CliGroup):
    def show_error(self, error: ClickException) -> None:
        if not isinstance(error, DebugCommandError):
            super().show_error(error)
        elif not error.already_shown:
            _show_commands_below_the_error(error)


def _show_commands_below_the_error(error: DebugCommandError) -> None:
    lines = error.format_message().splitlines()
    told = "\n".join(line for line in lines if line not in error.debug_commands)
    print_cli_error(ClickException(told))
    for command in dict.fromkeys(error.debug_commands):
        console.text(command)
