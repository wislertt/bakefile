from typing import TYPE_CHECKING, Any

from bake._lazy_exports import load

if TYPE_CHECKING:
    from bake import _params as params
    from bake.bakebook.bakebook import Bakebook, BakebookMixin, GroupKwargs
    from bake.bakebook.decorator import command
    from bake.bakebook.stepped import SteppedOptions, stepped_command, stepped_options
    from bake.bakebook.utils import parse_bake_log, serialize_bake_log
    from bake.cli.common.context import BakeCommand, Context, context
    from bake.steps.init import InitStep
    from bake.steps.steps import Skip, Step, StepFunction, StepOutcome, Steps, StepsError, Warn
    from bake.ui import argv_to_multiline_cmd, console, run_script, style
    from bake.ui.logger import (
        UNPARSABLE_LINE,
        GCPJsonSink,
        GCPLogKey,
        LogKey,
        capsys_to_logs,
        capsys_to_logs_pretty,
        capture_logs,
        capture_to_logs,
        capture_to_logs_pretty,
        count_message_in_logs,
        find_log,
        has_all_messages_in_logs,
        has_message_in_logs,
        has_messages_in_logs,
        log_capture_to_logs,
        logger,
        parse_pretty_log,
        setup_logging,
        strip_ansi,
    )
    from bake.ui.run import (
        PLAIN_OUTPUT_ENV,
        CliTask,
        CmdType,
        ParallelCliTaskRunner,
        RunError,
        SequentialCliTaskRunner,
        StrOrNoneCompletedProcess,
        run,
        spawn_env,
    )
    from bake.utils.constants import (
        DEFAULT_BAKE_LOG,
        DEFAULT_BAKE_LOG_PRETTY,
        DEFAULT_BAKE_LOG_VERBOSITY,
    )
    from bake.utils.settings import bake_settings
    from bake.utils.unwrap import unwrap

    __version__: str

__all__ = [
    "DEFAULT_BAKE_LOG",
    "DEFAULT_BAKE_LOG_PRETTY",
    "DEFAULT_BAKE_LOG_VERBOSITY",
    "PLAIN_OUTPUT_ENV",
    "UNPARSABLE_LINE",
    "BakeCommand",
    "Bakebook",
    "BakebookMixin",
    "CliTask",
    "CmdType",
    "Context",
    "GCPJsonSink",
    "GCPLogKey",
    "GroupKwargs",
    "InitStep",
    "LogKey",
    "ParallelCliTaskRunner",
    "RunError",
    "SequentialCliTaskRunner",
    "Skip",
    "Step",
    "StepFunction",
    "StepOutcome",
    "SteppedOptions",
    "Steps",
    "StepsError",
    "StrOrNoneCompletedProcess",
    "Warn",
    "__version__",
    "argv_to_multiline_cmd",
    "bake_settings",
    "capsys_to_logs",
    "capsys_to_logs_pretty",
    "capture_logs",
    "capture_to_logs",
    "capture_to_logs_pretty",
    "command",
    "console",
    "context",
    "count_message_in_logs",
    "find_log",
    "has_all_messages_in_logs",
    "has_message_in_logs",
    "has_messages_in_logs",
    "log_capture_to_logs",
    "logger",
    "params",
    "parse_bake_log",
    "parse_pretty_log",
    "run",
    "run_script",
    "serialize_bake_log",
    "setup_logging",
    "spawn_env",
    "stepped_command",
    "stepped_options",
    "strip_ansi",
    "style",
    "unwrap",
]


_SUBMODULES = {  # pre-3.15-lazy
    "bakebook": "bake.bakebook",
    "cli": "bake.cli",
    "console": "bake.ui.console",
    "manage": "bake.manage",
    "params": "bake._params",
    "style": "bake.ui.style",
    "ui": "bake.ui",
    "utils": "bake.utils",
}

_EXPORTS_BY_MODULE = {  # pre-3.15-lazy
    "bake.bakebook.bakebook": ("Bakebook", "BakebookMixin", "GroupKwargs"),
    "bake.bakebook.decorator": ("command",),
    "bake.bakebook.stepped": ("SteppedOptions", "stepped_command", "stepped_options"),
    "bake.bakebook.utils": ("parse_bake_log", "serialize_bake_log"),
    "bake.cli.common.context": ("BakeCommand", "Context", "context"),
    "bake.steps.init": ("InitStep",),
    "bake.steps.steps": (
        "Skip",
        "Step",
        "StepFunction",
        "StepOutcome",
        "Steps",
        "StepsError",
        "Warn",
    ),
    "bake.ui.logger": (
        "UNPARSABLE_LINE",
        "GCPJsonSink",
        "GCPLogKey",
        "LogKey",
        "capsys_to_logs",
        "capsys_to_logs_pretty",
        "capture_logs",
        "capture_to_logs",
        "capture_to_logs_pretty",
        "count_message_in_logs",
        "find_log",
        "has_all_messages_in_logs",
        "has_message_in_logs",
        "has_messages_in_logs",
        "log_capture_to_logs",
        "logger",
        "parse_pretty_log",
        "setup_logging",
        "strip_ansi",
    ),
    "bake.ui.run": (
        "PLAIN_OUTPUT_ENV",
        "CliTask",
        "CmdType",
        "ParallelCliTaskRunner",
        "RunError",
        "SequentialCliTaskRunner",
        "StrOrNoneCompletedProcess",
        "run",
        "spawn_env",
    ),
    "bake.ui.run.script": ("argv_to_multiline_cmd", "run_script"),
    "bake.utils.constants": (
        "DEFAULT_BAKE_LOG",
        "DEFAULT_BAKE_LOG_PRETTY",
        "DEFAULT_BAKE_LOG_VERBOSITY",
    ),
    "bake.utils.settings": ("bake_settings",),
    "bake.utils.unwrap": ("unwrap",),
}

_EXPORTS = {name: module for module, names in _EXPORTS_BY_MODULE.items() for name in names}


# pre-3.15-lazy
def __getattr__(name: str) -> Any:
    if name == "__version__":
        from bake.cli.utils.version import _get_version

        globals()["__version__"] = version = _get_version()
        return version
    if name in _SUBMODULES:
        return load(_SUBMODULES[name])
    if name in _EXPORTS:
        value = getattr(load(_EXPORTS[name]), name)
        if name != "bake_settings":  # tests patch it, and a stored mock would stay
            globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
