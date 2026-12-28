import contextlib
import os
import subprocess
import sys
from collections.abc import Generator
from functools import partial
from typing import Literal, Unpack, overload

from bake.ui.run.apart import apart, load
from bake.ui.run.main import (
    StrOrNoneCompletedProcess,
    dry_run_result,
    encoded,
    find_sh,
    run_argv,
)
from bake.ui.run.options import REDACTED, Options, RunKwargs, refuse_unknown
from bake.ui.run.result import CapturedProcess
from bake.ui.run.stopping import temp_files


def argv_to_multiline_cmd(args: list[str]) -> str:
    return " \\\n  ".join(args)


@overload
def run_script(
    title: str,
    script: str,
    *,
    capture_output: Literal[True],
    **kwargs: Unpack[RunKwargs],
) -> CapturedProcess: ...


@overload
def run_script(
    title: str,
    script: str,
    *,
    capture_output: Literal[False] = False,
    **kwargs: Unpack[RunKwargs],
) -> subprocess.CompletedProcess[None]: ...


def run_script(
    title: str,
    script: str,
    *,
    capture_output: bool = False,
    **kwargs: Unpack[RunKwargs],
) -> StrOrNoneCompletedProcess:
    """Run the text of a script from a temporary file, which is deleted afterwards.

    Its ``#!`` line decides what runs it; without one, ``/bin/sh`` does. It
    prints the script under its title, then takes every option of :func:`run`,
    with the same defaults. Lines, logs and errors name the script by its
    title, or by ``echo_cmd``.

    On Windows, Python writes text in the console's encoding: pass
    ``env={"PYTHONIOENCODING": "utf-8"}`` for a script that prints UTF-8.
    """
    load("tempfile")
    refuse_unknown("run_script", kwargs, RunKwargs.__optional_keys__)
    options = Options(capture_output=capture_output, **kwargs)
    script = script.strip()
    shown = title if options.echo_cmd is None else options.echo_cmd
    if options.echo:
        load("bake.ui.console", "beautysh")
        apart(partial(_print_script, title, _shown_text(script, options)))
    if options.dry_run:
        return dry_run_result(script, shown, options)
    with _temp_script(script, options) as argv:
        return run_argv(argv, script, shown, options, is_announced=True)


def _print_script(title: str, text: str) -> None:
    from bake.ui import console  # pre-3.15-lazy

    console.script_block(title, text)


def _shown_text(script: str, options: Options) -> str:
    if options.echo_cmd is not None:
        return options.echo_cmd
    return REDACTED if options.redact else script


@contextlib.contextmanager
def _temp_script(script: str, options: Options) -> Generator[list[str]]:
    content = encoded(script, "script", options)
    fd, path = temp_files.create(".sh")
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(content)
        yield _script_argv(script, path)
    finally:
        temp_files.delete(path)


def _script_argv(script: str, path: str) -> list[str]:
    has_shebang = script.startswith("#!")
    if sys.platform == "win32":
        interpreter = _interpreter(script) if has_shebang else None
        return [interpreter or find_sh(), path]
    if not has_shebang:
        return ["/bin/sh", path]
    os.chmod(path, 0o700)
    return [path]


# Windows reads no #! line
def _interpreter(script: str) -> str | None:
    import shutil  # pre-3.15-lazy

    shebang = script.splitlines()[0][2:].strip()
    if shebang.startswith("/usr/bin/env "):
        shebang = shebang.split()[1]
        # `env` looks on PATH only for a bare name; Windows calls "/no/drive" not absolute
        if "/" not in shebang and not os.path.isabs(shebang):
            return shutil.which(shebang)
        return shebang if os.path.exists(shebang) else None
    return shebang
