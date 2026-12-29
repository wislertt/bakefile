import contextlib
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

import typer
from pydantic import ValidationError
from typer.main import get_command_from_info

from _bake_launcher import trace
from _bake_launcher.target_python import CliModule
from bake._typer_compat import BadParameter, MarkupMode, _expand_args
from bake.bakebook.get import (
    BakefileResolution,
    get_bakebook_from_target_dir_path,
    resolve_bakefile_path,
)
from bake.bakebook.utils import parse_bake_log
from bake.manage.find_python import is_standalone_bakefile
from bake.ui import console
from bake.ui.look import total_line
from bake.ui.summary import RunSummary
from bake.utils.constants import (
    DEFAULT_BAKE_LOG_PRETTY,
    DEFAULT_BAKE_LOG_VERBOSITY,
    DEFAULT_BAKEBOOK_NAME,
    DEFAULT_CHDIR,
    DEFAULT_DRY_RUN,
    DEFAULT_FILE_NAME,
    DEFAULT_IS_CHAIN_COMMAND,
    GET_BAKEFILE_OBJECT,
    get_default_bake_log,
)
from bake.utils.exceptions import BakebookError, BakefileNotFoundError, ProjectSyncedError
from bake.utils.settings import _LOG_LEVELS_TO_VERBOSITY, bake_settings

from .exception_handler import typer_exception_handler
from .params import (
    BakebookNameOption,
    BakeLogOption,
    BakeLogPrettyOption,
    ChdirOption,
    DryRunOption,
    FileNameOption,
    GlobalOption,
    IsChainCommandsOption,
    RemainingArgsArgument,
    VerbosityOption,
    validate_file_name,
)
from .reinvocation import _reinvoke_with_detected_python, restart_after_sync

if TYPE_CHECKING:
    from _bake_launcher.handover import Handover
    from _bake_launcher.target_python import TargetPythonLookup
    from bake.bakebook.bakebook import Bakebook

logger = logging.getLogger(__name__)


