import contextlib
import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Literal, NotRequired, overload

import typer
from rich.text import Text
from typing_extensions import TypedDict, Unpack

from bake.ui import console
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS, print_lines, result_line
from bake.ui.run.splitter import OutputSplitter, _process_is_exiting
from bake.utils.settings import ENV__BAKE_REINVOKED, bake_settings

# CompletedProcess is invariant in T, so this is a str|None union, not [str | None].
StrOrNoneCompletedProcess = subprocess.CompletedProcess[str] | subprocess.CompletedProcess[None]

# Import pty on Unix systems for color-preserving PTY support
if sys.platform != "win32":
    import pty

logger = logging.getLogger(__name__)

# Lock for subprocess.Popen calls - subprocess is not thread-safe by design
# See: https://bugs.python.org/issue2320, https://bugs.python.org/issue12739
_subprocess_create_lock = threading.Lock()


@dataclass(frozen=True, slots=True)
class StreamSetup:
    proc: subprocess.Popen
    splitter: OutputSplitter
    threads: list
    master_fds: tuple[int, ...] = ()
    slave_fds: tuple[int, ...] = ()


def _parse_shebang(script: str) -> str | None:
    """Parse shebang line, return interpreter path or None."""
    lines = script.strip().splitlines()
    if not lines or not lines[0].startswith("#!"):
        return None

    shebang = lines[0][2:].strip()

    # Handle /usr/bin/env XXX
    if shebang.startswith("/usr/bin/env "):
        interpreter = shebang.split()[1]  # Get "python3" from "/usr/bin/env python3"
        return _resolve_interpreter(interpreter)

    # Direct path like /usr/bin/python3
    return shebang


def _resolve_interpreter(interpreter: str) -> str | None:
    """Resolve interpreter path, handling cross-platform differences."""
    # If it's an absolute path, use as-is
    if os.path.isabs(interpreter):
        return interpreter if os.path.exists(interpreter) else None

    # Search in PATH
    return shutil.which(interpreter)


CmdType = str | list[str] | tuple[str, ...]


class PopenKwargs(TypedDict):
    # subprocess.Popen params forwarded by run(); drift-guarded by
    # tests/unit/bake/ui/run/test_run.py, which owns the exclusion set.
    bufsize: NotRequired[int]
    executable: NotRequired[str | os.PathLike[str]]
    stdin: NotRequired[int | IO[Any] | None]
    preexec_fn: NotRequired[Callable[[], Any]]
    close_fds: NotRequired[bool]
    startupinfo: NotRequired[Any]
    creationflags: NotRequired[int]
    restore_signals: NotRequired[bool]
    pass_fds: NotRequired[Collection[int]]
    user: NotRequired[str | int | None]
    group: NotRequired[str | int | None]
    extra_groups: NotRequired[Iterable[str | int] | None]
    umask: NotRequired[int]
    pipesize: NotRequired[int]


# Stdlib decode error handlers only; custom codecs.register_error names are out of scope
DecodeErrors = Literal[
    "strict",
    "ignore",
    "replace",
    "backslashreplace",
    "surrogateescape",
    "surrogatepass",
]

#: Env override for ``run()``-family calls: ``None`` removes the var from the
#: merged env entirely — the only way to hide bake's defaults (e.g.
#: ``FORCE_COLOR``) from presence-based CLIs.
SubprocessEnv = Mapping[str, str | None]


class _CoreRunKwargs(TypedDict, total=False):
    # Options common to run(), run_script(), and run_uv(); defaults live on
    # each implementation, not here.
    check: bool
    cwd: Path | str | None
    stream: bool
    clean_capture_output: bool
    color: bool
    echo: bool
    keep_temp_file: bool
    env: SubprocessEnv | None
    timeout: float | None
    drain_timeout: float | None
    decode_errors: DecodeErrors
    redact: bool


class RunKwargs(PopenKwargs, _CoreRunKwargs, total=False):
    # Keyword surface of run() overloads in bake.ui.run.main and
    # bake.cli.common.context.Context; keeps the typed contract in one place.
    shell: bool | None
    echo_cmd: str | None
    dry_run: bool | None
    _encoding: str | None


class RunScriptKwargs(PopenKwargs, _CoreRunKwargs, total=False):
    # Keyword surface of run_script(); dry_run is a plain bool here (no
    # inherit-from-context None sentinel like run()).
    dry_run: bool


class RunUvKwargs(PopenKwargs, _CoreRunKwargs, total=False):
    # Keyword surface of run_uv(); shell and echo_cmd are owned by the
    # implementation (uv is always run directly).
    dry_run: bool
    _encoding: str | None


