from collections.abc import Generator, Iterator
from contextlib import contextmanager
from functools import partial
from typing import Any

from rich.text import Text

from bake._typer_compat import (
    ClickCommand,
    ClickContext,
    ClickException,
    Exit,
    HelpFormatter,
    NoArgsIsHelpError,
    TyperGroup,
    give_help_bake_look,
    uses_rich_help,
)
from bake.ui import console
from bake.ui.style import BOLD_CYAN, BOLD_GREEN, CYAN


class CliGroup(TyperGroup):
    def make_context(self, *args: Any, **kwargs: Any) -> ClickContext:
        if uses_rich_help(self.rich_markup_mode):
            for command in _commands_of(self):
                # on each command, as a user's own class may replace typer's
                vars(command)["format_help"] = partial(_format_help, type(command), command)
        with self._shows_errors():
            return super().make_context(*args, **kwargs)

    def invoke(self, ctx: ClickContext) -> Any:
        with self._shows_errors():
            return super().invoke(ctx)

    def show_error(self, error: ClickException) -> None:
        print_cli_error(error)

    @contextmanager
    def _shows_errors(self) -> Generator[None]:
        try:
            yield
        except ClickException as e:
            self.show_error(e)
            raise Exit(e.exit_code) from e


def _commands_of(command: ClickCommand) -> Iterator[ClickCommand]:
    yield command
    if isinstance(command, TyperGroup):
        for child in command.commands.values():
            yield from _commands_of(child)


# loads typer's rich help, which is slow, only when a help is shown
def _format_help(
    kind: type[ClickCommand], command: ClickCommand, ctx: ClickContext, formatter: HelpFormatter
) -> None:
    give_help_bake_look()
    kind.format_help(command, ctx, formatter)


def print_cli_error(error: ClickException) -> None:
    message = error.format_message()
    if isinstance(error, NoArgsIsHelpError):
        # holds the help as plain text, or nothing when rich already printed it
        if message:
            console.text(message)
        return
    console.error(message, soft_wrap=True, **console.VERBATIM)
    ctx: ClickContext | None = getattr(error, "ctx", None)
    if ctx is None:
        return
    console.text("")
    console.text(_usage(ctx))
    if ctx.command.get_help_option(ctx) is not None:
        command = Text(f"{ctx.command_path} {ctx.help_option_names[0]}", style=BOLD_CYAN)
        console.text(Text.assemble("Try '", command, "' for help."))


def _usage(ctx: ClickContext) -> Text:
    heading, _, rest = ctx.get_usage().partition(" ")
    arguments = rest.removeprefix(ctx.command_path)
    path = rest[: len(rest) - len(arguments)]
    return Text.assemble((heading, BOLD_GREEN), " ", (path, BOLD_CYAN), (arguments, CYAN))
