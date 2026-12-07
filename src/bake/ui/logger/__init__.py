from typing import TYPE_CHECKING, Any

from bake.ui.logger.capsys import (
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
    strip_ansi,
)
from bake.ui.logger.keys import UNPARSABLE_LINE, LogKey
from bake.ui.logger.setup import setup_logging

if TYPE_CHECKING:
    from loguru import logger

    from bake.ui.logger.gcp import GCPJsonSink, GCPLogKey

__all__ = [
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
]


# pre-3.15-lazy
def __getattr__(name: str) -> Any:
    # loguru loads on first use, so a run that logs nothing never imports it
    if name == "logger":
        from loguru import logger

        return logger
    if name in ("GCPJsonSink", "GCPLogKey"):
        from bake.ui.logger import gcp

        return getattr(gcp, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