def _run_with_temp_file(
    cmd: str,
    capture_output: bool,
    **kwargs: Unpack[RunKwargs],
) -> StrOrNoneCompletedProcess:
    """Run multi-line script using temp file with shebang support.

    On Windows: Parse shebang and use interpreter explicitly, or use cmd.exe /c.
    On Unix: Make file executable and run directly (kernel handles shebang).

    Parameters
    ----------
    keep_temp_file : bool, optional
        If True, skip deletion of temp file for debugging. Default is False.
    _encoding : str, optional
        Encoding to use for subprocess output. Defaults to "utf-8" to ensure
        cross-platform UTF-8 support for temp file scripts.
    echo_cmd : str | None, optional
        Override the command string displayed in logs and console output.
        Default is None (show actual command).

    Notes
    -----
    Cross-platform UTF-8 support: On Windows, console encoding defaults to cp1252.
    For scripts that output UTF-8 characters (non-ASCII, emoji, etc.), users should
    pass appropriate environment variables:

    - Python: env={"PYTHONIOENCODING": "utf-8"}
    - Node.js: env={"NODE_OPTIONS": "--input-type=module"} or similar
    - Other interpreters: consult their documentation for UTF-8 environment variables
    """
    keep_temp_file = kwargs.pop("keep_temp_file", False)

    # Determine temp file extension and shell for Windows
    if sys.platform == "win32":
        sh_path = shutil.which("sh.exe")
        if not sh_path:
            raise RuntimeError(
                "sh.exe not found. Please install Git for Windows to use shell "
                "commands on Windows. See https://git-scm.com/download/win"
            )
        suffix = ".sh"
    else:
        sh_path = None
        suffix = ".sh"

    fd, path = tempfile.mkstemp(suffix=suffix)

    try:
        # Write script to temp file
        os.write(fd, cmd.encode("utf-8"))
        os.close(fd)

        # Check for shebang
        interpreter = _parse_shebang(cmd)

        # Determine command based on platform
        if sys.platform == "win32":
            # Windows: Parse shebang and use interpreter explicitly
            if interpreter:
                cmd_to_run: list[str] = [interpreter, path]
            else:
                cmd_to_run = [sh_path, path]
        else:
            # Unix: Make file executable and run directly (kernel handles shebang)
            os.chmod(path, 0o700)  # rwx------ (owner only, more secure)
            cmd_to_run: list[str] = [path]

        # run() must not re-echo: the caller already echoed cmd_str_for_display
        kwargs["echo"] = False
        return run(
            cmd=cmd_to_run,
            capture_output=capture_output,
            **kwargs,
        )
    finally:
        # Clean up temp file unless keep_temp_file is True
        if keep_temp_file:
            logger.debug(f"Temp file kept for debugging: {path}")
        elif os.path.exists(path):
            os.unlink(path)


