import contextlib
import os
import sys
import time
from collections.abc import Sequence
from typing import Literal

# Internal (CODING_STANDARDS.md): the launcher cannot import bake.utils.settings, so the
# strings live here and settings re-exports them
ENV__BAKE_STARTUP_TRACE = "_BAKE_STARTUP_TRACE"
ENV__BAKE_REINVOKED = "_BAKE_REINVOKED"
ENV__BAKE_NESTED = "_BAKE_NESTED"
INTERNAL_ENV_PREFIX = "_BAKE_"

Purpose = Literal["probe", "uv", "reinvoke"]
HandoverMode = Literal["reinvoke", "in_process"]
LauncherPath = Literal["fast", "fallback"]

_path = os.environ.get(ENV__BAKE_STARTUP_TRACE) or None
# read at import: the re-invoked process removes the marker from its environment later
_role = "reinvoked" if os.environ.get(ENV__BAKE_REINVOKED) else "first"


def enabled() -> bool:
    return _path is not None


def _write(event: str, **fields: object) -> None:
    if _path is None:
        return
    import json

    line = {"event": event, "pid": os.getpid(), "role": _role, "time": time.time(), **fields}
    with contextlib.suppress(OSError), open(_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def phase(name: str) -> None:
    _write("phase", name=name)


def subprocess_started(argv: Sequence[object], purpose: Purpose) -> None:
    _write("subprocess", argv=[str(a) for a in argv], purpose=purpose)


def resolved(bakefile: object, book: str, invocation_dir: object) -> None:
    _write(
        "resolved",
        bakefile=None if bakefile is None else str(bakefile),
        book=book,
        invocation_dir=str(invocation_dir),
    )


def launcher(path: LauncherPath, reason: str | None = None) -> None:
    _write("launcher", path=path, reason=reason)


def handover(mode: HandoverMode) -> None:
    if _path is not None:
        _write("handover", mode=mode, modules=sorted(sys.modules))


def command_start() -> None:
    if _path is not None:
        _write(
            "command_start",
            python=sys.executable,
            prefix=sys.prefix,
            modules=sorted(sys.modules),
        )


def command_end() -> None:
    if _path is not None:
        _write("command_end", modules=sorted(sys.modules))
