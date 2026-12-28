import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from typing_extensions import TypedDict

CmdType = str | os.PathLike[str] | Sequence[str | os.PathLike[str]]

#: Variables added to the command's environment; ``None`` removes an inherited one.
SubprocessEnv = Mapping[str, str | None]

REDACTED = "<redacted>"


class _CommonRunKwargs(TypedDict, total=False):
    # what every way of running takes beside capture_output; the defaults live on Options
    check: bool
    stream: bool | None
    cwd: Path | str | None
    env: SubprocessEnv | None
    input: str | bytes | None
    stdin: int | IO[Any] | None
    timeout: float | None
    interactive: bool
    redact: bool
    echo: bool
    dry_run: bool | None
    collapse: bool


class RunKwargs(_CommonRunKwargs, total=False, closed=True):
    echo_cmd: str | None


# run_uv names its command itself
class RunUvKwargs(_CommonRunKwargs, total=False, closed=True):
    pass


# by the name the caller typed: without it, Python names what the options are handed on to
def refuse_unknown(function: str, given: Mapping[str, Any], known: frozenset[str]) -> None:
    for name in given:
        if name not in known:
            raise TypeError(f"{function}() got an unexpected keyword argument {name!r}")


# no repr: it would hold the input and the environment
@dataclass(frozen=True, kw_only=True, repr=False)
class Options:
    check: bool = True
    capture_output: bool = False
    stream: bool | None = None
    cwd: Path | str | None = None
    env: SubprocessEnv | None = None
    input: str | bytes | None = None
    stdin: int | IO[Any] | None = None
    timeout: float | None = None
    interactive: bool = False
    redact: bool = False
    echo: bool = True
    echo_cmd: str | None = None
    dry_run: bool | None = False
    collapse: bool = False

    def __post_init__(self) -> None:
        # a truthy secret in the wrong place must neither count as True nor be shown
        if self.redact is not True and self.redact is not False:
            raise TypeError("redact is True or False")
        self._refuse_with_interactive()
        if self.input is not None and self.stdin is not None:
            raise ValueError("input and stdin both set the command's stdin; keep one.")
        if self.redact and (self.stream or self.collapse):
            option = "stream=True" if self.stream else "collapse=True"
            raise ValueError(
                f"redact=True hides the output, so it cannot go with {option}. "
                'To hide only the command, use echo_cmd="..." instead of redact.'
            )
        if self.collapse and self.stream is False:
            raise ValueError("collapse=True shows the output in a window; drop stream=False.")

    def _refuse_with_interactive(self) -> None:
        if not self.interactive:
            return
        refused = {
            "capture_output=True": self.capture_output,
            f"stream={self.stream}": self.stream is not None,
            "collapse=True": self.collapse,
            "input": self.input is not None,
            "redact=True": self.redact,
        }
        for option, is_set in refused.items():
            if is_set:
                hint = '; use echo_cmd="..." to hide the command.' if self.redact else ""
                raise ValueError(
                    f"`interactive=True` cannot take `{option}`: the command writes straight "
                    f"to the terminal, bake never reads its output{hint}"
                )

    @property
    def shows_output(self) -> bool:
        if self.redact:
            return False
        if self.stream is None:
            return self.collapse or not self.capture_output
        return self.stream