@overload
def run(
    cmd: CmdType,
    *,
    capture_output: Literal[True],
    **kwargs: Unpack[RunKwargs],
) -> subprocess.CompletedProcess[str]: ...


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
    capture_output: bool = False,
    check: bool = True,
    cwd: Path | str | None = None,
    stream: bool = True,
    clean_capture_output: bool = True,
    color: bool = True,
    shell: bool | None = None,
    echo: bool = True,
    echo_cmd: str | None = None,
    dry_run: bool | None = False,
    keep_temp_file: bool = False,
    env: SubprocessEnv | None = None,
    timeout: float | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    decode_errors: DecodeErrors = "replace",
    redact: bool = False,
    **kwargs: Unpack[PopenKwargs],
) -> StrOrNoneCompletedProcess:
    """Run a command with optional streaming and output capture.

    Parameters
    ----------
    cmd : str | list[str] | tuple[str, ...]
        Command as string, list, or tuple of strings.
        String commands automatically use shell=True for shell features
        (pipes, wildcards, chaining). List/tuple commands use shell=False
        for safer direct execution.
    capture_output : bool
        Whether to capture stdout/stderr, by default False.
        **Note:** When combined with ``stream=True``, interactive or progressive
        output (spinners, progress bars, cursor movements) may not display
        correctly. For interactive commands, use ``capture_output=False``.
    check : bool
        Raise typer.Exit on non-zero exit code, by default True.
    cwd : Path | str | None, optional
        Working directory, by default None.
    stream : bool
        Stream output to terminal in real-time, by default True.
        On Unix, uses PTY to preserve ANSI color codes.
    clean_capture_output : bool
        Clean PTY-captured output to the final screen state: strip ANSI
        codes and collapse ``\\r`` redraw frames to the final frame, by
        default True. Only applies when ``stream=True`` and
        ``capture_output=True`` on a PTY (POSIX); pipe captures are always
        raw regardless. Set False for byte-faithful capture (e.g. session
        logging or exact round-trips).
    color : bool
        Best-effort color control for the child process (precedent: Zig's
        ``std.Build.Step.Run.color``). True (default) forces color on via
        ``FORCE_COLOR``/``CLICOLOR_FORCE`` so piped children stay colorful,
        unless ``NO_COLOR`` is non-empty (inherited or caller-supplied).
        False = best-effort "no ANSI from this child": skips the injection,
        *removes* the force vars (inherited ones included — empty string
        still colors presence-based CLIs), and sets ``NO_COLOR=1``. Not a
        guarantee — CLIs disagree on color signals, and per-CLI flags
        (``--color never`` etc.) stay the caller's job. The ``env``
        override wins over this flag, so ``env={"FORCE_COLOR": "1"}`` can
        re-enable color even with ``color=False``.
    shell : bool | None, optional
        Whether to use shell for command execution, by default None.
        When None (default), auto-detected from command type:
        str → True, list/tuple → False.
        **Security Warning:** Shell=True can be vulnerable to injection
        with untrusted input. Only use with trusted commands.
    echo : bool
        Display command before execution using console.cmd().
        Default is True. Set to False for silent execution.
    echo_cmd : str | None, optional
        Override the command string displayed in logs and console output.
        The actual command is still executed, but this string is shown instead.
        Useful for hiding complex binary paths or secrets in commands.
        With ``redact=True`` this also replaces the automatic ``<bin> <redacted>``
        masking in DEBUG logs — the caller vouches the string is secret-free.
        Default is None (show actual command).
    dry_run : bool
        Display command without executing (dry-run mode).
        Default is False. Does NOT auto-echo; combine with echo=True
        to preview commands.
    keep_temp_file : bool
        Keep temporary script files for debugging instead of deleting them.
        Only applies when temp files are created (multi-line scripts on Windows
        or scripts with shebang). Default is False. Logs temp file path when True.
    env : Mapping[str, str | None] | None, optional
        Environment variables for the subprocess. Merged with system environment
        to preserve critical variables like SYSTEMROOT on Windows. User-provided
        variables override defaults. A ``None`` value removes the variable from
        the merged env entirely (winning over bake's own ``setdefault``s), which
        is the only way to hide a variable from presence-based CLIs. Default is
        None (use system environment).
    redact : bool
        Keep secret values out of logs and console output. When True: DEBUG
        entries show ``<bin> <redacted>`` instead of the argv, captured
        stdout/stderr never appear in log extras or failure dumps, and a
        failing command prints a generic error instead of its output.
        Default is False (full detail in DEBUG).
    timeout : float | None, optional
        Maximum time in seconds to wait for the command to complete.
        If the command exceeds this time, it will be killed and
        subprocess.TimeoutExpired will be raised. Default is None (no timeout).
    drain_timeout : float | None, optional
        Maximum time in seconds to keep draining the PTY after the main
        process exits, waiting for grandchildren holding the terminal to
        finish writing (subprocess pipes wait for EOF unconditionally).
        Output written past the cap is dropped. None waits for EOF forever.
        Only applies when ``stream=True`` and ``capture_output=True`` on a
        PTY (POSIX). Default is 10.0.
    decode_errors : optional
        Decode error handler for captured output, by default "replace"
        (invalid bytes become U+FFFD). Pass "surrogateescape" to preserve
        invalid bytes: ``result.stdout.encode("utf-8", "surrogateescape")``
        then round-trips the raw bytes. One of "strict", "ignore",
        "replace", "backslashreplace", "surrogateescape", "surrogatepass".
    **kwargs
        Additional arguments passed to subprocess.

    Returns
    -------
    subprocess.CompletedProcess[str | None]
        CompletedProcess with stdout/stderr as strings
        (or None if not captured).

    Raises
    ------
    typer.Exit
        When check=True and command returns non-zero exit code.
    subprocess.TimeoutExpired
        When timeout is exceeded.

    Notes
    -----
    When ``stream=True`` and ``capture_output=True``, interactive or progressive
    output (spinners, progress bars, cursor movements) may not display correctly.
    For interactive commands, use ``stream=True, capture_output=False`` instead.

    Examples
    --------
    >>> run("echo hello")                     # Shows and runs command
    >>> run("echo hello", echo=False)         # Silent execution
    >>> run("echo hello", dry_run=True)       # Silent dry-run
    >>> run("echo hello", echo=True, dry_run=True)  # Show but don't run
    >>> run("ls *.py | wc -l")                # Pipes and wildcards
    >>> run(["echo", "hello"])                # List for direct execution
    >>> run("/path/to/binary arg", echo_cmd="binary arg")  # Override display
    >>> run("slow-command", timeout=30)       # Timeout after 30 seconds
    """
    _validate_params(stream=stream, capture_output=capture_output)
    shell = _detect_shell(cmd=cmd, shell=shell)
    cmd_str = _format_cmd_str(cmd=cmd)
    # redact + no explicit display override: auto-mask to "<bin> <redacted>".
    # A caller-provided echo_cmd wins as-is — the caller vouches it's
    # secret-free (that's the point of passing one).
    cmd_str_for_display = echo_cmd if echo_cmd is not None else _redacted_cmd(cmd_str, redact)

    if echo:
        console.cmd(cmd_str_for_display)

    if dry_run:
        return _dry_run_result(
            cmd=cmd, capture_output=capture_output, cwd=cwd, cmd_str_for_display=cmd_str_for_display
        )

    # Handle multi-line scripts that require temp file approach:
    # - Windows: Any multi-line script with shell=True (cmd.exe limitation)
    # - Any platform: Scripts with shebang (need file for kernel/interpreter)
    # IMPORTANT: Check shebang BEFORE _use_sh_on_windows() since that converts cmd to list
    cmd_str_for_shebang = cmd if isinstance(cmd, str) else ""
    has_shebang = cmd_str_for_shebang.strip().startswith("#!")

    # Main condition: string command with shell=True
    if isinstance(cmd, str) and shell:
        # Type narrowing: string_cmd is now known to be str
        string_cmd = cmd
        # Sub-conditions that require temp file:
        # 1. Windows with multi-line script
        # 2. Any platform with shebang
        needs_temp_file = (sys.platform == "win32" and "\n" in string_cmd) or has_shebang
    else:
        needs_temp_file = False
        string_cmd = ""  # Placeholder, won't be used when needs_temp_file=False

    if needs_temp_file:
        return _run_with_temp_file(
            cmd=string_cmd,
            capture_output=capture_output,
            check=check,
            cwd=cwd,
            stream=stream,
            clean_capture_output=clean_capture_output,
            color=color,
            keep_temp_file=keep_temp_file,
            env=env,
            timeout=timeout,
            drain_timeout=drain_timeout,
            _encoding=_encoding,
            decode_errors=decode_errors,
            echo_cmd=cmd_str_for_display,
            redact=redact,
            **kwargs,
        )

    # Apply Windows shell conversion only if NOT going to temp file path
    # (temp file path handles shebangs and multi-line scripts separately)
    cmd, shell = _use_sh_on_windows(cmd=cmd, shell=shell)

    logger.debug(f"[run] {cmd_str_for_display}", extra={"cwd": cwd})
    start = time.perf_counter()

    _run = _run_with_split if (stream and capture_output) else _run_without_split

    result = _run(
        cmd=cmd,
        shell=shell,
        cwd=cwd,
        capture_output=capture_output,
        clean_capture_output=clean_capture_output,
        color=color,
        env=env,
        timeout=timeout,
        drain_timeout=drain_timeout,
        _encoding=_encoding,
        decode_errors=decode_errors,
        **kwargs,
    )

    elapsed_seconds = time.perf_counter() - start
    _check_exit_code(
        result=result,
        check=check,
        cmd_str_for_display=cmd_str_for_display,
        elapsed_seconds=elapsed_seconds,
        stream=stream,
        redact=redact,
    )

    _log_completion(
        cmd_str_for_display=cmd_str_for_display,
        result=result,
        elapsed_seconds=elapsed_seconds,
        redact=redact,
    )
    return result


