import contextlib
import logging
import os
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Generator
from functools import partial
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, Literal, TextIO, Unpack, overload

from bake.ui.line_parts import MARKS, MAX_LIVE_WIDTH, command_parts
from bake.ui.plain_lines import is_interactive, isatty, needs_rich, print_parts, width
from bake.ui.run.apart import apart, load
from bake.ui.run.core import Command, execute
from bake.ui.run.lines import execute_lines
from bake.ui.run.open_step import current_step
from bake.ui.run.options import (
    REDACTED,
    CmdType,
    Options,
    RunKwargs,
    SubprocessEnv,
)
from bake.ui.run.output import Keep
from bake.ui.run.plain import OnFailure, Plain, Unsaid
from bake.ui.run.result import CapturedProcess, LiveProcess, RunResult
from bake.utils.constants import ENV__BAKE_NESTED, INTERNAL_ENV_PREFIX
from bake.utils.environment import environment

if TYPE_CHECKING:
    from bake.ui.run.window import Folded, InStep, InteractiveInStep

# CompletedProcess is invariant in T, so this is a str|None union, not [str | None].
StrOrNoneCompletedProcess = subprocess.CompletedProcess[str] | subprocess.CompletedProcess[None]

# for a tool whose captured output is parsed: `gh` colours even a pipe when these are inherited
PLAIN_OUTPUT_ENV: SubprocessEnv = {
    "NO_COLOR": "1",
    "FORCE_COLOR": None,
    "CLICOLOR_FORCE": None,
}

logger = logging.getLogger(__name__)


@overload
def run(
    cmd: CmdType,
    *,
    capture_output: Literal[True],
    **kwargs: Unpack[RunKwargs],
) -> CapturedProcess: ...


@overload
def run(
    cmd: CmdType,
    *,
    capture_output: Literal[False] = False,
    **kwargs: Unpack[RunKwargs],
) -> subprocess.CompletedProcess[None]: ...


def run(
    cmd: CmdType,
    *,
    check: bool = True,
    capture_output: bool = False,
    stream: bool | None = None,
    cwd: Path | str | None = None,
    env: SubprocessEnv | None = None,
    input: str | bytes | None = None,
    stdin: int | IO[Any] | None = None,
    timeout: float | None = None,
    interactive: bool = False,
    redact: bool = False,
    echo: bool = True,
    echo_cmd: str | None = None,
    dry_run: bool | None = False,
    collapse: bool = False,
) -> StrOrNoneCompletedProcess:
    """Run a command, show it, wait for it and return its result.

    Parameters
    ----------
    cmd
        A string runs in ``/bin/sh``. A list, whose items may be ``Path``, or
        a bare ``Path`` runs directly.
    check
        Raise when the command ends with another code than 0.
    capture_output
        Return the exact output: ``stdout`` and ``stderr`` as text, UTF-8 with
        other bytes replaced, ``stdout_bytes`` and ``stderr_bytes`` as written.
        It is not shown.
    stream
        Show the output live: by default, unless it is captured or redacted.
        ``True`` shows a capture too. ``False`` alone is a quiet command: its
        last 50 lines are shown when it fails.
    cwd
        The folder the command runs in.
    env
        Variables added to the inherited ones; ``None`` removes one.
    input
        Text or bytes for the command's stdin, never shown or logged.
    stdin
        As in ``subprocess``; inherited by default.
    timeout
        Seconds until the command is stopped.
    interactive
        Give the command the terminal itself, for one that asks a question,
        such as ``sudo``.
    redact
        Show the command and its output nowhere. ``<redacted>`` stands for the
        command, unless ``echo_cmd`` names it.
    echo
        Print the line before the command and the result line after it. A
        failure that raises prints its line either way.
    echo_cmd
        Shown in place of the command: in the lines, the logs and every error.
    dry_run
        Print the line, run nothing, and return code 0. ``stdout`` is empty text
        with ``capture_output``, and ``None`` without it.
    collapse
        On a terminal, show the last lines in a window while the command runs,
        and only the result line when it passes.

    Raises
    ------
    RunError
        With ``check``, when the command ends with another code than 0. A
        ``subprocess.CalledProcessError``, and a ``typer.Exit`` too when Typer
        is loaded.
    subprocess.TimeoutExpired
        When ``timeout`` runs out, with the text captured so far.
    """
    load()
    options = Options(
        check=check,
        capture_output=capture_output,
        stream=stream,
        cwd=cwd,
        env=env,
        input=input,
        stdin=stdin,
        timeout=timeout,
        interactive=interactive,
        redact=redact,
        echo=echo,
        echo_cmd=echo_cmd,
        dry_run=dry_run,
        collapse=collapse,
    )
    if isinstance(cmd, str) and cmd.lstrip().startswith("#!"):
        raise ValueError("a script that starts with #! runs with run_script(title, script).")
    shown = echo_cmd
    if shown is None:
        shown = REDACTED if redact else _format_cmd_str(cmd)
    if dry_run:
        if echo:
            if needs_rich(shown):
                load("bake.ui.console")
            print_parts(command_parts(shown))
        return dry_run_result(cmd, shown, options)
    return run_argv(_argv(cmd), cmd, shown, options)


