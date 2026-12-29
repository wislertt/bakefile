import logging
import os
import sys
from contextvars import ContextVar
from datetime import tzinfo
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import Field, PrivateAttr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from _bake_launcher.resolution import global_bake_dir
from _bake_launcher.settings import DEFAULT_SCRIPT_ENV_WARN_LIMIT, InvalidSettingsError
from bake.bakebook.utils import parse_bake_log
from bake.ui.logger import deferred
from bake.utils.constants import ENV__BAKE_CONCURRENCY_BUDGET as ENV__BAKE_CONCURRENCY_BUDGET
from bake.utils.constants import ENV__BAKE_NESTED as ENV__BAKE_NESTED
from bake.utils.constants import ENV__BAKE_PROJECT_SYNCED as ENV__BAKE_PROJECT_SYNCED
from bake.utils.constants import ENV__BAKE_REINVOKED as ENV__BAKE_REINVOKED
from bake.utils.constants import ENV__BAKE_ROW_WIDTH as ENV__BAKE_ROW_WIDTH
from bake.utils.constants import ENV__BAKE_RUN_SUMMARY_FILE as ENV__BAKE_RUN_SUMMARY_FILE
from bake.utils.constants import ENV__BAKE_STARTUP_TRACE as ENV__BAKE_STARTUP_TRACE
from bake.utils.constants import ENV_NO_COLOR as ENV_NO_COLOR
from bake.utils.constants import INTERNAL_ENV_PREFIX as INTERNAL_ENV_PREFIX

if TYPE_CHECKING:
    from bake.ui.logger.utils import JsonSink, PrettyLogFormatter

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


def _verbosity_showing(level: int) -> int:
    shown_at = (v for v, floor in sorted(_VERBOSITY_TO_LOG_LEVEL.items()) if floor <= level)
    return next(shown_at, max(_VERBOSITY_TO_LOG_LEVEL))


class BakeSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
        # Empty env vars count as unset (no-color.org: "NO_COLOR=" must not
        # disable color; also avoids "" bool-parsing crashes).
        env_ignore_empty=True,
        hide_input_in_errors=True,
    )

    ci: bool = False
    github_actions: bool = False
    github_event_name: str | None = None
    # pre-commit sets PRE_COMMIT for the hooks it runs
    pre_commit: bool = False
    no_color: bool = False
    platform: PlatformType = Field(default_factory=_detect_platform)
    bake_reinvoked: bool = Field(default=False, alias=ENV__BAKE_REINVOKED)
    bake_nested: bool = Field(default=False, alias=ENV__BAKE_NESTED)
    bake_project_synced: Path | None = Field(default=None, alias=ENV__BAKE_PROJECT_SYNCED)
    bake_config_dir: Path | None = None
    xdg_config_home: Path | None = None
    # up to ~0.15 GB per env with bakefile[lib], so this warns at roughly 5 GB
    bake_script_env_warn_limit: Annotated[int, Field(ge=0)] = DEFAULT_SCRIPT_ENV_WARN_LIMIT
    # held process-wide so every later setup_bake_logging, a bakebook's override too, gets them
    _cli_log_verbosity: int | None = PrivateAttr(default=None)  # NOSONAR
    _cli_bake_log: str | None = PrivateAttr(default=None)  # NOSONAR

    @property
    def global_bake_dir(self) -> Path:
        return global_bake_dir(self.bake_config_dir, self.xdg_config_home)

    def colors_enabled(self) -> bool:
        # the field holds what `.env` said at startup, and a program may set the variable later
        if self.no_color:
            return False
        return os.environ.get(ENV_NO_COLOR, "") == ""

    def github_actions_workflow_commands(self) -> bool:
        # a nested bake prints as a local one: the bake around it holds the output and its group
        return self.github_actions and not self.bake_nested

    def bootstrap_bake_logging(
        self, bake_log: str | None, default_bake_log: str, verbosity: int, bake_log_pretty: bool
    ) -> None:
        armed = deferred.bootstrap_logging(
            level_per_module=parse_bake_log(default_bake_log if bake_log is None else bake_log),
            is_pretty_log=bake_log_pretty,
            global_min_log_level=_VERBOSITY_TO_LOG_LEVEL[verbosity],
        )
        if armed:
            self._cli_log_verbosity = verbosity
            self._cli_bake_log = bake_log

    def setup_bake_logging(
        self,
        bake_log: str,
        verbosity: int,
        bake_log_pretty: bool,
        thread_local_context: dict[str, ContextVar[Any]] | None = None,
        json_sink_class: "type[JsonSink] | None" = None,
        pretty_log_formatter_class: "type[PrettyLogFormatter] | None" = None,
        timezone: tzinfo | None = None,
    ) -> None:
        if self._cli_log_verbosity is not None:
            verbosity = self._cli_log_verbosity
        if self._cli_bake_log is not None:
            bake_log = self._cli_bake_log
        deferred.lazy_setup_logging(
            level_per_module=parse_bake_log(bake_log),
            thread_local_context=thread_local_context,
            is_pretty_log=bake_log_pretty,
            json_sink_class=json_sink_class,
            pretty_log_formatter_class=pretty_log_formatter_class,
            timezone=timezone,
            global_min_log_level=_VERBOSITY_TO_LOG_LEVEL[verbosity],
        )

    def _reset_logging(self) -> None:
        self._cli_log_verbosity = None
        self._cli_bake_log = None
        deferred._reset_logging_guards()


def _read_bake_settings() -> BakeSettings:
    try:
        return BakeSettings()
    except ValidationError as exc:
        # from None: the error may end up in a public CI log, and pydantic's keeps the value
        raise InvalidSettingsError(
            "\n".join(
                f"Invalid environment variable {str(error['loc'][0]).upper()} "
                f"(it may be set in .env): {error['msg']}"
                for error in exc.errors(include_input=False, include_url=False)
            )
        ) from None


bake_settings = _read_bake_settings()
# read once into settings; any process started from here (a nested bake too) starts fresh
os.environ.pop(ENV__BAKE_REINVOKED, None)
os.environ.pop(ENV__BAKE_PROJECT_SYNCED, None)