def run_lines(
    cmd: CmdType,
    *,
    on_line: Callable[[str], None],
    on_start: Callable[[subprocess.Popen[bytes]], None] | None = None,
    cwd: Path | str | None = None,
    env: SubprocessEnv | None = None,
) -> int:
    cmd, shell = _use_sh_on_windows(cmd=cmd, shell=_detect_shell(cmd=cmd, shell=None))
    logger.debug(f"[run_lines] {_format_cmd_str(cmd)}", extra={"cwd": cwd})
    with _subprocess_create_lock:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            shell=shell,
            env=_prepare_subprocess_env(env),
            start_new_session=True,
        )
    assert proc.stdout is not None
    try:
        if on_start is not None:
            on_start(proc)
        for raw in proc.stdout:
            on_line(raw.decode("utf-8", errors="replace").rstrip("\n").removesuffix("\r"))
        return proc.wait()
    except BaseException:
        _kill_process_tree(proc)
        proc.wait()
        raise
    finally:
        proc.stdout.close()


def run_relayed(
    cmd: CmdType,
    *,
    on_first_output: Callable[[], None],
    cwd: Path | str | None = None,
    env: SubprocessEnv | None = None,
) -> int:
    cmd, shell = _use_sh_on_windows(cmd=cmd, shell=_detect_shell(cmd=cmd, shell=None))
    logger.debug(f"[run_relayed] {_format_cmd_str(cmd)}", extra={"cwd": cwd})
    result = _run_with_split(
        cmd=cmd,
        shell=shell,
        cwd=cwd,
        capture_output=False,
        env=env,
        on_first_output=on_first_output,
    )
    return result.returncode


def _validate_params(stream: bool, capture_output: bool) -> None:
    if stream is False and capture_output is False:
        raise ValueError("At least one of `stream` or `capture_output` must be True")


def _detect_shell(cmd: str | list[str] | tuple[str, ...], shell: bool | None) -> bool:
    if shell is None:
        return isinstance(cmd, str)
    return shell


def _use_sh_on_windows(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
) -> tuple[str | list[str] | tuple[str, ...], bool]:
    if not (sys.platform == "win32" and shell and isinstance(cmd, str)):
        return cmd, shell

    sh_path = shutil.which("sh.exe")
    if not sh_path:
        raise RuntimeError(
            "sh.exe not found. Please install Git for Windows to use shell "
            "commands on Windows. See https://git-scm.com/download/win"
        )
    return [sh_path, "-c", cmd], False


def _format_cmd_str(cmd: str | list[str] | tuple[str, ...]) -> str:
    return cmd if isinstance(cmd, str) else " ".join(cmd)