@dataclass
class BakefileObject:
    chdir: Path | None
    file_name: str
    bakebook_name: str
    use_global: bool = False
    bakefile_path: Path | None = None
    resolution: BakefileResolution | None = None
    invocation_dir: Path = field(default_factory=Path.cwd)
    bakebook: "Bakebook | None" = None
    bake_log_verbosity: int = DEFAULT_BAKE_LOG_VERBOSITY
    dry_run: bool = DEFAULT_DRY_RUN
    show_output: bool = False
    bake_log: str | None = None
    bake_log_pretty: bool = DEFAULT_BAKE_LOG_PRETTY
    remaining_args: list[str] | None = None
    is_chain_commands: bool = DEFAULT_IS_CHAIN_COMMAND
    summary: RunSummary = field(default_factory=RunSummary)
    target_lookup: "TargetPythonLookup | None" = None

    def __post_init__(self):
        validate_file_name(self.file_name)

    @property
    def is_standalone_bakefile(self) -> bool:
        if self.bakefile_path is None:
            return False
        return is_standalone_bakefile(self.bakefile_path)

    def resolve_bakefile_path(self) -> Path | None:
        if self.bakefile_path is not None:
            return self.bakefile_path

        with contextlib.suppress(BakefileNotFoundError):
            self._resolve()

        return self.bakefile_path

    def use_resolution(self, resolution: BakefileResolution) -> None:
        self.resolution = resolution
        self.bakefile_path = resolution.path

    def _resolve(self) -> Path:
        self.resolution = resolve_bakefile_path(
            chdir=self.chdir, file_name=self.file_name, use_global=self.use_global
        )
        self.bakefile_path = self.resolution.path
        return self.bakefile_path

    @property
    def start_dir(self) -> Path:
        return self.invocation_dir / (self.chdir or ".")

    @property
    def search_dir(self) -> Path:
        if self.resolution is not None:
            return self.resolution.searched[0]
        return self.start_dir.resolve()

    def _enter_target_python(self, cli_module: CliModule) -> None:
        # exits with the child's code when another Python has to run the command
        _reinvoke_with_detected_python(
            self.bakefile_path,
            cli_module=cli_module,
            cwd=self.invocation_dir,
            lookup=self.target_lookup,
        )
        trace.handover("in_process")

    def _load_bakebook(
        self, bakefile_path: Path, restart: Callable[[], NoReturn] | None
    ) -> "Bakebook":
        try:
            return get_bakebook_from_target_dir_path(
                target_dir_path=bakefile_path, bakebook_name=self.bakebook_name
            )
        except ProjectSyncedError:
            if restart is None:
                raise
            restart()

    def get_bakebook(
        self,
        allow_missing: bool,
        reinvoke_cli_module: CliModule | None = None,
        allow_load_error: bool = False,
    ):
        if self.bakebook is not None:
            return

        restart = None
        if reinvoke_cli_module is not None:
            self._enter_target_python(reinvoke_cli_module)
            if self.bakefile_path is not None:
                # built before the load: the sync may replace bake on disk, under its lazy imports
                restart = restart_after_sync(
                    self.bakefile_path, cli_module=reinvoke_cli_module, cwd=self.invocation_dir
                )

        try:
            bakefile_path = self.bakefile_path or self._resolve()
            if self.resolution is not None and not self.resolution.found:
                raise BakefileNotFoundError(self.resolution.not_found_message())
            self.bakebook = self._load_bakebook(bakefile_path, restart)
        except BakefileNotFoundError as e:
            if allow_missing:
                return
            console.error(str(e))
            raise SystemExit(1) from e
        except BakebookError as e:
            # a cause is a load error (e.g. in the constructor): shown even for help
            if allow_missing and (e.__cause__ is None or allow_load_error):
                logger.debug("Bakebook load failed", exc_info=e)
                return
            self._print_bakebook_error(e)
            raise SystemExit(1) from e

    @staticmethod
    def _print_load_failure(exc: BaseException) -> None:
        failure = total_line(exc.__class__.__name__, "the bakebook did not load", 1)
        console.text(failure)
        console.details("\n".join([str(exc), *getattr(exc, "__notes__", ())]))

    def _print_bakebook_error(self, e: BakebookError) -> None:
        exc_to_show = e.__cause__ if e.__cause__ else e

        # ImportError/ModuleNotFoundError: common, self-explanatory
        # (missing dependency even after sync) — one line beats a traceback
        if exc_to_show.__class__ in {
            ValidationError,
            BakebookError,
            ImportError,
            ModuleNotFoundError,
        }:
            self._print_load_failure(exc_to_show)
            if isinstance(exc_to_show, ModuleNotFoundError) and self.is_standalone_bakefile:
                console.text(
                    "Check that the inline header lists the package, then run `bakefile lock`.",
                )
            console.text(f"Searched in: {self.search_dir}\n")
        elif self.bake_log_verbosity < 1:
            self._print_load_failure(exc_to_show)
            console.text("Run with -v for the traceback.")
        else:
            # pre-3.15-lazy
            from rich.traceback import Traceback

            with console.guarded_stderr():
                console.err.print(
                    Traceback.from_exception(
                        type(exc_to_show), exc_to_show, exc_to_show.__traceback__
                    )
                )

    def warn_if_no_bakebook(self):
        if self.bakebook is None:
            console.warning(f"Bakebook `{self.bakebook_name}` not found in `{self.file_name}`")
            if self.resolution is not None and not self.resolution.found:
                console.text(self.resolution.not_found_message(), stderr=False)
            else:
                console.text(f"Searched in: {self.search_dir}", stderr=False)
            console.text(
                "Run `bake -vvv <command>` for details if the bakefile failed to load.\n",
                stderr=False,
            )

    def bootstrap_logging(self) -> None:
        bake_settings.bootstrap_bake_logging(
            bake_log=self.bake_log,
            default_bake_log=get_default_bake_log(self.file_name),
            verbosity=self.bake_log_verbosity,
            bake_log_pretty=self.bake_log_pretty,
        )


bakefile_obj_app = typer.Typer()


def get_args(args: list[str] | None = None, windows_expand_args: bool = True) -> list[str]:
    if args is None:
        args = sys.argv[1:]

        # Covered in Click tests
        if os.name == "nt" and windows_expand_args:  # pragma: no cover
            args = _expand_args(args)
    else:
        args = list(args)

    return args


def bakefile_obj_app_args(
    args: list[str] | None = None,
    windows_expand_args: bool = True,
) -> list[str]:
    # source from https://github.com/fastapi/typer/blob/b7f39eaad60141988f5d9a58df72c44d6128cd53/typer/core.py#L175-L185

    args = get_args(args=args, windows_expand_args=windows_expand_args)

    prohibited_non_bakefile_obj_app_args: list[str] = ["--help", "--version"]

    args = [arg for arg in args if arg not in prohibited_non_bakefile_obj_app_args]
    return args


