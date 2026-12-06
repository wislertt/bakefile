import logging
import os
import sys
from contextvars import ContextVar
from datetime import tzinfo
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, PrivateAttr
from pydantic_settings import BaseSettings, SettingsConfigDict

# the launcher cannot import bake, so these strings live in _bake_launcher
from _bake_launcher.trace import ENV__BAKE_REINVOKED as ENV__BAKE_REINVOKED
from _bake_launcher.trace import ENV__BAKE_STARTUP_TRACE as ENV__BAKE_STARTUP_TRACE
from bake.bakebook.utils import parse_bake_log
from bake.ui.logger.setup import setup_logging
from bake.ui.logger.utils import JsonSink, PrettyLogFormatter

ENV_NO_COLOR = "NO_COLOR"
# Internal variables: one bake process sets them for another (CODING_STANDARDS.md)
INTERNAL_ENV_PREFIX = "_BAKE_"
ENV__BAKE_RUN_SUMMARY_FILE = "_BAKE_RUN_SUMMARY_FILE"
ENV__BAKE_CONCURRENCY_BUDGET = "_BAKE_CONCURRENCY_BUDGET"
ENV__BAKE_ROW_WIDTH = "_BAKE_ROW_WIDTH"
ENV__BAKE_NESTED = "_BAKE_NESTED"

PlatformType = Literal["macos", "linux", "windows", "other"]


def _detect_platform() -> PlatformType:
    if sys.platform == "darwin":
        return "macos"
    elif sys.platform == "linux":
        return "linux"
    elif sys.platform == "win32":
        return "windows"
    return "other"


_VERBOSITY_TO_LOG_LEVEL: dict[int, int] = {
    0: logging.CRITICAL + 1,
    1: logging.WARNING,
    2: logging.INFO,
    3: logging.DEBUG,
}
_LOG_LEVELS_TO_VERBOSITY: dict[int, int] = {v: k for k, v in _VERBOSITY_TO_LOG_LEVEL.items()}


class BakeSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
        # Empty env vars count as unset (no-color.org: "NO_COLOR=" must not
        # disable color; also avoids "" bool-parsing crashes).
        env_ignore_empty=True,
    )

    ci: bool = False
    github_actions: bool = False
    no_color: bool = False
    platform: PlatformType = Field(default_factory=_detect_platform)
    bake_reinvoked: bool = Field(default=False, alias=ENV__BAKE_REINVOKED)
    bake_nested: bool = Field(default=False, alias=ENV__BAKE_NESTED)
    bake_config_dir: Path | None = None
    xdg_config_home: Path | None = None
    # up to ~0.15 GB per env with bakefile[lib], so this warns at roughly 5 GB
    bake_script_env_warn_limit: Annotated[int, Field(ge=0)] = 35
    _bake_logging_setup: bool = PrivateAttr(default=False)

    @property
    def global_bake_dir(self) -> Path:
        if self.bake_config_dir is not None:
            return self.bake_config_dir.expanduser()
        # The XDG Base Directory spec says to ignore relative paths
        if self.xdg_config_home is not None and self.xdg_config_home.expanduser().is_absolute():
            return self.xdg_config_home.expanduser() / "bake"
        return Path.home() / ".config" / "bake"

    def colors_enabled(self) -> bool:
        # Permission gate for color output: False is absolute; True only
        # permits (per-call knobs like console no_color= or run(color=False)
        # can still opt out). The field is a sticky off-switch (env/.env at
        # startup); the live env read keeps runtime changes working.
        if self.no_color:
            return False
        return os.environ.get(ENV_NO_COLOR, "") == ""

    def github_actions_workflow_commands(self) -> bool:
        # a nested bake prints as a local one: the bake around it holds the output and its group
        return self.github_actions and not self.bake_nested

    def setup_bake_logging(
        self,
        bake_log: str,
        verbosity: int,
        bake_log_pretty: bool,
        thread_local_context: dict[str, ContextVar[Any]] | None = None,
        json_sink_class: type[JsonSink] | None = None,
        pretty_log_formatter_class: type[PrettyLogFormatter] | None = None,
        timezone: tzinfo | None = None,
    ) -> None:
        if self._bake_logging_setup:
            return

        setup_logging(
            level_per_module=parse_bake_log(bake_log),
            thread_local_context=thread_local_context,
            is_pretty_log=bake_log_pretty,
            json_sink_class=json_sink_class,
            pretty_log_formatter_class=pretty_log_formatter_class,
            timezone=timezone,
            global_min_log_level=_VERBOSITY_TO_LOG_LEVEL[verbosity],
        )
        self._bake_logging_setup = True


bake_settings = BakeSettings()
# read once into settings; any process started from here (a nested bake too) starts fresh
os.environ.pop(ENV__BAKE_REINVOKED, None)
