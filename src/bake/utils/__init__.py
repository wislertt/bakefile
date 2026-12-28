import sys
from types import ModuleType
from typing import TYPE_CHECKING, Any

from bake._lazy_exports import function_over_submodule, load
from bake.utils.constants import (
    DEFAULT_BAKEBOOK_NAME,
    DEFAULT_FILE_NAME,
    ENV__BAKE_CONCURRENCY_BUDGET,
    ENV__BAKE_PROJECT_SYNCED,
    ENV__BAKE_REINVOKED,
    ENV__BAKE_RUN_SUMMARY_FILE,
    ENV_NO_COLOR,
    INTERNAL_ENV_PREFIX,
)
from bake.utils.exceptions import BakebookError, BaseBakefileError

if TYPE_CHECKING:
    from bake.utils.settings import PlatformType, bake_settings
    from bake.utils.unwrap import unwrap

__all__ = [
    "DEFAULT_BAKEBOOK_NAME",
    "DEFAULT_FILE_NAME",
    "ENV_NO_COLOR",
    "ENV__BAKE_CONCURRENCY_BUDGET",
    "ENV__BAKE_PROJECT_SYNCED",
    "ENV__BAKE_REINVOKED",
    "ENV__BAKE_RUN_SUMMARY_FILE",
    "INTERNAL_ENV_PREFIX",
    "BakebookError",
    "BaseBakefileError",
    "PlatformType",
    "bake_settings",
    "unwrap",
]


class _Utils(ModuleType):
    unwrap = function_over_submodule(__name__, "unwrap")


sys.modules[__name__].__class__ = _Utils


# pre-3.15-lazy
def __getattr__(name: str) -> Any:
    if name in ("PlatformType", "bake_settings", "settings"):
        settings = load("bake.utils.settings")
        return settings if name == "settings" else getattr(settings, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
