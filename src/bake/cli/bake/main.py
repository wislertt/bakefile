import contextlib
import logging
import os
import sys
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import typer
from rich.markup import escape

from _bake_launcher import trace
from bake.cli.common.app import (
    AGENT_DOCS_EPILOG,
    add_completion,
    call_app_with_chdir,
    rich_markup_mode,
    show_help_if_no_command,
)
from bake.cli.common.context import Context
from bake.cli.common.debug_command import DebugCommandGroup
from bake.cli.common.obj import (
    BakefileObject,
    is_bakebook_optional,
    is_version_requested,
    load_bakefile_object,
)
from bake.cli.common.params import (
    BakebookNameOption,
    BakeLogOption,
    BakeLogPrettyOption,
    BakeVersionOption,
    ChdirOption,
    DryRunOption,
    FileNameOption,
    GlobalOption,
    IsChainCommandsOption,
    VerbosityOption,
)
from bake.manage.script_envs import (
    remove_orphaned_script_envs,
    start_script_env_cleanup,
    warn_if_many_script_envs,
)
from bake.ui import console, style
from bake.ui.run.output import unlocked
from bake.ui.run.step import print_thread_error, print_unless_stuck
from bake.ui.summary import RunSummary
from bake.utils import BakebookError
from bake.utils._sigterm import (
    comes_from_interrupt,
    has_seen_sigterm,
    is_being_stopped,
    sigterm_interrupts,
)
from bake.utils.constants import (
    DEFAULT_BAKE_LOG,
    DEFAULT_BAKE_LOG_PRETTY,
    DEFAULT_BAKE_LOG_VERBOSITY,
    DEFAULT_BAKEBOOK_NAME,
    DEFAULT_CHDIR,
    DEFAULT_DRY_RUN,
    DEFAULT_FILE_NAME,
    DEFAULT_IS_CHAIN_COMMAND,
)
from bake.utils.settings import ENV__BAKE_RUN_SUMMARY_FILE

if TYPE_CHECKING:
    from _bake_launcher.handover import Handover

logger = logging.getLogger(__name__)


def bake_app_callback_with_obj(obj: BakefileObject) -> Callable[..., None]:
    def bake_app_callback(
        ctx: Context,
        _chdir: ChdirOption = DEFAULT_CHDIR,
        _file_name: FileNameOption = DEFAULT_FILE_NAME,
        _bakebook_name: BakebookNameOption = DEFAULT_BAKEBOOK_NAME,
        _use_global: GlobalOption = False,
        _version: BakeVersionOption = False,
        _is_chain_commands: IsChainCommandsOption = DEFAULT_IS_CHAIN_COMMAND,
        _bake_log: BakeLogOption = DEFAULT_BAKE_LOG,
        _bake_log_pretty: BakeLogPrettyOption = DEFAULT_BAKE_LOG_PRETTY,
        _verbosity: VerbosityOption = DEFAULT_BAKE_LOG_VERBOSITY,
        _dry_run: DryRunOption = DEFAULT_DRY_RUN,
    ):
        ctx.obj = obj
        show_help_if_no_command(ctx)

    return bake_app_callback


@contextmanager
def set_argv(argv: list[str]):
    original = sys.argv.copy()
    sys.argv = argv
    try:
        yield
    finally:
        sys.argv = original


def _run_chain_commands(
    remaining_args: list[str], prog_name: str, bake_app: typer.Typer, bakefile_path: Path | None
) -> None:
    for cmd in remaining_args:
        if has_seen_sigterm():
            return
        if bakefile_path is not None and not bakefile_path.parent.is_dir():
            console.error(
                f"`bake {cmd}` did not run: {bakefile_path.parent} no longer exists",
                soft_wrap=True,
                **console.VERBATIM,
            )
            raise SystemExit(1)
        try:
            with set_argv([prog_name, cmd]):
                console.cmd(" ".join(sys.argv))
                call_app_with_chdir(app=bake_app, bakefile_path=bakefile_path, prog_name=prog_name)
        except SystemExit as e:
            if e.code not in (None, 0):
                raise SystemExit(e.code if isinstance(e.code, int) else 1) from e


def _check_script_envs(obj: BakefileObject) -> None:
    start_script_env_cleanup(dry_run=obj.dry_run)
    # A standalone bakefile is checked once its env is found, against that env's real cache
    with contextlib.suppress(BakebookError, OSError):
        if obj.is_standalone_bakefile:
            return
    remove_orphaned_script_envs()
    warn_if_many_script_envs(obj.file_name)


