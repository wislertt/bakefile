import shlex
import subprocess
from typing import Literal, Unpack, overload

from uv import find_uv_bin

from bake.ui.run.apart import load
from bake.ui.run.main import StrOrNoneCompletedProcess, run
from bake.ui.run.options import RunUvKwargs, refuse_unknown
from bake.ui.run.result import CapturedProcess


@overload
def run_uv(
    cmd: list[str] | tuple[str, ...],
    *,
    capture_output: Literal[True] = True,
    **kwargs: Unpack[RunUvKwargs],
) -> CapturedProcess: ...


@overload
def run_uv(
    cmd: list[str] | tuple[str, ...],
    *,
    capture_output: Literal[False],
    **kwargs: Unpack[RunUvKwargs],
) -> subprocess.CompletedProcess[None]: ...


def run_uv(
    cmd: list[str] | tuple[str, ...],
    *,
    capture_output: bool = True,
    **kwargs: Unpack[RunUvKwargs],
) -> StrOrNoneCompletedProcess:
    load("uv")
    refuse_unknown("run_uv", kwargs, RunUvKwargs.__optional_keys__)
    # a redacted call names nothing of the command
    echo_cmd = None if kwargs.get("redact") else shlex.join(["uv", *cmd])
    return run([find_uv_bin(), *cmd], capture_output=capture_output, echo_cmd=echo_cmd, **kwargs)
