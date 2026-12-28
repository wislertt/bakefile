from typing import TYPE_CHECKING, Any

from bake._lazy_exports import load

if TYPE_CHECKING:
    from bake.ui.run import main
    from bake.ui.run.batch import (
        CliTask,
        CompletedCliTask,
        ParallelCliTaskRunner,
        SequentialCliTaskRunner,
        spawn_env,
    )
    from bake.ui.run.main import (
        PLAIN_OUTPUT_ENV,
        CmdType,
        StrOrNoneCompletedProcess,
        SubprocessEnv,
        run,
        run_lines,
    )
    from bake.ui.run.result import CapturedProcess, RunError
    from bake.ui.run.script import run_script
    from bake.ui.run.uv import run_uv

# loaded with the package: every other module of a run is loaded through it
load("bake.ui.run.apart")

__all__ = [
    "PLAIN_OUTPUT_ENV",
    "CapturedProcess",
    "CliTask",
    "CmdType",
    "CompletedCliTask",
    "ParallelCliTaskRunner",
    "RunError",
    "SequentialCliTaskRunner",
    "StrOrNoneCompletedProcess",
    "SubprocessEnv",
    "main",
    "run",
    "run_lines",
    "run_script",
    "run_uv",
    "spawn_env",
]

_EXPORTS_BY_MODULE = {  # pre-3.15-lazy
    "bake.ui.run.batch": (
        "CliTask",
        "CompletedCliTask",
        "ParallelCliTaskRunner",
        "SequentialCliTaskRunner",
        "spawn_env",
    ),
    "bake.ui.run.main": (
        "PLAIN_OUTPUT_ENV",
        "CmdType",
        "StrOrNoneCompletedProcess",
        "SubprocessEnv",
        "run",
        "run_lines",
    ),
    "bake.ui.run.result": ("CapturedProcess", "RunError"),
    "bake.ui.run.script": ("run_script",),
    "bake.ui.run.uv": ("run_uv",),
}

_EXPORTS = {name: module for module, names in _EXPORTS_BY_MODULE.items() for name in names}


# pre-3.15-lazy
def __getattr__(name: str) -> Any:
    if name == "main":
        return load("bake.ui.run.main")
    if name in _EXPORTS:
        return getattr(load(_EXPORTS[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