def _print(show: Callable[[], None]) -> None:
    if has_seen_sigterm() or comes_from_interrupt(sys.exception()):
        print_unless_stuck(show)
    else:
        show()


def _print_traceback(error: Exception) -> None:
    # Typer's hook writes to the stream itself, where a full pipe is not noticed
    with console.guarded_stderr(), contextlib.redirect_stderr(unlocked(sys.stderr)):
        sys.excepthook(type(error), error, error.__traceback__)


def _print_thread_error(
    hook: Callable[[threading.ExceptHookArgs], object], args: threading.ExceptHookArgs
) -> None:
    def show() -> None:
        # never put back: another stopped thread may be about to print
        sys.stderr = unlocked(sys.stderr)
        try:
            hook(args)
        except SystemExit:  # NOSONAR a thread ends quietly on it
            pass
        except BaseException as error:  # NOSONAR
            # as Python does; an error raised here would call this hook again, without end
            with contextlib.suppress(BaseException):
                sys.stderr.write("Exception in threading.excepthook:\n")
                sys.excepthook(type(error), error, error.__traceback__)

    if has_seen_sigterm() or comes_from_interrupt(args.exc_value):
        print_thread_error(show, is_being_stopped)
    else:
        hook(args)


@contextmanager
def _thread_errors_leave_when_stuck(older: set[threading.Thread]) -> Generator[None]:
    before = threading.excepthook
    hook = partial(_print_thread_error, before)
    threading.excepthook = hook
    try:
        yield
    finally:
        # a thread still alive may yet print its error, and a hook set meanwhile may call this one
        still_alive = set(threading.enumerate()) - older
        if threading.excepthook is hook and not still_alive:
            threading.excepthook = before


def _hand_over_or_print(summary: RunSummary) -> None:
    summary_file = os.environ.get(ENV__BAKE_RUN_SUMMARY_FILE)
    if summary_file:
        # the bake that started this one prints both summaries as one
        with contextlib.suppress(OSError):
            summary.write(Path(summary_file))
            return
    _print(summary.print)


@sigterm_interrupts()
def main(handover: "Handover | None" = None):
    older = set(threading.enumerate())
    bakefile_obj = load_bakefile_object(handover, rich_markup_mode)
    _check_script_envs(bakefile_obj)

    bakefile_obj.get_bakebook(
        allow_missing=is_bakebook_optional(remaining_args=bakefile_obj.remaining_args),
        reinvoke_cli_module="bake.cli.bake",
        allow_load_error=is_version_requested(),
    )

    bakefile_obj.warn_if_no_bakebook()

    help_text = f"Run tasks from bakefile.py. Use {style.code('bakefile')} to manage it."
    if bakefile_obj.bakebook is not None and bakefile_obj.bakefile_path is not None:
        using = f"Using: {bakefile_obj.bakefile_path}"
        if bakefile_obj.resolution is not None and bakefile_obj.resolution.is_global:
            using += " (global)"
        help_text += "\n\n" + (style.dim(escape(using)) if rich_markup_mode else using)

    bake_app = typer.Typer(
        cls=DebugCommandGroup,
        help=help_text,
        epilog=AGENT_DOCS_EPILOG,
        add_completion=add_completion,
        rich_markup_mode=rich_markup_mode,
    )

    callback = bake_app_callback_with_obj(obj=bakefile_obj)
    bake_app.callback(invoke_without_command=True)(callback)

    prog_name = "bake"

    if bakefile_obj.bakebook is not None:
        bake_app.add_typer(bakefile_obj.bakebook._app)

    trace.command_start()
    try:
        with _thread_errors_leave_when_stuck(older):
            if bakefile_obj.is_chain_commands and bakefile_obj.remaining_args:
                _run_chain_commands(
                    remaining_args=bakefile_obj.remaining_args,
                    prog_name=prog_name,
                    bake_app=bake_app,
                    bakefile_path=bakefile_obj.bakefile_path,
                )
                raise SystemExit(0)
            call_app_with_chdir(
                app=bake_app, bakefile_path=bakefile_obj.bakefile_path, prog_name=prog_name
            )
    except Exception as e:
        # printed here, not by the interpreter at exit, so the run summary comes after the traceback
        _print(partial(_print_traceback, e))
        raise SystemExit(1) from None
    finally:
        _hand_over_or_print(bakefile_obj.summary)