def _dry_run_result(
    cmd: str | list[str] | tuple[str, ...],
    capture_output: bool,
    cwd: Path | str | None,
    cmd_str_for_display: str,
) -> subprocess.CompletedProcess[str]:
    logger.debug(f"[dry-run] {cmd_str_for_display}", extra={"cwd": cwd})
    return subprocess.CompletedProcess(
        args=cmd,
        returncode=0,
        stdout="" if capture_output else None,
        stderr="" if capture_output else None,
    )


def _first_line(cmd_str: str) -> str:
    lines = cmd_str.strip().splitlines() or [""]
    return lines[0] if len(lines) == 1 else f"{lines[0]} {MARKS.ellipsis}"


def dump_output(result: StrOrNoneCompletedProcess) -> None:
    if result.stdout:
        console.err.print(Text.from_ansi(result.stdout.rstrip()), highlight=False)
    if result.stderr:
        console.err.print(Text.from_ansi(result.stderr.rstrip()), highlight=False)


def _check_exit_code(
    result: StrOrNoneCompletedProcess,
    check: bool,
    cmd_str_for_display: str,
    elapsed_seconds: float,
    stream: bool = True,
    redact: bool = False,
) -> None:
    if check and result.returncode != 0:
        if redact:
            logger.debug(
                f"[error] {cmd_str_for_display}",
                extra={"returncode": result.returncode},
            )
        else:
            logger.debug(
                f"[error] {cmd_str_for_display}",
                extra={
                    "returncode": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                },
            )
        # Show output if not streamed (user hasn't seen it). With redact,
        # argv/output may carry secrets — generic error with masked name only.
        if not stream and not redact and (result.stdout or result.stderr):
            dump_output(result)
        name = _first_line(cmd_str_for_display)
        print_lines(console.err, [result_line(name, result.returncode, elapsed_seconds)])
        raise typer.Exit(result.returncode)


def _clean_captured_pty_output(text: str) -> str:
    # Final screen state: keep the last non-empty \r segment per line (empty = cut mid-frame)
    text = strip_ansi(text)
    return "\n".join(
        next((segment for segment in reversed(line.split("\r")) if segment != ""), "")
        for line in text.split("\n")
    )


def _process_stream_output(
    splitter: OutputSplitter,
    proc: subprocess.Popen,
    cmd: str | list[str] | tuple[str, ...],
    clean_output: bool = False,
    decode_errors: DecodeErrors = "replace",
) -> subprocess.CompletedProcess[str]:
    encoding = splitter._encoding or "utf-8"
    stdout = splitter.stdout.decode(encoding, errors=decode_errors)
    stderr = splitter.stderr.decode(encoding, errors=decode_errors)
    # Normalize PTY line endings (\r\n -> \n)
    stdout = stdout.replace("\r\n", "\n")
    stderr = stderr.replace("\r\n", "\n")
    if clean_output:
        stdout = _clean_captured_pty_output(stdout)
        stderr = _clean_captured_pty_output(stderr)

    return subprocess.CompletedProcess(
        args=cmd, returncode=proc.returncode, stdout=stdout, stderr=stderr
    )


def _apply_color_env(merged_env: dict[str, str], env: SubprocessEnv | None, color: bool) -> None:
    """Best-effort color control for the child (precedent: Zig's
    ``std.Build.Step.Run.color`` knob). CLIs disagree on color signals
    (``NO_COLOR`` vs ``FORCE_COLOR`` vs ``CLICOLOR_FORCE`` vs per-CLI flags),
    so this handles only the common env conventions.

    ``color=True`` (bake's default): force color on via ``FORCE_COLOR`` /
    ``CLICOLOR_FORCE`` so piped children stay colorful — unless ``NO_COLOR``
    is non-empty, inherited or caller-supplied (no-color.org opt-out).

    ``color=False``: best-effort "no ANSI from this child" — no injection,
    force vars *removed* (inherited ones included; an empty string still
    colors presence-based CLIs), and ``NO_COLOR=1`` as the standard opt-out
    signal.

    Runs before the caller ``env`` merge in ``_prepare_subprocess_env``:
    explicit caller values override any of these defaults.
    """
    if not color:
        merged_env.pop("FORCE_COLOR", None)
        merged_env.pop("CLICOLOR_FORCE", None)
        merged_env.setdefault("NO_COLOR", "1")
        return
    caller_no_color = env.get("NO_COLOR") if env else None
    # no-color.org: any non-empty NO_COLOR means skip color forcing entirely
    if bake_settings.colors_enabled() and not caller_no_color:
        merged_env.setdefault("FORCE_COLOR", "1")
        merged_env.setdefault("CLICOLOR_FORCE", "1")