def is_version_requested() -> bool:
    return "--version" in get_args()


def is_bakebook_optional(remaining_args: list[str] | None) -> bool:
    args = get_args()

    some_args: list[str] = ["--help", "--version"]
    is_some_args = len([arg for arg in args if arg in some_args]) > 0
    return is_some_args or remaining_args is None or remaining_args == []


@bakefile_obj_app.command(
    name=GET_BAKEFILE_OBJECT,
    hidden=True,
    context_settings={
        "allow_extra_args": True,
        "allow_interspersed_args": False,
        "ignore_unknown_options": True,
    },
)
def _get_bakefile_object(
    ctx: typer.Context,
    chdir: ChdirOption = DEFAULT_CHDIR,
    file_name: FileNameOption = DEFAULT_FILE_NAME,
    bakebook_name: BakebookNameOption = DEFAULT_BAKEBOOK_NAME,
    use_global: GlobalOption = False,
    is_chain_commands: IsChainCommandsOption = DEFAULT_IS_CHAIN_COMMAND,
    remaining_args: RemainingArgsArgument = None,
    bake_log_verbosity: VerbosityOption = None,
    dry_run: DryRunOption = DEFAULT_DRY_RUN,
    bake_log: BakeLogOption = None,
    bake_log_pretty: BakeLogPrettyOption = DEFAULT_BAKE_LOG_PRETTY,
) -> BakefileObject:
    _ = ctx

    if use_global and chdir is not None:
        raise BadParameter("-g/--global cannot be used with -C/--chdir")

    if bake_log_verbosity is not None:
        effective_bake_log_verbosity = bake_log_verbosity
    elif bake_log is not None:
        effective_bake_log_verbosity = _LOG_LEVELS_TO_VERBOSITY[
            int(min(parse_bake_log(bake_log).values()))
        ]
    else:
        effective_bake_log_verbosity = DEFAULT_BAKE_LOG_VERBOSITY

    return BakefileObject(
        chdir=chdir,
        file_name=file_name,
        bakebook_name=bakebook_name,
        use_global=use_global,
        bake_log_verbosity=effective_bake_log_verbosity,
        dry_run=dry_run,
        bake_log=bake_log,
        bake_log_pretty=bake_log_pretty,
        remaining_args=remaining_args,
        is_chain_commands=is_chain_commands,
    )


def get_bakefile_object(rich_markup_mode: MarkupMode) -> BakefileObject:
    with typer_exception_handler(standalone_mode=True, rich_markup_mode=rich_markup_mode):
        args = bakefile_obj_app_args()

        for registered_command in bakefile_obj_app.registered_commands:
            if registered_command.name != GET_BAKEFILE_OBJECT:
                continue

            command = get_command_from_info(
                registered_command,
                pretty_exceptions_short=bakefile_obj_app.pretty_exceptions_short,
                rich_markup_mode=bakefile_obj_app.rich_markup_mode,
            )

            with command.make_context(info_name=GET_BAKEFILE_OBJECT, args=args) as ctx:
                bakefile_obj = command.invoke(ctx)
                if not isinstance(bakefile_obj, BakefileObject):
                    msg = (
                        f"Expected `bakefile_obj` to be an instance of "
                        f"{BakefileObject.__name__}, got {type(bakefile_obj).__name__}"
                    )
                    raise TypeError(msg)
                return bakefile_obj

    raise RuntimeError(
        f"Failed to find the `{GET_BAKEFILE_OBJECT}` command in registered commands. "
        f"This should never happen - please report this bug."
    )


def load_bakefile_object(
    handover: "Handover | None", rich_markup_mode: MarkupMode
) -> BakefileObject:
    trace.phase("main")
    bakefile_obj = get_bakefile_object(rich_markup_mode=rich_markup_mode)
    bakefile_obj.bootstrap_logging()
    if handover is None:
        bakefile_obj.resolve_bakefile_path()
    else:
        bakefile_obj.use_resolution(handover.resolution)
        bakefile_obj.target_lookup = handover.lookup
    trace.resolved(
        bakefile_obj.bakefile_path, bakefile_obj.bakebook_name, bakefile_obj.invocation_dir
    )
    return bakefile_obj
