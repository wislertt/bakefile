from pathlib import Path

from _bake_launcher.options import DEFAULT_BAKEBOOK_NAME as DEFAULT_BAKEBOOK_NAME
from _bake_launcher.options import DEFAULT_FILE_NAME

# the launcher cannot import bake, so these strings live in _bake_launcher
from _bake_launcher.trace import ENV__BAKE_NESTED as ENV__BAKE_NESTED
from _bake_launcher.trace import ENV__BAKE_REINVOKED as ENV__BAKE_REINVOKED
from _bake_launcher.trace import ENV__BAKE_STARTUP_TRACE as ENV__BAKE_STARTUP_TRACE
from _bake_launcher.trace import INTERNAL_ENV_PREFIX as INTERNAL_ENV_PREFIX

# Default value
DEFAULT_CHDIR: Path | None = None
DEFAULT_FILE_NAME_BASE = DEFAULT_FILE_NAME.replace(".py", "")
DEFAULT_IS_CHAIN_COMMAND = False
DEFAULT_BAKE_LOG_BASE = "warning,bake=debug,bakelib=debug"
DEFAULT_BAKE_LOG_VERBOSITY = 0
DEFAULT_DRY_RUN = False
DEFAULT_BAKE_LOG_PRETTY = True


def get_default_bake_log(file_name_base: str = DEFAULT_FILE_NAME_BASE) -> str:
    module_name = file_name_base.replace(".py", "")
    return f"{DEFAULT_BAKE_LOG_BASE},{module_name}=debug"


DEFAULT_BAKE_LOG = get_default_bake_log()

ENV_NO_COLOR = "NO_COLOR"
# Internal variables: one bake process sets them for another (CODING_STANDARDS.md)
ENV__BAKE_RUN_SUMMARY_FILE = "_BAKE_RUN_SUMMARY_FILE"
ENV__BAKE_PROJECT_SYNCED = "_BAKE_PROJECT_SYNCED"
ENV__BAKE_CONCURRENCY_BUDGET = "_BAKE_CONCURRENCY_BUDGET"
ENV__BAKE_ROW_WIDTH = "_BAKE_ROW_WIDTH"

# CLI command names
CMD_BAKE = "bake"
CMD_BAKEFILE = "bakefile"
CMD_INIT = "init"
CMD_ADD_INLINE = "add-inline"
CMD_LINT = "lint"

# Bakefile app command name
GET_BAKEFILE_OBJECT = "get_bakefile_object"

# Others
BAKEBOOK_NAME_IN_SAMPLES = "__bakebook__"
BAKE_COMMAND_KWARGS = "_bake_command_kwargs"
# on a decorated command: wraps an undecorated override of it with the same settings at registration
BAKE_REDECORATE = "_bake_redecorate"
# on an override wrapped at registration: the class whose decorated method gave it its settings
BAKE_REDECORATED_FROM = "_bake_redecorated_from"
# on a lazy_init that runs once per bakebook
BAKE_LAZY_INIT_GUARD = "_bake_lazy_init_guard"