def _prepare_subprocess_env(env: SubprocessEnv | None = None, color: bool = True) -> dict[str, str]:
    merged_env = os.environ.copy()
    merged_env.pop(ENV__BAKE_REINVOKED, None)

    # Color defaults first, so the caller env below can override them.
    _apply_color_env(merged_env, env=env, color=color)

    # Disable progress indicators for tools that support it
    merged_env.setdefault("UV_NO_PROGRESS", "1")  # uv
    merged_env.setdefault("NPM_CONFIG_PROGRESS", "false")  # npm
    merged_env.setdefault("PIP_PROGRESS_BAR", "off")  # pip
    merged_env.setdefault("CARGO_TERM_PROGRESS_WHEN", "never")  # cargo

    # COLUMNS/LINES would shadow tty children's live ioctl size; pipe children have no tty to ask
    if not sys.stdout.isatty():
        size = _get_parent_terminal_size() if sys.platform != "win32" else None
        if size is None:
            fallback = shutil.get_terminal_size()
            size = (fallback.columns, fallback.lines)
        merged_env.setdefault("COLUMNS", str(size[0]))
        merged_env.setdefault("LINES", str(size[1]))

    if env:
        merged_env.update({k: v for k, v in env.items() if v is not None})
    remove_keys = {k for k, v in env.items() if v is None} if env else set()

    # Caller removals win over everything above — setdefaults included:
    # presence-based CLIs need vars *absent*, not empty. Applied last so no
    # setdefault can resurrect a removed key.
    for key in remove_keys:
        merged_env.pop(key, None)
    return merged_env


def _get_parent_terminal_size() -> tuple[int, int] | None:
    # ioctl, not os.get_terminal_size(): never consults COLUMNS/LINES env
    import fcntl
    import struct
    import termios

    for stream in (sys.stdout, sys.stderr, sys.stdin):
        try:
            fd = stream.fileno()
            ws = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\x00" * 8)
        except (OSError, ValueError, AttributeError):
            continue
        # struct winsize is (ws_row, ws_col, ws_xpixel, ws_ypixel)
        rows, cols = struct.unpack("HHHH", ws)[:2]
        if cols and rows:
            return cols, rows
    return None


def _set_pty_winsize(fd: int, size: tuple[int, int]) -> None:
    import fcntl
    import struct
    import termios

    # struct winsize is (ws_row, ws_col, ws_xpixel, ws_ypixel)
    cols, rows = size
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    with contextlib.suppress(OSError):
        fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


def _setup_pty_stream(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    color: bool = True,
    env: SubprocessEnv | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    on_first_output: Callable[[], None] | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StreamSetup:
    # subprocess.Popen is not thread-safe, protect with lock
    # See: https://bugs.python.org/issue2320
    with _subprocess_create_lock:
        stdout_fd, slave_stdout = pty.openpty()

        # Always create stderr PTY when streaming to ensure output goes through
        # our thread which writes to sys.stderr (allows pytest to capture it)
        stderr_fd, slave_stderr = pty.openpty()

        # Fresh PTYs report 0x0 winsize; children then fall back to 80x24
        winsize = _get_parent_terminal_size()
        if winsize is None:
            fallback = shutil.get_terminal_size()
            winsize = (fallback.columns, fallback.lines)
        _set_pty_winsize(stdout_fd, winsize)
        _set_pty_winsize(stderr_fd, winsize)

        env = _prepare_subprocess_env(env, color=color)
        user_preexec: Callable[[], Any] | None = kwargs.get("preexec_fn")

        def _preexec() -> None:
            # runs in the forked child, invisible to coverage
            if user_preexec is not None:  # pragma: no cover
                user_preexec()  # pragma: no cover

        if user_preexec is not None:
            kwargs["preexec_fn"] = _preexec
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                stdout=slave_stdout,
                stderr=slave_stderr,
                shell=shell,
                env=env,
                start_new_session=True,
                **kwargs,
            )
        except BaseException:
            # Popen failed before owning the PTY fds; close all four or they leak
            for fd in (stdout_fd, stderr_fd, slave_stdout, slave_stderr):
                with contextlib.suppress(OSError):
                    os.close(fd)
            raise
        # macOS starts discarding unread PTY master data ~0.65s after the
        # LAST slave fd closes, even with no wait syscall involved. Holding
        # one slave copy here keeps the data alive until the readers have
        # drained it; _run_with_split closes these after rescue_pending
        # (PTYCaptureHold). On Linux closing early vs late makes no
        # difference, so no platform split is needed.

    # Attach threads BEFORE releasing lock to ensure reader is ready
    # when fast-exiting processes complete
    splitter = OutputSplitter(
        stream=True,
        capture=capture_output,
        pty_fd=stdout_fd,
        stderr_pty_fd=stderr_fd,
        encoding=_encoding,
        drain_timeout=drain_timeout,
        on_first_output=on_first_output,
    )
    threads = splitter.attach(proc)

    return StreamSetup(
        proc=proc,
        splitter=splitter,
        threads=threads,
        master_fds=(stdout_fd, stderr_fd),
        slave_fds=(slave_stdout, slave_stderr),
    )


