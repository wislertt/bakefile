import sys
from types import ModuleType
from typing import TYPE_CHECKING, Any

from bake._lazy_exports import function_over_submodule, load

if TYPE_CHECKING:
    from bake.ui import console, params
    from bake.ui.logger.setup import setup_logging
    from bake.ui.run import run, run_uv
    from bake.ui.run.script import argv_to_multiline_cmd, run_script

__all__ = [
    "argv_to_multiline_cmd",
    "console",
    "params",
    "run",
    "run_script",
    "run_uv",
    "setup_logging",
]

_SUBMODULES = ("console", "logger", "look", "params", "style", "summary")  # pre-3.15-lazy

_EXPORTS = {  # pre-3.15-lazy
    "argv_to_multiline_cmd": "bake.ui.run.script",
    "run_script": "bake.ui.run.script",
    "run_uv": "bake.ui.run",
    "setup_logging": "bake.ui.logger.setup",
}


class _Ui(ModuleType):
    run = function_over_submodule(__name__, "run")


sys.modules[__name__].__class__ = _Ui


# pre-3.15-lazy
def __getattr__(name: str) -> Any:
    if name in _SUBMODULES:
        return load(f"{__name__}.{name}")
    if name in _EXPORTS:
        globals()[name] = value = getattr(load(_EXPORTS[name]), name)
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