def dry_run_result(args: CmdType, shown: str, options: Options) -> StrOrNoneCompletedProcess:
    logger.debug(f"[dry-run] {shown}", extra={"cwd": options.cwd})
    result = (
        CapturedProcess(args, 0, ("", ""), (b"", b""))
        if options.capture_output
        else LiveProcess(args, 0)
    )
    if _is_named(options):
        result.show_as(shown, hides_output=options.redact)
    return result


def _is_named(options: Options) -> bool:
    return options.redact or options.echo_cmd is not None


# `is_announced`: the caller has printed what stands before the output
def run_argv(
    argv: list[str], args: CmdType, shown: str, options: Options, *, is_announced: bool = False
) -> StrOrNoneCompletedProcess:
    logger.debug(f"[run] {shown}", extra={"cwd": options.cwd})
    start = time.perf_counter()
    display = _display(shown, options, is_announced=is_announced)
    # a script goes by its title
    is_named = is_announced or _is_named(options)
    with _terminal_lent() if options.interactive else contextlib.nullcontext():
        command = _command(argv, shown, options, display)
        result = _run_on_core(command, display, args, options, is_named=is_named)
    if is_named:
        result.show_as(shown, hides_output=options.redact)
    _check_exit_code(
        result=result,
        check=options.check,
        cmd_str_for_display=shown,
    )
    _log_completion(
        cmd_str_for_display=shown,
        result=result,
        elapsed_seconds=time.perf_counter() - start,
    )
    return result


def _command(
    argv: list[str],
    shown: str,
    options: Options,
    display: "Plain | Folded | InStep | InteractiveInStep",
) -> Command:
    show = options.shows_output and not display.wants_lines
    forces_color = options.shows_output and not options.capture_output and _keeps_color(sys.stdout)
    stdin, given = options.stdin, options.input
    if stdin == subprocess.PIPE:
        # nobody writes to it: the command reads an empty input
        stdin, given = None, b""
    return Command(
        argv,
        shown,
        cwd=None if options.cwd is None else os.fspath(options.cwd),
        env=_prepare_subprocess_env(
            options.env, held=options.capture_output or not show, forces_color=forces_color
        ),
        stdin=stdin,
        input=_input_bytes(given, options),
        timeout=options.timeout,
        show=show,
        keep=_kept(options),
        own_session=not options.interactive,
    )


# a value of another type is refused before the command starts, by a message without the value
def _input_bytes(value: str | bytes | None, options: Options) -> bytes | None:
    if value is None:
        return None
    if isinstance(value, str):
        return encoded(value, "input", options)
    return bytes(memoryview(value))


def encoded(text: str, name: str, options: Options) -> bytes:
    try:
        return text.encode()
    except UnicodeEncodeError:
        if not _is_named(options):
            raise
    # the error of the codec holds the whole text
    raise ValueError(f"{name} holds a character that UTF-8 cannot write")


def _kept(options: Options) -> Keep:
    if options.capture_output:
        return Keep.ALL
    # a quiet command shows its last lines when it fails
    return Keep.NOTHING if options.shows_output or options.redact else Keep.TAIL


def _display(
    shown: str, options: Options, *, is_announced: bool
) -> "Plain | Folded | InStep | InteractiveInStep":
    step = current_step()
    window = None if step is None else step.window
    if needs_rich(""):
        load("bake.ui.console")
    name = _entry_name(shown)
    name_style = "bold" if step is None else "dim"
    quiet_pass = step is not None and step.quiet_commands
    if window is None and options.collapse and options.echo and _can_fold():
        load("bake.ui.run.window")
        return apart(partial(_folded, name, quiet_pass, name_style))
    shows = options.shows_output
    on_failure = OnFailure.of(options)
    plain = Plain(
        shown,
        name=name,
        echo=options.echo,
        on_failure=on_failure,
        is_announced=is_announced,
        quiet_pass=quiet_pass,
        name_style=name_style,
    )
    if window is None:
        return plain
    load("bake.ui.run.window")
    from bake.ui.run.window import InStep, InteractiveInStep  # pre-3.15-lazy

    # a collapsing step owns the live area: its commands write into the step's window
    in_step = InStep(
        window,
        name=name,
        echo=options.echo,
        on_failure=on_failure,
        streams=shows,
        quiet_pass=quiet_pass,
    )
    return InteractiveInStep(plain, in_step) if options.interactive else in_step


# a stdout that goes elsewhere gets the output itself, which a window would keep
def _can_fold() -> bool:
    return is_interactive() and os.isatty(1)


def _folded(name: str, quiet_pass: bool, name_style: str) -> "Folded":
    from bake.ui.run.window import Folded  # pre-3.15-lazy

    return Folded(name=name, quiet_pass=quiet_pass, name_style=name_style)


# nothing may draw while an interactive command owns the terminal
@contextlib.contextmanager
def _terminal_lent() -> Generator[None]:
    step = current_step()
    window = None if step is None else step.window
    if window is None:
        yield
        return
    window.pause()
    try:
        yield
    finally:
        window.resume()


