import importlib
import os
import sys
from contextlib import suppress
from typing import Any

from bake.utils.constants import ENV__BAKE_NESTED, ENV_NO_COLOR

# the words pydantic reads as true
_TRUE = {"1", "on", "t", "true", "y", "yes"}


# not the settings: they load pydantic, and refuse a variable that belongs to another program
class Environment:
    @property
    def github_actions(self) -> bool:
        settings = _loaded_settings()
        return _is_on("GITHUB_ACTIONS") if settings is None else settings.github_actions

    @property
    def bake_nested(self) -> bool:
        settings = _loaded_settings()
        return _is_on(ENV__BAKE_NESTED) if settings is None else settings.bake_nested

    # a nested bake prints as a local one: the bake around it holds the output and its group
    @property
    def takes_workflow_commands(self) -> bool:
        return self.github_actions and not self.bake_nested

    # for a caller that loads much anyway: `.env` counts, unless the settings refuse a value
    def read_dotenv(self) -> None:
        with suppress(ValueError, OSError):
            importlib.import_module("bake.utils.settings")

    # no-color.org: any NO_COLOR that is not empty counts
    @property
    def allows_colors(self) -> bool:
        settings = _loaded_settings()
        return not os.environ.get(ENV_NO_COLOR) if settings is None else settings.colors_enabled()


environment = Environment()


# once loaded they decide, as they also read `.env`
def _loaded_settings() -> Any:
    return getattr(sys.modules.get("bake.utils.settings"), "bake_settings", None)


def _is_on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE
