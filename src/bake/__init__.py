from typing import TYPE_CHECKING, Any

from bake import _params as params
from bake.bakebook.bakebook import Bakebook, BakebookMixin, GroupKwargs
from bake.bakebook.decorator import command
from bake.bakebook.utils import parse_bake_log, serialize_bake_log
from bake.cli.common.context import BakeCommand, Context, context
from bake.ui import argv_to_multiline_cmd, console, run_script, style
from bake.ui.logger import (
    UNPARSABLE_LINE,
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
    parse_pretty_log,
    setup_logging,
    strip_ansi,
)
from bake.ui.run import (
    CliTask,
    CmdType,
    ParallelCliTaskRunner,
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

if TYPE_CHECKING:
    from bake.bakebook.stepped import SteppedOptions, stepped_command, stepped_options
    from bake.steps.init import InitStep, LazyInitStep
    from bake.steps.steps import Skip, Step, StepOutcome, Steps, StepsError, Warn
    from bake.ui.logger import GCPJsonSink, GCPLogKey, logger

    __version__: str

__all__ = [
    "DEFAULT_BAKE_LOG",
    "DEFAULT_BAKE_LOG_PRETTY",
    "DEFAULT_BAKE_LOG_VERBOSITY",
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
    "LazyInitStep",
    "LogKey",
    "ParallelCliTaskRunner",
    "SequentialCliTaskRunner",
    "Skip",
    "Step",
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


_STEPPED = {  # pre-3.15-lazy
    **dict.fromkeys(
        ("SteppedOptions", "stepped_command", "stepped_options"), "bake.bakebook.stepped"
    ),
    **dict.fromkeys(
        ("Skip", "Step", "StepOutcome", "Steps", "StepsError", "Warn"), "bake.steps.steps"
    ),
    **dict.fromkeys(("InitStep", "LazyInitStep"), "bake.steps.init"),
}


# other names stay eager: the CLI imports nearly all of bake, and some hit cycles when loaded first
# pre-3.15-lazy
def __getattr__(name: str) -> Any:
    if name == "__version__":
        from bake.cli.utils.version import _get_version

        globals()["__version__"] = version = _get_version()
        return version
    # loguru loads on first use, so a run that logs nothing never imports it
    if name in ("GCPJsonSink", "GCPLogKey", "logger"):
        from bake.ui import logger as ui_logger

        return getattr(ui_logger, name)
    # the stepped engine loads only for a bakefile that uses it
    if name in _STEPPED:
        from importlib import import_module

        value = getattr(import_module(_STEPPED[name]), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