def _setup_pipe_stream(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    color: bool = True,
    env: SubprocessEnv | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    on_first_output: Callable[[], None] | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StreamSetup:
    # Pipe reads already run to EOF (subprocess parity); drain_timeout is PTY-only
    _ = drain_timeout
    # subprocess.Popen is not thread-safe, protect with lock
    # See: https://bugs.python.org/issue2320
    with _subprocess_create_lock:
        env = _prepare_subprocess_env(env, color=color)
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=shell,
            env=env,
            start_new_session=True,
            **kwargs,
        )
        # Attach threads BEFORE releasing lock to ensure reader is ready
        # when fast-exiting processes complete
        splitter = OutputSplitter(
            stream=True,
            capture=capture_output,
            encoding=_encoding,
            on_first_output=on_first_output,
        )
        threads = splitter.attach(proc)

    return StreamSetup(proc=proc, splitter=splitter, threads=threads)


def _wait_no_reap(proc: subprocess.Popen, timeout: float | None) -> None:
    """Wait for child exit without reaping it.

    Reaping the PTY session leader makes macOS discard any master-side data
    the reader threads have not consumed yet, so hold off on waitpid until
    capture is drained. Non-darwin keeps plain wait() (reaping never discards
    pipe/PTY data there).
    """
    if sys.platform != "darwin":
        proc.wait(timeout=timeout)
        return

    if timeout is None:
        while not _process_is_exiting(proc.pid):
            time.sleep(0.005)
        return

    deadline = time.monotonic() + timeout
    while not _process_is_exiting(proc.pid):
        if time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(cmd=proc.args, timeout=timeout)
        time.sleep(0.005)


def _run_with_split(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    clean_capture_output: bool = True,
    color: bool = True,
    env: SubprocessEnv | None = None,
    timeout: float | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    decode_errors: DecodeErrors = "replace",
    on_first_output: Callable[[], None] | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StrOrNoneCompletedProcess:
    # the first-output hook needs bake to relay the output; a pty keeps the child on a terminal
    use_pty = sys.platform != "win32" and (capture_output or on_first_output is not None)

    _setup = _setup_pty_stream if use_pty else _setup_pipe_stream

    setup = _setup(
        cmd=cmd,
        shell=shell,
        cwd=cwd,
        capture_output=capture_output,
        color=color,
        env=env,
        drain_timeout=drain_timeout,
        _encoding=_encoding,
        on_first_output=on_first_output,
        **kwargs,
    )

    # Slaves stay open until the capture is drained (PTYCaptureHold); closing
    # them lets macOS start the ~0.65s unread-data decay. The list makes the
    # release idempotent: try-path, except-path, and finally each call it.
    slave_fds = list(setup.slave_fds)

    def _release_slave_fds() -> None:
        while slave_fds:
            with contextlib.suppress(OSError):
                os.close(slave_fds.pop())

    with _sigint_guard(setup.proc), _sigwinch_forwarder(setup.master_fds, setup.proc):
        try:
            _wait_no_reap(setup.proc, timeout)

            # macOS discards unread PTY master data once the child is reaped,
            # and the reader threads may not have consumed it yet (CPU
            # starvation). Recover it from this thread, join the readers, and
            # only then reap (see OutputSplitter.rescue_pending and
            # _wait_no_reap)
            if use_pty:
                setup.splitter.rescue_pending(setup.master_fds, setup.threads)

            _release_slave_fds()

            setup.splitter.finalize(setup.threads)

            setup.proc.wait()
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            _kill_process_tree(setup.proc)
            setup.proc.wait()
            _release_slave_fds()
            setup.splitter.finalize(setup.threads)
            if isinstance(exc, subprocess.TimeoutExpired):
                # Parity with subprocess.run: attach the partial capture
                partial = _process_stream_output(
                    splitter=setup.splitter,
                    proc=setup.proc,
                    cmd=cmd,
                    clean_output=use_pty and clean_capture_output,
                    decode_errors=decode_errors,
                )
                exc.output = partial.stdout
                exc.stderr = partial.stderr  # ty: ignore[invalid-assignment]
            raise
        finally:
            _release_slave_fds()

    return _process_stream_output(
        splitter=setup.splitter,
        proc=setup.proc,
        cmd=cmd,
        clean_output=use_pty and clean_capture_output,
        decode_errors=decode_errors,
    )


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """Kill a process and all its children.

    On Unix, sends SIGTERM to the process group (because ``sh -c`` does not
    forward signals to children), then escalates to SIGKILL after 5s.
    On Windows, uses ``taskkill /F /T`` to kill the process tree.
    Idempotent — safe to call on already-dead processes.
    """
    if proc.poll() is not None:
        return

    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):  # pragma: no cover
            proc.kill()  # pragma: no cover
    else:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            proc.kill()
            return

        try:
            proc.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            pass
        except KeyboardInterrupt:
            pass

        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()


@contextlib.contextmanager
def _sigwinch_forwarder(master_fds: tuple[int, ...], proc: subprocess.Popen):
    # No ctty: the kernel never delivers SIGWINCH, so refresh master winsize and killpg manually
    def _on_sigwinch(signum: int, frame: types.FrameType | None) -> None:
        _ = signum, frame
        size = _get_parent_terminal_size()
        if size is not None:
            for fd in master_fds:
                _set_pty_winsize(fd, size)
        # pgid == proc.pid: the child leads its own group (start_new_session);
        # killpg rejects non-positive pgids on Linux with EINVAL; reaped pgrp
        # can yield EPERM on macOS instead of ESRCH
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGWINCH)

    if (
        not master_fds
        or not hasattr(signal, "SIGWINCH")
        or threading.current_thread() is not threading.main_thread()
    ):
        yield
        return

    old_handler = signal.signal(signal.SIGWINCH, _on_sigwinch)
    try:
        yield
    finally:
        signal.signal(signal.SIGWINCH, old_handler)