def _run_on_core(
    command: Command,
    display: "Plain | Folded | InStep | InteractiveInStep",
    args: CmdType,
    options: Options,
    *,
    is_named: bool,
) -> RunResult:
    is_capture = command.keep is Keep.ALL
    try:
        end = execute(command, display)
    except subprocess.TimeoutExpired as exc:
        if not is_named:
            exc.cmd = args
        exc.args = (exc.cmd, exc.timeout)
        if options.redact:
            exc.output = exc.stderr = None
        elif is_capture:
            so_far = _captured(args, 0, exc.output or b"", exc.stderr or b"")
            exc.output = so_far.stdout
            exc.stderr = so_far.stderr
        raise
    finally:
        # a display that failed was not told the end
        display.close()
    code = end.code or 0
    result = (
        _captured(args, code, end.stdout or b"", end.stderr or b"")
        if is_capture
        else LiveProcess(args, code)
    )
    if code and not (options.check or options.echo):
        result.unsaid = Unsaid(_entry_name(command.name), options, end)
    return result


# a file or a pipe gets no colour codes
def _keeps_color(shown_on: TextIO | None) -> bool:
    return isatty(shown_on) or environment.takes_workflow_commands


def _format_cmd_str(cmd: CmdType) -> str:
    return cmd if isinstance(cmd, str) else shlex.join(_argv(cmd))


def _argv(cmd: CmdType) -> list[str]:
    if isinstance(cmd, str):
        return [*_shell(), "-c", cmd]
    # a bare path is a command without arguments
    items = [cmd] if isinstance(cmd, os.PathLike) else cmd
    return [os.fsdecode(item) for item in items]


def _shell() -> list[str]:
    return [find_sh() if sys.platform == "win32" else "/bin/sh"]


def find_sh() -> str:
    if sh_path := shutil.which("sh.exe"):
        return sh_path
    raise RuntimeError(
        "sh.exe not found. Please install Git for Windows to use shell "
        "commands on Windows. See https://git-scm.com/download/win"
    )


def run_lines(
    cmd: CmdType,
    *,
    on_line: Callable[[str], None],
    cwd: Path | str | None = None,
    env: SubprocessEnv | None = None,
) -> int:
    load()
    shown = _format_cmd_str(cmd)
    logger.debug(f"[run_lines] {shown}", extra={"cwd": cwd})
    command = Command(
        _argv(cmd),
        shown,
        cwd=None if cwd is None else os.fspath(cwd),
        # bake shows these lines on stderr
        env=_prepare_subprocess_env(env, held=True, forces_color=_keeps_color(sys.stderr)),
        show=False,
        merged=True,
    )
    return execute_lines(command, on_line)


def _first_line(cmd_str: str) -> str:
    lines = cmd_str.strip().splitlines() or [""]
    return lines[0] if len(lines) == 1 else f"{lines[0]} {MARKS.ellipsis}"


def _entry_name(cmd_str: str) -> str:
    # room for the mark and `  exit N  time` after the name, so the result line fits
    name = _first_line(cmd_str)
    room = max(20, min(width(), MAX_LIVE_WIDTH) - 20)
    if len(name) <= room:
        return name
    return name[: room - len(MARKS.ellipsis)] + MARKS.ellipsis


def _captured(args: CmdType, returncode: int, out: bytes, err: bytes) -> CapturedProcess:
    text = out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    return CapturedProcess(args, returncode, text, (out, err))


def _check_exit_code(result: RunResult, check: bool, cmd_str_for_display: str) -> None:
    if check and result.returncode != 0:
        logger.debug(f"[error] {cmd_str_for_display}", extra={"returncode": result.returncode})
        result.check_returncode()


_COLOR_VARS = ("FORCE_COLOR", "CLICOLOR_FORCE")


def _prepare_subprocess_env(
    env: SubprocessEnv | None = None, held: bool = False, forces_color: bool = True
) -> dict[str, str]:
    named = env or {}
    # inherited internal variables are dropped; only _BAKE_NESTED below and the caller env set one
    merged = {k: v for k, v in os.environ.items() if not k.startswith(INTERNAL_ENV_PREFIX)}
    # set for every child, since bake cannot tell which one is bake; other tools ignore it
    if held or environment.bake_nested or current_step() is not None:
        merged[ENV__BAKE_NESTED] = "1"
    # no-color.org: any NO_COLOR that is not empty counts
    if forces_color and environment.allows_colors and not named.get("NO_COLOR"):
        for name in _COLOR_VARS:
            merged.setdefault(name, "1")
    for name, value in named.items():
        if value is None:
            merged.pop(name, None)
        else:
            merged[name] = value
    return merged


def _log_completion(
    cmd_str_for_display: str, result: subprocess.CompletedProcess, elapsed_seconds: float
) -> None:
    logger.debug(
        f"[done] {cmd_str_for_display}",
        extra={"returncode": result.returncode, "elapsed_seconds": elapsed_seconds},
    )
