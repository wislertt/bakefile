import shlex
from typing import NoReturn

import typer

from bake import Bakebook, command, console
from bake.utils.constants import (
    DEFAULT_BAKE_LOG_PRETTY,
    DEFAULT_BAKEBOOK_NAME,
    DEFAULT_FILE_NAME,
    get_default_bake_log,
)
from bakelib.bakebooks.misc import CleanUtils


def command_not_available(command_name: str) -> None:
    console.error(f"Command '{command_name}' is not available")
    raise typer.Exit(1)


class _CoreSpace(CleanUtils, Bakebook):
    def _command_not_available(self, command_name: str) -> None:
        command_not_available(command_name)

    def _method_not_available(self, method_name: str) -> NoReturn:
        raise NotImplementedError(f"{self.__class__.__name__} must implement {method_name}()")

    @command(help="Run unit tests")
    def test(self) -> None:
        self._command_not_available("test")

    @command(help="Run integration tests")
    def test_integration(self) -> None:
        self._command_not_available("test_integration")

    @command(help="Run all tests")
    def test_all(self) -> None:
        self._command_not_available("test_all")

    def _bake_command(self, args: str) -> str:
        obj = self.ctx.obj
        options = ""
        if obj.chdir is not None:
            options += f" --chdir {shlex.quote(str(obj.start_dir))}"
        if obj.use_global:
            options += " --global"
        if obj.file_name != DEFAULT_FILE_NAME:
            options += f" --file-name {shlex.quote(obj.file_name)}"
        if obj.bakebook_name != DEFAULT_BAKEBOOK_NAME:
            options += f" --book-name {shlex.quote(obj.bakebook_name)}"
        # not --dry-run: a dry run only prints this command, and a real one has nothing to pass
        if obj.bake_log_verbosity:
            options += " -" + "v" * obj.bake_log_verbosity
        if obj.bake_log != get_default_bake_log(obj.file_name):
            options += f" --bake-log {shlex.quote(obj.bake_log)}"
        if obj.bake_log_pretty != DEFAULT_BAKE_LOG_PRETTY:
            options += " --log-pretty" if obj.bake_log_pretty else " --no-log-pretty"
        return f"bake{options} {args}"