@contextlib.contextmanager
def _pipe_sigwinch_forwarder(proc: subprocess.Popen):
    # start_new_session detaches child from the foreground pgrp: forward SIGWINCH manually
    def _on_sigwinch(signum: int, frame: types.FrameType | None) -> None:
        _ = signum, frame
        # pgid == proc.pid: the child leads its own group (start_new_session);
        # killpg rejects non-positive pgids on Linux with EINVAL; reaped pgrp
        # can yield EPERM on macOS instead of ESRCH
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGWINCH)

    if not hasattr(signal, "SIGWINCH") or threading.current_thread() is not threading.main_thread():
        yield
        return

    old_handler = signal.signal(signal.SIGWINCH, _on_sigwinch)
    try:
        yield
    finally:
        signal.signal(signal.SIGWINCH, old_handler)


@contextlib.contextmanager
def _sigint_guard(proc: subprocess.Popen):
    """Install SIGINT handler to kill the process tree on Ctrl+C.

    Needed because ``proc.wait()``/``proc.communicate()`` don't reliably
    raise ``KeyboardInterrupt`` when ``capture_output=False``.
    """

    def _on_sigint(signum: int, frame: types.FrameType | None) -> None:
        _ = signum, frame
        _kill_process_tree(proc)
        raise KeyboardInterrupt

    if threading.current_thread() is not threading.main_thread():
        yield
        return

    old_handler = signal.signal(signal.SIGINT, _on_sigint)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, old_handler)


def _run_without_split(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    clean_capture_output: bool = True,
    color: bool = True,
    env: SubprocessEnv | None = None,
    timeout: float | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    decode_errors: DecodeErrors = "replace",
    **kwargs: Unpack[PopenKwargs],
) -> StrOrNoneCompletedProcess:
    # Pipe captures are always raw; the flag only matters on the PTY split path
    _ = clean_capture_output
    # communicate() already waits for pipe EOF unconditionally (subprocess parity)
    _ = drain_timeout
    # Prepare environment (merges with system env to preserve SYSTEMROOT on Windows)
    env = _prepare_subprocess_env(env, color=color)

    # Use Popen instead of run() for better cleanup control on KeyboardInterrupt
    with _subprocess_create_lock:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE if capture_output else None,
            stderr=subprocess.PIPE if capture_output else None,
            shell=shell,
            env=env,
            start_new_session=True,
            **kwargs,
        )

    with (
        _sigint_guard(proc),
        contextlib.nullcontext() if capture_output else _pipe_sigwinch_forwarder(proc),
    ):
        try:
            stdout_bytes, stderr_bytes = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_process_tree(proc)
            proc.wait()
            raise
        except KeyboardInterrupt:
            # SIGINT handler already called _kill_process_tree, just wait for proc.
            proc.wait()
            raise

    # Handle output based on capture_output and encoding
    if capture_output:
        encoding = _encoding or "utf-8"
        # When capture_output=True, we set stdout=PIPE and stderr=PIPE,
        # so communicate() returns bytes
        assert isinstance(stdout_bytes, (bytes, type(None)))
        assert isinstance(stderr_bytes, (bytes, type(None)))
        stdout_bytes_final = stdout_bytes if stdout_bytes is not None else b""
        stderr_bytes_final = stderr_bytes if stderr_bytes is not None else b""
        stdout = stdout_bytes_final.decode(encoding, errors=decode_errors)
        stderr = stderr_bytes_final.decode(encoding, errors=decode_errors)
    else:
        stdout = None
        stderr = None

    return subprocess.CompletedProcess(
        args=cmd,
        returncode=proc.returncode,
        stdout=stdout,
        stderr=stderr,
    )


def _log_completion(
    cmd_str_for_display: str,
    result: subprocess.CompletedProcess,
    elapsed_seconds: float,
    redact: bool = False,
) -> None:
    if redact:
        logger.debug(
            f"[done] {cmd_str_for_display}",
            extra={"returncode": result.returncode, "elapsed_seconds": elapsed_seconds},
        )
        return
    logger.debug(
        f"[done] {cmd_str_for_display}",
        extra={
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "elapsed_seconds": elapsed_seconds,
        },
    )


def _redacted_cmd(cmd_str: str, redact: bool) -> str:
    """Display fallback under redact: never show any of the command. The
    caller's claim "this is secret" covers every token (env-prefixed shell
    form ``VAR=val cmd``, shebang scripts, wrapped chains) — no parsing, no
    heuristics (same censor-all stance as Ansible's ``no_log``). Which parts
    are safe is the caller's knowledge: pass ``echo_cmd`` to vouch a
    secret-free display instead."""
    if not redact:
        return cmd_str
    return "<redacted>"
